"""Guards for the NBA DFS card's held players, its self-updating table and the second minutes model's switch (the owner,
2026-12-22, on Astra's two refinements; nba_dfs_live, nba_dfs, nba_prelock, pc_worker's NBA lane, static/nbadfs.js).

  HS1  the watch records a man as CLEARED only when it SAW him leave ESPN's list from Questionable / Day-To-Day, between
       two good reads at most 15 minutes apart; a listing, or one club's block of it, that vanishes whole is believed
       only when three answers in a row say so
  HS2  the gate: that clearance outranks an OLDER DraftKings Questionable and nothing else -- not an Out, not a
       Doubtful, not a file read after it or at an unknown time, not for a man ESPN simply never listed -- in the
       gate, the build, the export check and late swap alike
  HS3  the owner's word stays on top, and one he takes back stops counting at once
  HS4  DraftKings' words from the NEWEST file reach the PC's recalculation (the night's first file kept its words)
  HS5  table_sig moves with everything the table is made of and with nothing else; both routes give the same one
  HS6  the status chips say what the status column says
  MS1  the switch off: no file of the second model is asked for, written or read; what the registered tests read never
       names it
  MS2  the switch on: it says it is waiting and why, then serves exactly the model's own headroom fill on the
       recalculation's own inputs, labelled unproven; a standard page never moves
  MS3  a started game never shows a simulation that landed after its tip
  MS4  the PC lane: an injury recalculation always comes first and stops the second model at once; nothing outlives it
  MS5  the real child ends with the lane, and a failure is asked again after five minutes, never sooner
  MS6  a lane stopped in the middle of a simulation takes the simulation's worker processes with it
  MS7  the second model's night goes through the PC's own upload and the site's own door
  MS8  a night waiting for the second model says since when, how often it was started over and what the table shows
       meanwhile, and is ledgered once past ten minutes; the slate picker names each slate's biggest contest
  MS9  the lane's real child starts its worker processes with the null device as its standard input, never the pipe it
       watches: on Windows, the owner's PC, the workers stopped at that pipe and no night ever came back (2026-12-25)
  UI1  the real page in Chromium: ESPN's clearance reaches the table, the strip and the CSV without a tap, never
       touching what he is typing or a built lineup; one tap confirms; the switch is on until he unticks it himself and
       changes over by itself

Hermetic: no network, a temporary boards folder, the projection audit's synthetic league.

    python3 tests/guards_auto_nba_held.py       # exits 1 on any failed check
"""
import datetime
import inspect
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


class _Night(object):
    """The synthetic league's two-game night against the real clock (tips an hour and an hour and a half out), served
    through the app's own routes. One calendar: the Mountain-time date is moved onto the league's for every module."""

    def __init__(self, tips=(3600, 5400), worlds=300):
        self.tips, self.worlds = tips, worlds

    def __enter__(self):
        import boardshare
        import clock
        import matchups
        import nba_dfs as N
        import nba_dfs_live as L
        import nba_dfs_proj as X
        import nba_matchup as NM
        import nba_prelock as PL
        import guards_auto_nba_projection as G
        self.saved = (boardshare._DIR, NM._PARAMS, L.N_WORLDS, L.READ_EVERY_S, boardshare.pc_status, clock.mt_date,
                      PL.DB_PATH, os.environ.pop("VIGIL_PC_WORKER", None))
        self.dir = tempfile.mkdtemp(prefix="nbaheld_guard_")
        boardshare._DIR = os.path.join(self.dir, "boards")
        self.P = NM._PARAMS = G._params()
        L.N_WORLDS, L.READ_EVERY_S = self.worlds, 0.0
        self.pc = "on"
        boardshare.pc_status = lambda *a: {"state": self.pc}
        self.n0 = n0 = time.time()
        real = clock.mt_date
        off = real(n0) - datetime.date.fromisoformat(G.DATE)
        clock.mt_date = lambda ts=None: real(time.time() if ts is None else ts) - off
        PL.DB_PATH = os.path.join(self.dir, "nba_prelock.db")
        self._clear()
        self.state, self.entries, self.G = G._state(self.P), G._league(), G
        t = [60 * round((n0 + x) / 60) for x in self.tips]
        self.games = [{"game_id": "900", "home": "AAA", "away": "DDD", "start_ts": t[0]},
                      {"game_id": "901", "home": "BBB", "away": "CCC", "start_ts": t[1]}]
        self.gl = [dict(g, date=G.DATE) for g in self.games]
        nm = self.nm = G._nm
        self.rows = {"900": [("AAA", nm(1000), "Out"), ("AAA", nm(1002), "Day-To-Day")],
                     "901": [("BBB", nm(1013), "Out"), ("CCC", nm(1021), "Day-To-Day")]}
        matchups.publish("nba", G.DATE, NM.board(G.DATE, games=self.games, state=self.state, with_market=False,
                                                 min_minutes=18.0, statuses={
                                                     1000: G._st("out", "Out", "AAA", n0 - 60),
                                                     1002: G._st("questionable", "Day-To-Day", "AAA", n0 - 60)}))
        X.precompute(G.DATE, n_worlds=200, state=self.state, entries=self.entries, now=time.time())
        self.N = N
        return self

    def _clear(self):
        import nba_dfs as N
        import nba_dfs_live as L
        import nba_prelock as PL
        N._PROJ_CACHE.clear()
        L._pub.clear()
        PL._closed.clear()
        PL._seen.clear()

    def __exit__(self, *a):
        import boardshare
        import clock
        import nba_dfs_live as L
        import nba_matchup as NM
        import nba_prelock as PL
        (boardshare._DIR, NM._PARAMS, L.N_WORLDS, L.READ_EVERY_S, boardshare.pc_status, clock.mt_date, PL.DB_PATH,
         pcw) = self.saved
        if pcw is not None:
            os.environ["VIGIL_PC_WORKER"] = pcw
        self._clear()
        shutil.rmtree(self.dir, ignore_errors=True)

    def csv(self, dk=None):
        """DraftKings' salary file for the night; `dk`: {player: DraftKings' status word}."""
        import clock
        import nba_dfs as N
        import guards_auto_nba_dfs as T

        def when(ts):
            return datetime.datetime.fromtimestamp(ts, clock.ET).strftime("%m/%d/%Y %I:%M%p ET")
        t = T._proj_fixture_csv(N, self.G)
        t = t.replace("DDD@AAA 11/16/2024 07:00PM ET", "DDD@AAA " + when(self.games[0]["start_ts"]))
        t = t.replace("CCC@BBB 11/16/2024 07:30PM ET", "CCC@BBB " + when(self.games[1]["start_ts"]))
        words = {self.nm(k): v for k, v in (dk or {}).items()}
        return "\n".join(ln.rstrip(",") + "," + words[ln.split(",")[2]] if ln.count(",") > 3 and ln.split(",")[2] in words
                         else ln for ln in t.splitlines()) + "\n"

    def read(self, gids):
        from guards_auto_nba_dfs_live import _listing
        return _listing(list(self.rows[gids[0]]), gids[0], time.time())

    def tick(self, now=None):
        import nba_dfs_live as L
        return L.tick(now=now, games=self.gl, read=self.read, sleep=lambda s: None)

    def lane(self, alt=True):
        """The PC's NBA lane, played here: what the watch owes, else the second model."""
        import nba_dfs_live as L
        did = []
        for r in L.pending_requests():
            L.recalc(r["date"], r["payload"], state=self.state, entries=self.entries, req=r)
            did.append("recalc")
        for r in L.alt_requests() if alt and not did else ():
            L.recalc_alt(r["date"], r["payload"], state=self.state, entries=self.entries, req=r)
            did.append("alt")
        return did


def _post(client, path, **body):
    r = client.post("/api/nba/dfs/" + path, json=body)
    return r.get_json()


def _rows(slate):
    return {p["name"]: p for p in slate["players"]}


# ---- HS1 ------------------------------------------------------------------------------------------------------------
def _cleared_checks(ck):
    import errlog
    import nba_dfs_live as L
    from guards_auto_nba_dfs_live import _Tmp, _listing
    t0 = 2000000000.0
    g = [{"game_id": "7", "home": "GS", "away": "UTAH", "start_ts": t0 + 5000, "date": "2033-05-18"}]
    men = {"A": "Alpha Man", "B": "Bravo Man", "C": "Charlie Man", "D": "Delta Man", "E": "Echo Man", "F": "Foxtrot Man"}
    base = [("GS", men["A"], "Day-To-Day"), ("GS", men["B"], "Out"), ("UTAH", men["C"], "Doubtful")]
    notes, keep = [], errlog.note

    def run(steps):
        """[(seconds, listing or None for a failed read)] -> the game's entry after each step."""
        out = []
        with _Tmp():
            for s, rows in steps:
                def read(gids, rows=rows, s=s):
                    return _listing(rows, "7", t0 + s) if rows is not None else ({}, {"7": {"ok": False}})
                L.tick(now=t0 + s, games=g, read=read, recalc=lambda d, p: "busy", sleep=lambda x: None)
                out.append(json.loads(json.dumps(L._load(L.LIVE_FILE)["games"]["7"])))
        return out
    k = {x: L.key_of(n, "UTAH" if x in "CD" else "GS") for x, n in men.items()}
    errlog.note = lambda code, *a, **kw: notes.append(code)
    try:
        other = [("UTAH", men["D"], "Out"), ("GS", men["E"], "Out")]             # both clubs still list somebody
        seen = run([(0, base + other), (300, other)])
        cl = seen[1].get("cleared") or {}
        gap = run([(0, base + other), (300, None), (600, None), (1500, other)])[-1].get("cleared")
        back = run([(0, base + other), (300, other), (600, base + other), (900, other)])
        # an empty answer after a full listing: a failed read (the last good listing stands), twice over
        empty = run([(0, base + other), (300, []), (600, [])])
        n_empty = notes.count("NBALIVE-empty")
        one = run([(0, [("GS", men["A"], "Questionable")]), (300, [])])[-1]       # a single name really leaving
        # the only two names of a game, both really cleared: believed at the third empty answer, not before
        two = [("GS", men["A"], "Day-To-Day"), ("UTAH", men["C"], "Questionable")]
        real = run([(0, two), (300, []), (600, None), (900, []), (1200, []), (1500, [])])
        broken = run([(0, two), (300, []), (600, two), (900, []), (1200, [])])[-1]
        # one club's block missing while the other club's stands, and has news
        full, utah = base + [("UTAH", men["D"], "Out")], [("UTAH", men["C"], "Doubtful"), ("UTAH", men["D"], "Out"),
                                                          ("UTAH", men["F"], "Out")]
        blip = run([(0, full), (300, utah), (600, full)])
        gone = run([(0, full), (300, utah), (600, utah), (900, utah)])
    finally:
        errlog.note = keep
    ck("HS1 the watch records a man as cleared only when it saw him leave ESPN's list from Questionable or Day-To-Day: "
       "the Day-To-Day man is, with the read that lost him, the last one that listed him and ESPN's word; the Out and "
       "the Doubtful who left in the same read are not, nor a man never listed; across 25 minutes of failed reads he is "
       "not (the removal cannot be dated against DraftKings' file); listed again he is not cleared, and leaving again is a new "
       "clearance; a listing of five that comes back EMPTY is a failed read -- the last good one stands, nobody is "
       "cleared, NBALIVE-empty -- while a lone name leaving is a clearance",
       cl == {k["A"]: {"ts": t0 + 300, "listed_ts": t0, "word": "Day-To-Day"}} and gap == {}
       and [k["A"] in (e.get("cleared") or {}) for e in back] == [False, True, False, True]
       and back[3]["cleared"][k["A"]]["ts"] == t0 + 900
       and all(len(e["listed"]) == 5 and not e.get("cleared") and e["ok"] is False and e["read_ts"] == t0 for e in empty[1:])
       and n_empty == 2 and one["listed"] == {} and one["cleared"][k["A"]]["word"] == "Questionable",
       json.dumps([cl, gap, [e.get("cleared") for e in back], [(e["ok"], len(e["listed"])) for e in empty], n_empty])[:700])

    def names(e):
        return sorted(r["name"] for r in e["listed"].values())
    first = {"ts": t0 + 300, "listed_ts": t0}
    ck("HS1b two names or more that vanish TOGETHER are believed only when three answers in a row say so, ten minutes, "
       "never never: a game whose only two listed men are both cleared is fresh again at the third empty answer (a "
       "failed read between them is no answer), both cleared as of the FIRST answer without them, and stays so; one "
       "answer that lists them again starts the count over. One club's block missing from an answer that has the other "
       "club's keeps its men, on their own old read time, while the other club's news is taken at once; back in the next "
       "answer, nothing happened; missing three times, its Day-To-Day man is cleared and its Out is only gone",
       [e["ok"] for e in real] == [True, False, False, False, True, True] and names(real[3]) == sorted([men["A"], men["C"]])
       and real[4]["listed"] == {} and real[4]["read_ts"] == t0 + 1200 and "gone" not in real[4]
       and real[5]["cleared"] == {k["A"]: dict(first, word="Day-To-Day"), k["C"]: dict(first, word="Questionable")}
       and broken["ok"] is False and len(broken["listed"]) == 2 and not broken["cleared"]
       and blip[1]["ok"] is True and blip[1]["read_ts"] == t0 + 300 and blip[1]["cleared"] == {}
       and names(blip[1]) == sorted(men[x] for x in "ABCDF")
       and {r["name"]: r["read_ts"] for r in blip[1]["listed"].values()}[men["B"]] == t0
       and names(blip[2]) == sorted(men[x] for x in "ABCD") and blip[2]["cleared"] == {} and "gone" not in blip[2]
       and [len(e["listed"]) for e in gone] == [4, 5, 5, 3] and gone[2]["cleared"] == {}
       and gone[3]["cleared"] == {k["A"]: dict(first, word="Day-To-Day")},
       json.dumps([[(e["ok"], names(e), e.get("cleared")) for e in x] for x in (real, [broken], blip, gone)])[:1500])


# ---- HS2 / HS3 ------------------------------------------------------------------------------------------------------
def _gate_checks(ck):
    import nba_dfs as N
    import nba_dfs_live as L
    with _Night() as E:
        nm, now = E.nm, time.time()
        A, tip = nm(1002), E.games[0]["start_ts"]
        key, others = L.key_of(A, "AAA"), {}

        def entry(listed=None, cleared=None, read_ts=None):
            rows = {"5": dict(listed, name=A, team="AAA")} if listed else {}
            return {"games": {"900": {"game_id": "900", "home": "AAA", "away": "DDD", "date": E.G.DATE, "tip_ts": tip,
                                      "read_ts": read_ts or now - 30, "ok": True, "listed": rows,
                                      "cleared": {key: cleared} if cleared else {}}}}
        clear = {"ts": now - 60, "listed_ts": now - 360, "word": "Day-To-Day"}
        dtd = {"value": "questionable", "level": "questionable", "espn": "Day-To-Day"}
        out = {"value": "out", "level": "out", "espn": "Out"}

        def ask(word, live, file_ts, overrides=None):
            text = E.csv({1002: word} if word else None)
            s = dict(N.parse_csv(text), file_ts=file_ts)
            p = _rows(s)[A]
            was = live["games"]["900"]["read_ts"] - 100          # the board's read, older than the watch's
            st = {q["pid"]: {"value": "active", "level": "active", "read_ts": was, "source": "ESPN"} for q in s["players"]}
            players = {q["pid"]: {"fp": {"mean": 30.0 + (20 if q is p else 0), "median": 30.0}, "flags": [], "minutes": {}}
                       for q in s["players"]}
            j = L.overlay(s, {"available": True, "players": players, "statuses": st, "worlds": None, "meta": {}},
                          now=now, live=live, overrides=overrides or {})
            g = N.gate_pool(s, j, now=now)[p["pid"]]
            b = N.build(s, j, {"n": 1}, now=now)
            lu = N.lineup_ids(b["lineups"][0]) if b.get("lineups") else []
            others["lu"] = lu
            return s, j, g, p["id"] in lu, text
        table = {   # (DraftKings' word, what the watch holds, when the file was read) -> the gate's decision
            ("Q", "cleared", now - 3600): "ok", ("GTD", "cleared", now - 3600): "ok", ("DTD", "cleared", now - 3600): "ok",
            ("Q", "cleared", now - 30): "confirm", ("Q", "cleared", now - 60): "confirm", ("Q", "cleared", None): "confirm",
            ("Q", "never", now - 3600): "confirm", ("Q", "listed", now - 3600): "confirm",
            ("Q", "stale", now - 7200): "confirm",
            ("D", "cleared", now - 3600): "confirm", ("O", "cleared", now - 3600): "blocked",
            ("O", "never", now - 3600): "blocked", ("OUT", "never", now - 3600): "blocked",
            ("", "never", now - 3600): "ok", ("", "listed", now - 3600): "confirm", ("", "out", now - 3600): "blocked",
            ("", "cleared", now - 3600): "ok", ("ZZ", "cleared", now - 3600): "confirm"}
        live = {"cleared": entry(cleared=clear), "never": entry(), "listed": entry(dtd), "out": entry(out),
                "stale": entry(cleared=dict(clear, ts=now - 4200, listed_ts=now - 4500), read_ts=now - 4000)}
        got, in_lu = {}, {}
        for (w, how, fts), want in table.items():
            _s, _j, g, inn, _t = ask(w, live[how], fts)
            got[(w, how, fts)], in_lu[(w, how, fts)] = g["decision"], inn
        s, j, g, _i, text = ask("Q", live["cleared"], now - 3600)
        lu = others["lu"]
        ex = [N.export_csv(text, [lu], now=now, proj_joined=j, file_ts=f)["ok"] for f in (now - 3600, now - 30, None)]
        sw = [N.late_swap(dict(s, file_ts=f), j, lu, {}, now=now) for f in (now - 3600, now - 30)]
        swapped = [_rows(s)[A]["id"] in [x["id"] for x in r["lineup"]["lineup"]] for r in sw]
        bad = {k: v for k, v in got.items() if v != table[k]}
        ck("HS2 the gate, 18 cases: ESPN seen dropping a man after DraftKings' file was read outranks that file's "
           "Questionable (Q, GTD, DTD) and lets him in with no tap; a file read at or after the clearance, or at an "
           "unknown time, still holds him, as does a clearance whose read has gone stale; Doubtful and an unknown word "
           "still hold, an Out still blocks -- cleared or never listed (the four men of 2026-12-21) -- and being absent "
           "from ESPN's list lifts nothing. The build, the export check and late swap give the same answer, and the "
           "reason names both reads",
           not bad and all(in_lu[k] == (v == "ok") for k, v in table.items()) and ex == [True, False, False]
           and swapped == [True, False] and "which still says Q" in g["source"] and "DraftKings' file lists" not in g["source"]
           and g["cleared"]["over"] == "Q" and g["cleared"]["ts"] == clear["ts"],
           str((bad, ex, swapped, g["source"]))[:700])
        # ---- HS3: the owner's word
        said = {"kind": "out", "ts": now - 5}
        ov = {key: {"name": A, "team": "AAA", "tip_ts": tip, "label": L.OWNER, "status": said, "minutes": None}}
        o_out = ask("Q", live["cleared"], now - 3600, ov)[2]["decision"]
        yes = {key: dict(ov[key], status={"kind": "available", "ts": now - 5})}
        o_yes = [ask(w, live[h], now - 30, yes)[2]["decision"] for w, h in (("Q", "never"), ("", "listed"), ("O", "never"), ("", "out"))]
        # his "available" rode in on the simulation's own record; he has since cleared it
        s2 = dict(N.parse_csv(E.csv()), file_ts=now)
        p2 = _rows(s2)[A]
        rec = {"value": "active", "level": "active", "read_ts": now - 5, "source": f"{L.OWNER} available (you, typed 4:36 PM MT)"}
        jb = {"available": True, "players": {}, "statuses": {p2["pid"]: rec}, "worlds": None, "meta": {}}

        def gate2(ovs, at=now, lv=live["listed"]):
            return N.gate_pool(s2, L.overlay(s2, jb, now=at, live=lv, overrides=ovs), now=at)[p2["pid"]]["decision"]
        back = (gate2(yes), gate2({}), L.overlay(s2, jb, now=tip + 5, live=live["listed"], overrides={})["statuses"][p2["pid"]]["source"])
        ck("HS3 the owner's word stays on top: his 'out' blocks a man ESPN cleared, his 'available' lets in DraftKings' Q "
           "and ESPN's Day-To-Day and never an Out from either; a word he has taken back stops counting at once even "
           "though the simulation on screen still carries it (ESPN's Day-To-Day holds the man again), while a started "
           "player's record keeps the word it was frozen with",
           o_out == "blocked" and o_yes == ["ok", "ok", "blocked", "blocked"] and back[0] == "ok" and back[1] == "confirm"
           and back[2].startswith(L.OWNER), str((o_out, o_yes, back)))


# ---- HS4 --------------------------------------------------------------------------------------------------------------
def _pool_checks(ck):
    import nba_dfs as N
    import nba_dfs_live as L
    with _Night() as E:
        nm, G, now = E.nm, E.G, time.time()
        key = {i: f"{L.key_of(nm(i), 'AAA')}" for i in (1001, 1002, 1003, 1004, 1005)}

        def load(dk, fts):
            s = N.parse_csv(E.csv(dk))
            return L.register_pool(N.slate_date(s), s["players"], file_ts=fts)[1]

        def pool():
            d = L._load(L.POOLS_FILE)[G.DATE]
            return d["sig"], {L.key_of(p["name"], p["team"]): p["status"] for p in d["players"]}

        def night():
            """What the PC plays for the pool as it stands: {player: (minutes, flags)}."""
            r = {"date": G.DATE, "now": time.time(), "pool": L._load(L.POOLS_FILE)[G.DATE]["players"], "games": E.games,
                 "reads": L._load(L.LIVE_FILE).get("games") or {}, "overrides": {}, "prev": {"x": [1, 1, "active"]}}
            L.recalc(G.DATE, r, state=E.state, entries=E.entries)
            return {L.key_of(p["name"], p["team"]): (((p.get("minutes") or {}).get("mean") or 0.0) if p.get("fp") else None, p["flags"])
                    for p in L.published(G.DATE)["out"]["players"]}
        load({1004: "O"}, now - 7200)
        sig0, n0 = pool()[0], night()
        older = load({}, now - 9000), load({}, None), pool()[0] == sig0           # an older file, one of unknown time
        newer = load({1005: "O"}, now - 60)                                      # DraftKings cleared 1004 and ruled out 1005
        sig1, words = pool()
        n1 = night()
        again = load({1005: "O"}, now - 60), load({1005: "O"}, now - 30), pool()[0] == sig1
        # the morning's text pasted now: its words are no newer than the paste, and may be hours old
        s_old = N.parse_csv(E.csv({}))
        pasted = (L.register_pool(N.slate_date(s_old), s_old["players"], file_ts=now, dated=False)[1], pool()[0] == sig1)
        m = os.path.getmtime(L._path(L.POOLS_FILE))
        os.utime(L._path(L.POOLS_FILE), (m - 100, m - 100))
        load({1005: "O"}, now - 30)
        unwritten = os.path.getmtime(L._path(L.POOLS_FILE)) == m - 100
        # ESPN seen clearing a man DraftKings still calls Questionable: the recalculation drops the word as the gate does
        load({1002: "Q", 1005: "O"}, now - 20)
        E.tick()
        q0 = night()
        E.rows["900"] = [("AAA", nm(1000), "Out")]
        time.sleep(0.05)
        E.tick()
        q1 = night()
        load({1002: "Q", 1005: "O"}, time.time() + 1)
        q2 = night()

    def paste(word, ts, dated=False):
        return L.register_pool("2033-05-18", [{"name": "Alpha Man", "team": "GS", "status": word}], now=ts, file_ts=ts, dated=dated)[1]
    from guards_auto_nba_dfs_live import _Tmp
    with _Tmp():
        t0 = 2000000000.0
        pastes = [paste("Q", t0), paste("O", t0 - 60), paste("O", t0 + 60), paste("", t0 - 600, dated=True)]
    ck("HS4 DraftKings' words from the newest file reach the recalculation: the man its first file called Out is not "
       "played; a newer file that clears him and rules out another is a new pool (a new signature, so the PC is asked), "
       "the first is projected again and the second is not, his minutes gone to the men who play; an older file or one "
       "of unknown time changes no word, nor does old text pasted after it (a dated file outranks a paste, and the later "
       "paste an earlier one); the same file again changes nothing and writes nothing; and a Questionable that ESPN was "
       "seen clearing after the file no longer marks him or his teammates questionable -- it does again, at the next "
       "recalculation, when a file read later still says it",
       n0[key[1004]][0] is None and n0[key[1005]][0] and older == (False, False, True) and newer is True
       and words[key[1005]] == "O" and not words[key[1004]] and n1[key[1004]][0] and n1[key[1005]][0] is None
       and again == (False, False, True) and unwritten and pasted == (False, True) and pastes == [True, False, True, True]
       and "questionable" in q0[key[1002]][1] and "teammate_questionable" in q0[key[1003]][1]
       and not {"questionable", "pool_more_severe", "gate_confirm"} & set(q1[key[1002]][1])
       and "teammate_questionable" not in q1[key[1003]][1] and "pool_more_severe" in q2[key[1002]][1],
       str((n0[key[1004]], older, newer, words, n1[key[1005]], again, unwritten, pasted, pastes, q0[key[1002]], q1[key[1002]], q2[key[1002]]))[:800])


# ---- HS5 / HS6 ----------------------------------------------------------------------------------------------------------
def _sig_checks(ck):
    import app as A
    import boardshare
    import matchups
    import nba_dfs as N
    import nba_dfs_live as L
    import nba_dfs_proj as X
    with _Night() as E:
        c, nm, G = A.app.test_client(), E.nm, E.G
        text, fts = E.csv({1002: "Q"}), time.time()
        s = dict(N.parse_csv(text), file_ts=fts)

        def sig(now=None, mm=None):
            return L.table_sig(s, now=now, minutes_model=mm)
        a = [_post(c, "slate", csv=text, csv_ts=fts)["table_sig"]]
        steps = {}

        def step(name, fn, moves=True):
            before = sig()
            fn()
            steps[name] = (sig() != before) is moves
        step("the first read", E.tick)
        step("the recalculation lands", lambda: (E.lane(), E.tick()))
        step("a read that changed nothing", E.tick, moves=False)

        def lists(gid, r):
            E.rows[gid] = r
            E.tick()
        step("a man listed Out", lambda: lists("901", E.rows["901"] + [("BBB", nm(1011), "Out")]))
        step("a clearance", lambda: lists("900", [("AAA", nm(1000), "Out")]))
        p = _rows(s)[nm(1003)]
        step("the owner's word", lambda: L.set_override(p, "available"))
        step("the same word with a source", lambda: L.set_override(p, "available", source="team"), moves=False)
        step("a minutes limit", lambda: L.set_override(p, "minutes", minutes=20))

        def touch(name):
            f = boardshare._path(name, "pkl")
            t = os.path.getmtime(f) + 5
            os.utime(f, (t, t))
        step("the night's store", lambda: touch(X.store_name(G.DATE)))
        step("the Matchups board", lambda: touch(matchups.index_name("nba", G.DATE)))
        now, tip = time.time(), E.games[0]["start_ts"]
        steps["a tip"] = sig(tip - 1) != sig(tip + 1)
        steps["a read gone stale near the tip"] = sig(now + 590) != sig(now + 3000)
        # the second model's file moves only the page whose switch is on
        boardshare.put(L.ALT_FILE + G.DATE, {"x": 1})
        steps["the second model, on"] = sig(now, L.ALT) != sig(now)
        s1, s2 = sig(now), sig(now, L.ALT)
        touch(L.ALT_FILE + G.DATE)
        steps["the second model lands"] = sig(now) == s1 and sig(now, L.ALT) != s2
        both = _post(c, "slate", csv=text, csv_ts=fts)["table_sig"], _post(c, "live", csv=text, csv_ts=fts)["table_sig"]
    ck("HS5 table_sig moves with everything the table is made of -- a listing, a clearance, the owner's word or minutes "
       "limit, the PC's recalculation, the night's store and the Matchups board arriving, a tip, a read gone stale -- and "
       "not with a read that changed nothing or a source added to the same word; the second model's file moves only a "
       "page whose switch is on; the slate and live routes answer the same one",
       all(steps.values()) and len(steps) == 14 and both[0] == both[1] and a[0], str((steps, both)))

    with _Night() as E:
        nm = E.nm
        text = E.csv({1002: "Q", 1003: "P", 1004: "O"})
        s = dict(N.parse_csv(text), file_ts=time.time())
        by = _rows(s)
        now = time.time()
        old = ["questionable", "gate_confirm", "pool_more_severe", "minutes_fill_far"]
        proj = {by[nm(i)]["pid"]: {"fp": {"mean": 20.0}, "minutes": {}, "flags": list(old)} for i in (1001, 1002, 1003)}
        proj[by[nm(1005)]["pid"]] = {"fp": {"mean": 20.0}, "minutes": {}, "flags": ["frozen_at_lock"] + old, "frozen": {"staged_ts": 1}}
        st = {p["pid"]: {"value": "active", "level": "active", "read_ts": now, "source": "ESPN"} for p in s["players"]}
        rows = {p["name"]: p["flags"] for p in N.pool_view(s, {"players": proj, "statuses": st})}
        held = {p["name"]: p["avail"] for p in N.pool_view(s, {"players": proj, "statuses": st})}
    ck("HS6 the flags beside a player say what his status says now, not what it said when the PC simulated him: a man no "
       "source lists sheds the simulation's 'questionable gate_confirm pool_more_severe' and keeps its own flags; one "
       "DraftKings alone calls Questionable shows all three because he IS held; a Probable is not a disagreement (the "
       "gate reads it as healthy); a row frozen at the tip keeps its record. The status flags are nba_dfs_proj's, and "
       "the board's file name is matchups'",
       rows[nm(1001)] == ["minutes_fill_far"] and rows[nm(1002)] == old and rows[nm(1003)] == ["minutes_fill_far"]
       and rows[nm(1005)] == ["frozen_at_lock"] + old and held[nm(1002)] == "confirm" and held[nm(1003)] == "ok"
       and set(N._STATUS_CHIPS) == set(X._STATUS_FLAGS)
       and matchups.index_name("nba", "2026-12-22") == "matchups_nba_2026-12-22"
       and 'f"matchups_nba_{date}"' in inspect.getsource(L.table_sig), str((rows[nm(1001)], rows[nm(1002)], rows[nm(1003)], held[nm(1002)])))


# ---- MS1 - MS3 ------------------------------------------------------------------------------------------------------------
def _switch_checks(ck):
    import app as A
    import boardshare
    import nba_dfs as N
    import nba_dfs_live as L
    import nba_dfs_proj as X
    import nba_gpp_capture as CAP
    import nba_prelock as PL

    def files():
        return {f for f in os.listdir(boardshare._DIR) if "nbadfs_alt" in f}

    def fig(s):
        return {p["name"]: (p["mean"], (p["minutes"] or {}).get("mean")) for p in s["players"]}
    with _Night() as E:
        c, G = A.app.test_client(), E.G
        text, fts = E.csv({1004: "O"}), time.time()
        q = dict(csv=text, csv_ts=fts)
        keep, A._SIM_TOKEN = A._SIM_TOKEN, "guard-token"
        try:
            _post(c, "slate", **q)
            E.tick()
            E.lane()
            E.tick()
            std = _post(c, "slate", **q)
            _post(c, "build", settings={"n": 1}, **q)
            owed = c.get("/api/pc/nba/recalc", headers={"X-Sim-Token": "guard-token"}).get_json()
            none = files()
            # on: asked for, waiting, with the reason; the figures stay the standard ones and say so
            on = [_post(c, "slate", minutes_model=L.ALT, **q)]
            E.tick()
            on.append(_post(c, "slate", minutes_model=L.ALT, **q))
            E.pc = "off"
            on.append(_post(c, "slate", minutes_model=L.ALT, **q))
            E.pc = "on"
            asked = c.get("/api/pc/nba/recalc", headers={"X-Sim-Token": "guard-token"}).get_json()
        finally:
            A._SIM_TOKEN = keep
        src = {m: inspect.getsource(m) for m in (CAP, PL)}
        prelock_reads = inspect.getsource(PL._source_path) + inspect.getsource(PL._load_source)
        ck("MS1 the switch off (the default): after a load, a recalculation and a build no file of the second minutes "
           "model exists and the PC is asked for none; the registered tournament capture loads the projection without a "
           "model, the frozen rows read the night's store and the recalculation only, and the registered fill test "
           "simulates both fills itself",
           none == set() and owed["alt"] == [] and std["alt"] is None and std["projections"]["minutes_model"] is None
           and "minutes_model" not in src[CAP] and "ALT" not in src[CAP] and PL.SOURCES == ("store", "recalc")
           and "ALT" not in prelock_reads and "nba_dfs_live" not in open(
               os.path.join(_ROOT, "research", "nba_dfs_proj_backtest.py"), encoding="utf-8").read(),
           str((none, owed.get("alt"), std["projections"]["minutes_model"]))[:300])
        ready = [x["projections"]["minutes_model"] for x in on]
        before = {f: os.path.getmtime(os.path.join(boardshare._DIR, f)) for f in os.listdir(boardshare._DIR) if f.endswith(".pkl")}
        did = E.lane()
        landed = _post(c, "slate", minutes_model=L.ALT, **q)
        after = _post(c, "slate", **q)
        same_std = all(os.path.getmtime(os.path.join(boardshare._DIR, f)) == t for f, t in before.items())
        r = L._load(L.ALT_REQ)[G.DATE]
        state, players, recs, caps, _rts, _ch = L._night(G.DATE, r["payload"], E.state, None, r["payload"]["now"])
        own = X.build(players, G.DATE, records=recs, minutes_caps=caps or None, now=r["payload"]["now"], n_worlds=L.N_WORLDS,
                      seed=L._seed(G.DATE), simulate=True, state=state, entries=E.entries, fill="headroom")
        pub = L.published(G.DATE, L.ALT)["out"]
        exact = all((a.get("fp") or {}) == (b.get("fp") or {}) and (a.get("minutes") or {}) == (b.get("minutes") or {})
                    for a, b in zip(own["players"], pub["players"]))
        gates = {p["name"]: p["avail"] for p in landed["players"]} == {p["name"]: p["avail"] for p in after["players"]}
        b_on, b_off = (_post(c, "build", settings={"n": 1}, **dict(q, **m)) for m in ({"minutes_model": L.ALT}, {}))
        junk = _post(c, "slate", minutes_model="something", **q)["projections"]["minutes_model"]
        lives = _post(c, "live", minutes_model=L.ALT, **q), _post(c, "live", **q)
        # a file with a man the simulation does not hold falls back, saying so
        extra = text + (f"C,New Man (79998),New Man,79998,C/UTIL,3000,{text.splitlines()[1].split(',')[6]},AAA,0,\n")
        more = _post(c, "slate", csv=extra, csv_ts=fts, minutes_model=L.ALT)["projections"]["minutes_model"]
        offed = _post(c, "slate", minutes_switch="off", **q)
        ck("MS2 the switch on: the table keeps the standard figures and says the other is not there yet -- asked for, "
           "queued behind any injury recalculation, or the PC is off -- then serves the PC's simulation, every "
           "figure exactly nba_dfs_proj's own headroom fill on the recalculation's own inputs and seed, labelled "
           "unproven, the same men held and out as on the standard page; no standard file moved and a standard page is "
           "the page it was; each build says which model it used; an unknown model, or a file it does not cover, is the "
           "standard one; switching off withdraws the request",
           all(m["served"] == "standard" and m["why"] for m in ready) and all(fig(x) == fig(std) for x in on)
           and "asked for" in on[0]["alt"]["why"] and "after any injury recalculation" in on[1]["alt"]["why"]
           and "off" in on[2]["alt"]["why"] and len(asked["alt"]) == 1 and asked["requests"] == [] and did == ["alt"]
           and landed["projections"]["minutes_model"]["served"] == L.ALT and exact and same_std
           and landed["projections"]["meta"]["validation"]["label"] == "unproven" and fig(landed) != fig(after)
           and fig(after) == fig(std) and after["projections"]["meta"]["validation"]["label"] != "unproven" and gates
           and landed["alt"]["pending"] is False and (b_on["minutes_model"], b_off["minutes_model"]) == (L.ALT, "standard")
           and b_on["settings"]["minutes_model"] == L.ALT and junk is None and lives[0]["alt"]["on"] and lives[1]["alt"] is None
           and more["served"] == "standard" and "cover" in more["why"]
           and offed["alt"] is None and L.alt_requests() == [] and L._load(L.ALT_WANT) == {},
           str((ready, [x["alt"] for x in on], did, exact, same_std, gates, junk, more, b_on.get("minutes_model")))[:900])

        # ---- MS3: a started game. The standard rows are frozen by the watch's own stage; the second model's are not.
        E.games[0]["start_ts"] = E.gl[0]["start_ts"]
        tip = E.games[0]["start_ts"]
        PL.stage(E.gl, now=tip - 900)
        frozen = {k: v["row"]["fp"]["mean"] for k, v in PL.frozen(G.DATE).items() if v["row"].get("fp")}
        s = dict(N.parse_csv(text), file_ts=fts)
        aaa = [p for p in s["players"] if p["team"] == "AAA" and L.key_of(p["name"], "AAA") in frozen]
        real_time = N.time

        class _Clock(object):
            t = tip + 60

            def time(self):
                return self.t

            def __getattr__(self, k):
                return getattr(time, k)
        try:
            N.time = _Clock()
            f_alt = boardshare._path(L.ALT_FILE + G.DATE, "pkl")
            alt_fp = {L.key_of(p["name"], p["team"]): (p.get("fp") or {}).get("mean") for p in L.published(G.DATE, L.ALT)["out"]["players"]}
            j1 = N.load_projections(s, minutes_model=L.ALT)            # made and landed before the tip
            os.utime(f_alt, (tip + 30, tip + 30))                      # the same figures, landed after it
            j2 = N.load_projections(s, minutes_model=L.ALT)
        finally:
            N.time = real_time

        def row(j, p):
            x = j["players"].get(p["pid"]) or {}
            return round(x["fp"]["mean"], 6) if x else None, set(x.get("flags") or [])
        k_ = [L.key_of(p["name"], "AAA") for p in aaa]
        early = [row(j1, p) for p in aaa]
        late = [row(j2, p) for p in aaa]
        bbb = [p for p in s["players"] if p["team"] == "BBB" and p["pid"] in j2["players"]]
        ck("MS3 a started game never shows a simulation that landed after its tip: the second model's own row stands "
           "when it was made and here before the tip; once a newer one lands after it, the row is the standard "
           "model's frozen one, flagged as that; the later game is still the second model's",
           aaa and all(a[0] == round(alt_fp[k], 6) and PL.FLAG_KEPT in a[1] for a, k in zip(early, k_))
           and all(a[0] == round(frozen[k], 6) and {PL.FLAG_FROZEN, PL.FLAG_STANDARD} <= a[1] for a, k in zip(late, k_))
           and bbb and all(row(j2, p)[0] == round(alt_fp[L.key_of(p["name"], "BBB")], 6) for p in bbb),
           str((early[:2], late[:2], [frozen[k] for k in k_[:2]]))[:500])


# ---- MS4 - MS6 --------------------------------------------------------------------------------------------------------------
class _Proc(object):
    """A stand-in for the lane's child: runs `n` looks, then exits `rc`."""
    pid = 4242

    def __init__(self, n, rc=0):
        self.n, self.rc, self.stopped, self.returncode = n, rc, False, None

    def poll(self):
        if self.returncode is None and self.n <= 0:
            self.returncode = self.rc
        return self.returncode

    def tick(self, _s):
        self.n -= 1

    def wait(self, timeout=None):
        return self.returncode


def _lane_checks(ck):
    import boardshare
    import nba_dfs_live as L
    import pc_worker as W
    from guards_auto_nba_dfs_live import _Tmp
    inj = {"date": "2026-12-22", "sig": "inj", "req_ts": 5.0, "payload": {"pool": []}}
    alt = {"date": "2026-12-22", "sig": "alt", "req_ts": 3.0, "payload": {"pool": []}}

    def play(answers, looks=6, rc=0, clock=None, api=None, hold=False):
        """_nba_alt against the server's successive answers -> (what it says, the child, the summary on disk)."""
        p, seq = _Proc(looks, rc), list(answers)

        def ask(path):
            x = seq.pop(0) if len(seq) > 1 else seq[0]
            if isinstance(x, Exception):
                raise x
            return x

        def stop(proc):
            proc.stopped, proc.returncode = True, -9
        with _Tmp():
            kw = dict({"clock": clock} if clock else {}, hold=hold)
            try:
                how = W._nba_alt(alt, api or ask, {}, spawn=lambda r: p, stop=stop, sleep=p.tick, **kw)
            except RuntimeError as e:
                how = f"raised {e}"
            return how, p, (boardshare.get(L.ALT_RES + alt["date"], None)[0] or {}).get("why")
    idle, busy = {"requests": [], "alt": [alt]}, {"requests": [inj], "alt": [alt]}
    fine = play([idle])
    hurt = play([idle, idle, busy])
    gone = play([idle, {"requests": [], "alt": []}])
    moved = play([idle, {"requests": [], "alt": [dict(alt, sig="alt2")]}])
    down = play([OSError("restarting"), idle])
    # a night whose last try was stopped: played to its end past an injury recalculation and moved inputs alike, for
    # NBA_ALT_HOLD_S at most, and still stopped at once when the switch goes off
    newer = {"requests": [inj], "alt": [dict(alt, sig="alt2")]}
    held = play([idle, newer], hold=True)
    off = play([idle, {"requests": [], "alt": []}], hold=True)
    t2 = iter(range(0, 100000, 150))
    long_ = play([newer], looks=99, clock=lambda: next(t2), hold=True)
    crash = play([idle], rc=1)
    t = iter(range(0, 100000, 400))
    late = play([idle], looks=99, clock=lambda: next(t))

    def boom(path):
        raise RuntimeError("a bug")
    broke = play([idle], api=boom)
    # a whole look: the injury recalculation first, and only then, on a later look, the second model
    log, holds = [], []

    def refuse(*a):
        raise OSError("the site is restarting")

    def step(asks, mem, played=lambda r, a, d: "played", unsent=None, up=None, wait=True, send=None):
        import pc_worker
        keep, keep_n = pc_worker._nba_alt, pc_worker._notify
        pc_worker._nba_alt = lambda r, a, d, hold=False: (log.append(("alt", r["sig"])), holds.append(hold),
                                                           played(r, a, d))[2]
        pc_worker._notify = lambda fn: None
        out = io.StringIO()
        std, sys.stdout = sys.stdout, out
        keep_up = pc_worker._upload_alt
        pc_worker._upload_alt = send or (lambda u, k, d: log.append(("alt up", d)))
        try:
            W.nba_step("u", "t", mem["done"], unsent if unsent is not None else set(), api=lambda p: asks,
                       run=lambda d, r: (log.append(("recalc", r["sig"])), {"players": {}})[1],
                       upload=up or (lambda u, k, d: log.append(("up", d))), alt=mem.get("alt"))
            th = (mem.get("alt") or {}).get("sending")
            if th is not None and wait:
                th.join(timeout=20)
        finally:
            sys.stdout = std
            pc_worker._nba_alt, pc_worker._notify, pc_worker._upload_alt = keep, keep_n, keep_up
    with _Tmp():
        mem = {"done": {}, "alt": {"done": {}, "unsent": set(), "again": False}}
        step(busy, mem)
        a = list(log)
        step(idle, mem, played=lambda r, x, d: "injury")
        again = mem["alt"]["again"]
        step(idle, mem)
        step(idle, mem)                                       # answered: not played twice
        b, first_holds = log[len(a):], list(holds)
        step({"requests": [], "alt": [dict(alt, sig="next")]}, mem)   # it landed: the next one is not held
        first_holds.append(holds[-1])
        log.clear()
        step(idle, {"done": {}})                              # a caller that gave no memory for it: never
        step(idle, {"done": {}, "alt": {"done": {}, "unsent": set()}}, unsent={"2026-12-21"}, up=refuse)
        c = [x for x in log if x[0] == "alt"]
        # its upload: an injury recalculation asked for while it is under way is played without waiting for it, and
        # nothing else of the second model starts; refused, it is sent again on a later look
        gate, log2 = threading.Event(), []
        mem2 = {"done": {}, "alt": {"done": {}, "unsent": set(), "again": False}}
        step(idle, mem2, wait=False, send=lambda u, k, d: (gate.wait(20), log2.append("sent")))
        log.clear()
        step({"requests": [inj], "alt": [dict(alt, sig="alt3")]}, mem2, wait=False)
        step({"requests": [], "alt": [dict(alt, sig="alt3")]}, mem2, wait=False)
        during = list(log), list(log2)
        gate.set()
        mem2["alt"]["sending"].join(timeout=20)
        tries = []

        def flaky(u, k, d):
            tries.append(d)
            if len(tries) == 1:
                raise OSError("the site is restarting")
        mem3 = {"done": {}, "alt": {"done": {}, "unsent": set(), "again": False}}
        step(idle, mem3, send=flaky)
        owed = set(mem3["alt"]["unsent"])
        step(idle, mem3, send=flaky)
    main = inspect.getsource(W.nba_main)
    ck("MS4 the PC lane: the second minutes model is played only by a look that recalculated nothing and owes no upload, "
       "one a look, once a request; while it runs the lane asks the server every five seconds and stops it at once when "
       "an injury recalculation is owed (and looks again without waiting), when the switch goes off or the night's "
       "inputs move; stopped once, the night's next try is played to its end past both, seven minutes at most, and the one "
       "after it can be stopped again; a site restarting does not stop it; a crash, or fifteen minutes, is a failure's answer the card "
       "can show; whatever goes wrong the child never outlives the call; its upload never holds up an injury "
       "recalculation, and a refused one is sent again",
       fine[0] == "played" and not fine[1].stopped and fine[2] is None and hurt[0] == "injury" and hurt[1].stopped
       and gone[0] == moved[0] == "moved" and gone[1].stopped and down[0] == "played" and not down[1].stopped
       and held[0] == "played" and not held[1].stopped and off[0] == "moved" and off[1].stopped
       and long_[0] == "injury" and long_[1].stopped and first_holds == [False, True, False] and W.NBA_ALT_HOLD_S == 420
       and crash[0] == "played" and "exit 1" in crash[2] and late[0] == "played" and late[1].stopped and "15 minutes" in late[2]
       and broke[0] == "raised a bug" and broke[1].stopped
       and a == [("recalc", "inj"), ("up", "2026-12-22")] and again is True
       and b == [("alt", "alt"), ("alt", "alt"), ("alt up", "2026-12-22")] and c == [] and W.NBA_ALT_LOOK_S == 5
       and during == ([("recalc", "inj"), ("up", "2026-12-22")], []) and log2 == ["sent"]
       and owed == {"2026-12-22"} and tries == ["2026-12-22"] * 2 and mem3["alt"]["unsent"] == set()
       and 'if alt["again"]:' in main and main.index('if alt["again"]:') < main.index("time.sleep(NBA_POLL_S)"),
       str((fine[0], hurt[0], gone[0], moved[0], down[0], crash[2], late[2], broke[0], a, again, b, c, during, log2, owed, tries))[:900])

    # ---- MS5
    with _Tmp() as T:
        env = dict(os.environ, VIGIL_SIM_CACHE_DIR=T.dir, VIGIL_NO_BG="1")
        code = ("import nba_dfs_live as L, time\n{}\nL.alt_child()")
        def child(patch):
            p = subprocess.Popen([sys.executable, "-c", code.format(patch)], cwd=_ROOT, env=env, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            p.stdin.write(json.dumps({"date": "2026-12-22", "sig": "s", "req_ts": 9.0, "payload": {"pool": []}}).encode() + b"\n")
            p.stdin.flush()
            return p
        slow = child("L.recalc_alt = lambda *a, **k: (print('playing', flush=True), time.sleep(60))")
        real, bad = child("pass"), child("def boom(*a, **k):\n    raise ValueError('x')\nL.recalc_alt = boom")
        slow.stdout.readline()                                # it is in the middle of a simulation ...
        t0 = time.time()
        slow.stdin.close()                                    # ... when the lane goes away
        rc_slow, took = slow.wait(timeout=30), time.time() - t0
        said = [json.loads(p.stdout.readline()) for p in (real, bad)]
        rcs = []
        for p in (real, bad):
            rcs.append(p.wait(timeout=60))
            p.stdin.close()
        for p in (slow, real, bad):
            p.stdout.close()
            p.stderr.close()
    now = time.time()
    with _Night() as E:
        import nba_dfs as N
        s = N.parse_csv(E.csv())
        L.register_pool(N.slate_date(s), s["players"])
        L.want_alt(E.G.DATE)
        E.tick()
        r = L.alt_requests()[0]
        L._alt_answer(E.G.DATE, r, why="no matchup book yet")
        f = boardshare._path(L.ALT_RES + E.G.DATE, "pkl")
        quiet = L.alt_requests(), L.alt_state(E.G.DATE)
        E.tick()
        soon = L.alt_requests()
        os.utime(f, (now - L.FAIL_RETRY_S - 5, now - L.FAIL_RETRY_S - 5))
        E.tick()
        retry = L.alt_requests()
        over = L.alt_requests(now=max(g["start_ts"] for g in E.games) + 60)
        keep, L._alt_step = L._alt_step, lambda *a: 1 / 0             # the optional model breaking costs the watch nothing
        try:
            n = E.tick()
        finally:
            L._alt_step = keep
    ck("MS5 the real child ends within seconds of the lane going away, in the middle of a simulation; it answers its "
       "request (a night with no file is a failure saying so) and turns an exception into one; a failure is asked again "
       "after five minutes and never sooner, the card saying why meanwhile; nothing is asked once the last game has "
       "tipped; and if the second model's step raises, the injury watch's pass still completes",
       rc_slow == 3 and took < 10 and rcs == [0, 0] and said[0]["ok"] is False and "no file registered" in said[0]["why"]
       and "ValueError" in said[1]["why"]
       and quiet[0] == [] and quiet[1]["pending"] and "no matchup book yet" in quiet[1]["why"] and soon == []
       and len(retry) == 1 and retry[0]["sig"] == r["sig"] and retry[0]["req_ts"] > r["req_ts"] and over == []
       and n["window"] == 2, str((rc_slow, round(took, 1), rcs, said, quiet, soon, len(retry), n))[:700])

    # ---- MS6
    with _Tmp() as T:
        f = os.path.join(T.dir, "lane.py")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write("import glob, os, sys, threading, time\n"
                     "def play(d):\n"
                     "    t = time.time()\n"
                     "    while time.time() - t < 45:\n"
                     "        with open(os.path.join(d, f'beat_{os.getpid()}'), 'w') as fh:\n"
                     "            fh.write(str(time.time()))\n"
                     "        time.sleep(0.05)\n"
                     "def stopped(d):\n"
                     "    while len(glob.glob(os.path.join(d, 'beat_*'))) < 2:\n"
                     "        time.sleep(0.05)\n"
                     "    os._exit(7)\n"
                     "if __name__ == '__main__':\n"
                     "    import nba_dfs_proj as X\n"
                     "    threading.Thread(target=stopped, args=(sys.argv[1],), daemon=True).start()\n"
                     "    X._pool_run(play, [sys.argv[1]] * 2, 2)\n")
        with open(os.path.join(T.dir, "err"), "wb") as err:            # a file: a worker left behind would hold a pipe open
            rc = subprocess.run([sys.executable, f, T.dir], cwd=_ROOT, stdout=err, stderr=err, timeout=90,
                                env=dict(os.environ, PYTHONPATH=_ROOT, VIGIL_NO_BG="1")).returncode

        def beats():
            got = {}
            for x in sorted(os.listdir(T.dir)):
                if x.startswith("beat_"):
                    got[x] = os.stat(os.path.join(T.dir, x)).st_mtime_ns
            return got
        time.sleep(2)
        first = beats()
        time.sleep(1)
        second = beats()
    ck("MS6 a lane stopped in the middle of a simulation, as an update stops it (that one process, at once), takes the "
       "simulation's worker processes with it: none plays on, or waits for good with its books in memory",
       rc == 7 and len(first) == 2 and first == second, str((rc, first, second))[:400])


# ---- MS7 ---------------------------------------------------------------------------------------------------------------------
def _upload_checks(ck):
    import urllib.error
    import urllib.parse
    import app as A
    import boardshare
    import nba_dfs as N
    import nba_dfs_live as L
    import pc_worker as W
    sent, refuse = [], []
    with _Night() as E:
        s = N.parse_csv(E.csv())
        d = N.slate_date(s)
        L.register_pool(d, s["players"])
        L.want_alt(d)
        E.tick()
        E.lane()
        E.tick()
        played = E.lane()
        # two machines: the PC's folder holds the night, the site's everything but the second model's answer
        pc, site = boardshare._DIR, os.path.join(E.dir, "site")
        shutil.copytree(pc, site, ignore=lambda _d, names: [x for x in names if x.startswith((L.ALT_FILE, L.ALT_RES))])
        client, keep = A.app.test_client(), (A._SIM_TOKEN, W._api)

        def api(url, tok, path, data=None, headers=None, timeout=90):
            name = urllib.parse.parse_qs(path.split("?")[1])["name"][0]
            sent.append(name)
            boardshare._DIR = site
            try:
                r = client.post(path, data=data, headers=dict(headers or {}, **{"X-Sim-Token": tok}))
            finally:
                boardshare._DIR = pc
            code = 400 if name in refuse else r.status_code
            if code != 200:
                raise urllib.error.HTTPError("u", code, "refused", {}, None)
            return r.get_json()

        def on_site(fn):
            boardshare._DIR = site
            E._clear()
            try:
                return fn()
            finally:
                boardshare._DIR = pc
                E._clear()

        def look():
            got = N.load_projections(s, minutes_model=L.ALT)
            return got["minutes_model"], len(L.alt_requests()), L.alt_state(d)
        A._SIM_TOKEN, W._api = "guard-token", api
        try:
            before = on_site(look)
            W._upload_alt("u", "guard-token", d)
            after = on_site(look)
            ok_order = list(sent)
            # a night the door refuses for good (its size): the answer goes up as a failure saying why, not the night
            sent.clear()
            refuse.append(f"{L.ALT_FILE}{d}.pkl")
            W._upload_alt("u", "guard-token", d)
            big, big_sent = on_site(lambda: L.alt_result(d)[0]), list(sent)
            sent.clear()
            W._upload_alt("u", "guard-token", d)               # a failure's answer goes alone
            alone = list(sent)
        finally:
            A._SIM_TOKEN, W._api = keep
    night, answer = f"{L.ALT_FILE}{d}.pkl", f"{L.ALT_RES}{d}.pkl"
    ck("MS7 the second model's night through the PC's own upload and the site's own door: the night, then its small "
       "answer; the site serves the standard model until both are there and the newer one after, and asks the PC for "
       "nothing more; a night the door refuses for its size becomes a failure the card can show, sent alone after that",
       played == ["alt"] and before[0]["served"] == "standard" and before[1] == 1 and before[2]["pending"] is True
       and after[0]["served"] == L.ALT and after[1] == 0 and after[2]["pending"] is False
       and ok_order == [night, answer] and big_sent == [night, answer] and "too large" in (big or {}).get("why", "")
       and alone == [answer], str((played, before, after, ok_order, big_sent, big, alone))[:900])


# ---- UI1 ---------------------------------------------------------------------------------------------------------------------
_DRIVE = r"""
const { chromium } = require("playwright");
(async () => {
  const base = process.argv[2], out = {};
  const b = await chromium.launch(); const ctx = await b.newContext({ viewport: { width: 412, height: 915 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage(); const errs = []; page.on("pageerror", (e) => errs.push(String(e.message).slice(0, 200)));
  await page.addInitScript(() => { try { Object.defineProperty(navigator, "serviceWorker", { value: { register: () => Promise.resolve({}),
    getRegistrations: () => Promise.resolve([]), addEventListener: () => {}, controller: null } }); } catch (e) { /* fine */ } window.confirm = () => true; });
  const get = (w) => page.evaluate((u) => fetch(u).then((r) => r.text()), "/__guard/" + w);
  const settle = async () => { await page.waitForFunction(() => !_ND.busy && !_ND.refreshing, null, { timeout: 20000 }); await page.waitForTimeout(120); };
  await page.goto(base + "/", { waitUntil: "load" }); await page.waitForTimeout(500);
  out.mm0 = await page.evaluate(() => [_ndSettings.minutes_model, _ndSettings.mm_by]);   // the file's own default, before anything is read
  await page.evaluate(() => { localStorage.setItem("vigil.nbadfs.settings", '{"minutes_model":"","mm_by":"me"}'); showPage("nba", "dfs"); }); await page.waitForTimeout(500);
  const N = JSON.parse(await get("names")), csv = await get("csv");
  await page.evaluate((t) => { window.__el = document.querySelector(".nd-body").parentElement; const x = document.querySelector('[data-nd="paste"]'); x.value = t; x.dispatchEvent(new Event("change", { bubbles: true })); }, csv);
  await page.waitForTimeout(250); await settle();
  const poll = async () => { await page.evaluate(() => _ndPoll(window.__el)); await settle(); };
  const held = () => page.$$eval(".nd-held li b:first-child", (x) => x.map((y) => y.textContent));
  const row = (id) => page.evaluate((nm) => { const p = _ND.slate.players.find((x) => x.name === nm); const tr = [...document.querySelectorAll(".nd-pool tr")].find((t) => t.textContent.includes(nm)); return { avail: p.avail, mean: p.mean, cell: tr ? tr.children[9].innerText.replace(/\s+/g, " ") : "" }; }, N[id]);
  const lus = () => page.evaluate(() => JSON.stringify(_ND.lineups));
  const means = () => page.evaluate(() => JSON.stringify(_ND.slate.players.map((p) => [p.name, p.mean, p.minutes && p.minutes.mean])));
  await get("tick"); await get("lane"); await get("tick"); await poll();
  out.held = await held(); out.order = await page.evaluate(() => _ND.slate.players.filter((p) => p.avail === "confirm" && p.mean != null).sort((a, b) => b.value_per_k - a.value_per_k).map((p) => p.name));
  await page.evaluate(() => _ndBuild(window.__el)); await settle(); const lu0 = await lus(); out.built = JSON.parse(lu0).length;
  await page.evaluate(() => { const f = [...document.querySelectorAll(".nd-livebox details")].find((d) => /Freshness/.test(d.textContent)); f.open = true; });
  await page.focus('[data-ndset="team_max"]'); await page.keyboard.type("3");
  await get("clear"); await get("tick"); await poll();
  out.cleared = await row("cleared"); out.dkout = await row("dkout"); out.held2 = await held();
  out.typing = await page.evaluate(() => [document.activeElement.dataset.ndset, document.activeElement.value]);
  out.fold = await page.evaluate(() => [...document.querySelectorAll(".nd-livebox details")].find((d) => /Freshness/.test(d.textContent)).open);
  // typing in the table itself (a minutes limit in an open row): that part waits, and is redrawn once he leaves it
  await page.evaluate((nm) => { const p = _ND.slate.players.find((x) => x.name === nm); _ND.open[p.id] = true; _ndRedraw(window.__el, ["nd-pool"]); }, N.other);
  await page.focus('[data-nd="ovmin"]'); await page.keyboard.type("2");
  await get("out"); await get("tick"); await get("lane"); await get("tick"); await poll();
  out.busybox = [await page.evaluate(() => [document.activeElement.dataset.nd, document.activeElement.value]), await row("later")];
  await page.evaluate(() => document.activeElement.blur()); await poll(); out.later = await row("later");
  out.same = (await lus()) === lu0; out.head = await page.$eval(".nd-luhead", (x) => x.innerText.replace(/\s+/g, " "));
  out.csv = await page.evaluate(async (nm) => { let t = null; const o = URL.createObjectURL; URL.createObjectURL = (bl) => { bl.text().then((x) => { t = x; }); return "blob:x"; };
    HTMLAnchorElement.prototype.click = function () {}; await _ndPoolCsvNow(window.__el); await new Promise((r) => setTimeout(r, 150)); URL.createObjectURL = o;
    const L = t.split("\n"), H = L[0].split(","), V = L.find((x) => x.startsWith(nm)).split(","); return Object.fromEntries(H.map((k, i) => [k, V[i]])); }, N.cleared);
  // the switch is on until he unticks it himself: a new device, one that kept "" from before 12-23, his own untick, his tick
  out.mmdef = await page.evaluate(() => { const keep = _ndSettings, was = localStorage.getItem(_ND_KEY); const fresh = { n: "1", minutes_model: "headroom", mm_by: "" };
    const got = [null, '{"n":"3","minutes_model":""}', '{"n":"3","minutes_model":"","mm_by":"me"}', '{"minutes_model":"headroom","mm_by":"me"}', '{"minutes_model":"headroom"}'].map((v) => {
      if (v == null) localStorage.removeItem(_ND_KEY); else localStorage.setItem(_ND_KEY, v);
      _ndSettings = Object.assign({}, fresh); _ndLoadSettings(); return [_ndSettings.n, _ndSettings.minutes_model, _ndReq({}).minutes_model || ""]; });
    _ndSettings = Object.assign(keep, { mm_by: "" }); localStorage.setItem(_ND_KEY, was); return got; });   // his taps below must mark themselves
  out.off = await page.$eval('[data-nd="mm"]', (x) => x.checked); const std = await means();
  await page.click('[data-nd="mm"]'); await page.waitForTimeout(150); await settle(); out.waiting = [await page.$eval(".nd-modelbox", (x) => x.innerText.replace(/\s+/g, " ")), (await means()) === std];
  await get("tick"); await get("lane"); await poll(); out.on = [await page.$eval(".nd-modelbox", (x) => x.innerText.replace(/\s+/g, " ")), await page.$eval(".nd-headbox", (x) => x.innerText), (await means()) !== std];
  await page.evaluate(() => _ndBuild(window.__el)); await settle(); out.builton = await page.$eval(".nd-lubox", (x) => x.innerText);
  await page.click('[data-nd="mm"]'); await page.waitForTimeout(150); await settle(); out.offagain = [(await means()) === std, await get("wanted"), await page.evaluate(() => { const k = JSON.parse(localStorage.getItem(_ND_KEY)); return [k.minutes_model, k.mm_by]; })];
  await get("relist"); await get("tick"); await poll(); out.relisted = await held();
  await page.click(".nd-held .nd-conf"); await page.waitForTimeout(120); out.tap = await page.$eval(".nd-held .nd-conf", (x) => x.textContent);
  await page.evaluate(() => { _ndSettings.team_max = ""; }); await page.evaluate(() => _ndBuild(window.__el)); await settle();
  out.allowed = await page.evaluate((nm) => { const p = _ND.slate.players.find((x) => x.name === nm); return _ND.lineups.some((l) => l.includes(p.id)); }, N.cleared);
  // DraftKings' own words again, in one tap: the newest file's, with everything he built left alone
  const lu1 = await lus(); await page.evaluate(() => { _ND.dg = "4242"; _ndDraw(window.__el); }); const ts0 = await page.evaluate(() => _ND.csvTs);
  await page.click('[data-nd="repool"]'); await page.waitForTimeout(150); await settle();
  out.repool = [(await lus()) === lu1, await row("other"), await page.evaluate((t) => _ND.csvTs > t && _ND.confirmed.length === 1, ts0)];
  // the morning's text pasted after it: the PC's recalculation keeps the newest file's words
  await page.evaluate((t) => { const x = document.querySelector('[data-nd="paste"]'); x.value = t; x.dispatchEvent(new Event("change", { bubbles: true })); }, csv);
  await page.waitForTimeout(250); await settle(); out.pasted = [await get("word"), await page.$eval(".nd-headbox", (x) => x.innerText)];
  // late swap answers beside its button, and the lineups outlive the page (2026-12-22, the owner: "nothing happens")
  await page.evaluate(() => _ndBuild(window.__el)); await settle(); const lu2 = await lus();
  const swap = () => page.evaluate(() => { const a = document.querySelector(".nd-swap"), t = document.querySelector(".nd-lutable"), b = document.querySelector('[data-nd="swap"]'); return [a ? a.innerText.replace(/\s+/g, " ") : null, !!a && a.getBoundingClientRect().top < t.getBoundingClientRect().top && a.getBoundingClientRect().top >= b.getBoundingClientRect().top]; });
  out.nswap = await page.evaluate(() => { document.querySelector('[data-nd="swap"]').click(); return document.querySelector(".nd-swap").innerText; });
  await page.waitForFunction(() => !(_ND.swap[0] || {}).busy, null, { timeout: 20000 }); out.swap = await swap(); out.swapsame = (await lus()) === lu2;
  await page.evaluate(() => { const real = _ndJSON, ids = _ND.lineups[0].slice(); const spare = _ND.slate.players.find((p) => !ids.includes(p.id));
    window._ndJSON = async (u, b) => (u.includes("lateswap") ? { locked: [{ slot: "PG", name: "Tipped <Man>" }], changes: [{ slot: "UTIL", out: "Old Man", in: spare.name }], lineup: { proven: true, lineup: ids.map((id, k) => ({ id: k === 7 ? spare.id : id })) } } : real(u, b)); });
  await page.click('[data-nd="swap"]'); await page.waitForTimeout(120); out.swapped = await swap();
  // the table moves on after the answer: it says so. His own edit drops an answer that was about another lineup
  out.since = await page.evaluate(() => { const s = _ND.slate, was = s.read_ts; s.read_ts = was + 60; const later = _ndSwapBox(0); s.read_ts = was; return [later.includes("tap Late swap again"), _ndSwapBox(0).includes("tap Late swap again")]; });
  out.edited = await page.evaluate(() => { const el = window.__el, keep = [_ND.swap[0], _ND.lineups[0].slice(), _ND.edit], got = [];
    for (const how of ["replace", "arrange"]) { _ND.swap[0] = keep[0]; _ND.edit = { i: 0, k: 7 };
      const n = document.createElement(how === "replace" ? "select" : "button"); n.dataset.nd = how; el.querySelector(".nd-body").appendChild(n);
      if (how === "replace") { n.innerHTML = `<option value="${keep[1][7]}" selected></option>`; n.dispatchEvent(new Event("change", { bubbles: true })); }
      else { n.dataset.arr = keep[1].join(","); n.click(); }
      got.push(_ND.swap[0] === undefined); }
    _ND.swap[0] = keep[0]; _ND.lineups[0] = keep[1]; _ND.edit = keep[2]; _ndDraw(el); return got; });
  await page.waitForTimeout(250); await settle();
  const txt = (q) => page.$$eval(q, (x) => (x.length ? x[0].innerText : ""));
  const mean = async () => [((await txt(".nd-luhead")).match(/mean ([\d.]+)/) || [])[1], await txt(".nd-lutot td:nth-child(4)")];
  await page.click('[data-nd="takeswap"]'); await page.waitForTimeout(150); await settle(); out.taken = await swap(); const lu3 = await lus(); out.moved = lu3 !== lu2; out.mean = await mean();
  out.moves = await page.evaluate(() => [_ndMoves([{ slot: "PG", out: "A", in: "B" }, { slot: "UTIL", out: "B", in: "C" }]), _ndMoves([{ slot: "PG", out: "A", in: "B" }, { slot: "UTIL", out: "B", in: "A" }]), _ndMoves([{ slot: "C", out: "A", in: "<i>" }])]);
  const conf = () => page.evaluate(() => JSON.stringify(_ND.confirmed)); out.conf = [await conf()];
  await page.reload({ waitUntil: "load" }); await page.waitForTimeout(500); await page.evaluate(() => { showPage("nba", "dfs"); }); await page.waitForTimeout(500);
  await page.evaluate((t) => { window.__el = document.querySelector(".nd-body").parentElement; const x = document.querySelector('[data-nd="paste"]'); x.value = t; x.dispatchEvent(new Event("change", { bubbles: true })); }, csv);
  await page.waitForTimeout(250); await settle(); out.kept = [(await lus()) === lu3, await page.$$eval(".nd-kept", (x) => x.map((y) => y.innerText).join(" "))]; out.conf.push(await conf()); out.mean = out.mean.concat(await mean());
  await page.evaluate(() => _ndBuild(window.__el)); await settle(); out.rebuilt = await page.$$eval(".nd-kept", (x) => x.length);
  // Save (2026-12-22, the owner: his phone resets the page; "I can just tap or click it and it brings it back up")
  const btn = () => txt(".nd-save"), list = () => page.evaluate(() => _ND.saved.map((r) => [r.dg, r.ids.join(","), r.confirmed.length]));
  const reopen = async () => { await page.evaluate(() => { localStorage.clear(); localStorage.setItem("vigil.nbadfs.settings", '{"minutes_model":"","mm_by":"me"}'); }); await page.reload({ waitUntil: "load" }); await page.waitForTimeout(400);
    await page.evaluate(() => { showPage("nba", "dfs"); window.__el = document.querySelector(".nd-body").parentElement; }); await page.waitForFunction(() => Array.isArray(_ND.saved), null, { timeout: 20000 }); await page.waitForTimeout(100); };
  await page.evaluate(() => { const b0 = document.querySelectorAll(".nd-lubox .nd-conf:not(.pk-on)"); for (const b of b0) b.click(); });
  out.save = [await btn()]; await page.click('[data-nd="save"]'); await page.waitForFunction(() => /Saved/.test(document.querySelector(".nd-save").innerText), null, { timeout: 20000 }); out.save.push(await btn(), await txt(".nd-saved")); out.mark = await page.$eval(".nd-save", (x) => getComputedStyle(x).color);
  await page.evaluate(() => { const l = _ND.lineups[0], sp = _ND.slate.players.find((p) => !l.includes(p.id) && p.mean != null); l[7] = sp.id; _ndDraw(window.__el); }); out.save.push(await btn());
  await page.click('[data-nd="save"]'); await page.waitForFunction(() => /Saved/.test(document.querySelector(".nd-save").innerText), null, { timeout: 20000 }); const one = await list(), sv1 = await lus(), cf1 = await conf();
  await page.evaluate(() => _ndLoadPool(window.__el, "4242")); await settle(); await page.evaluate(() => _ndBuild(window.__el)); await settle(); const sv2 = await lus();
  out.save.push(await btn());
  // a rebuilt lineup never passes for the saved one (2026-12-23, the owner: "the star kept saying saved by the lineup so I assumed it was the same one")
  const boxes = () => page.$$eval(".nd-notmine", (x) => x.map((y) => y.innerText.replace(/\s+/g, " ").trim())), look = () => page.$eval(".nd-save", (x) => getComputedStyle(x).color);
  out.other = [await boxes(), await page.evaluate(() => { const l = _ND.lineups[0], r = _ND.saved[0], nm = (x) => _ND.slate.players.find((p) => p.id === x).name; return [l.filter((x) => !r.ids.includes(x)).map(nm).join(", "), r.ids.filter((x) => !l.includes(x)).map(nm).join(", ")]; }), await look()];
  out.others = await page.evaluate(() => { const el = window.__el, keep = [_ND.lineups, _ND.checks, Object.assign({}, _ND.from)], l = keep[0][0], r = _ND.saved[0].ids, turn = (x, k) => [...x.slice(k), ...x.slice(0, k)], got = [];
    const show = (ls) => { _ND.lineups = ls; _ND.from = {}; _ND.checks = ls.map(() => null); _ndDraw(el); got.push([...document.querySelectorAll(".nd-notmine")].map((y) => y.innerText.replace(/\s+/g, " ").trim())); };
    show([l, turn(l, 1), turn(l, 2), turn(l, 3)]); show([l, turn(l, 1), r.slice(), turn(l, 3)]); show([turn(r, 1)]); show([r.slice()]); show([l.map(() => "")]);
    [_ND.lineups, _ND.checks, _ND.from] = keep; _ndDraw(el); return got; });
  await page.click('.nd-notmine [data-nd="opensaved"]'); await page.waitForTimeout(150); await settle();
  out.back = [await page.evaluate(() => [_ND.lineups.length, JSON.stringify(_ND.lineups[1]) === JSON.stringify(_ND.saved[0].ids)]), await page.$$eval(".nd-save", (x) => x.map((y) => y.innerText)), await boxes()];
  await page.click('[data-nd="save"]'); await page.waitForFunction(() => /Saved/.test(document.querySelector(".nd-save").innerText), null, { timeout: 20000 }); out.lists = [one, await list()];
  await reopen(); out.strip = [await page.evaluate(() => _ND.slate === null), await page.$$eval(".nd-savopen", (x) => x.map((y) => [y.innerText, y.getBoundingClientRect().height])), await page.evaluate(() => document.scrollingElement.scrollWidth)];
  await page.click(".nd-saved li:nth-child(2) .nd-savopen"); await page.waitForFunction(() => _ND.lineups.length > 0, null, { timeout: 20000 }); await settle();
  out.opened = [(await lus()) === sv1, (await conf()) === cf1, await btn(), await txt(".nd-luhead"), await page.evaluate(() => [_ND.dg, _ND.csvUndated, _ND.source, Math.round(document.querySelector(".nd-lu").getBoundingClientRect().top)]), await txt(".nd-saved")];
  await reopen(); await page.click(".nd-saved li:nth-child(1) .nd-savopen"); await page.waitForFunction(() => _ND.lineups.length > 0, null, { timeout: 20000 }); await settle();
  out.opened2 = [(await lus()) === sv2, await page.evaluate(() => _ND.dg), await btn()];
  await page.click('[data-nd="savtoggle"]'); await page.click(".nd-saved li:nth-child(2) .nd-savopen"); await page.waitForTimeout(150); await settle(); out.both = await page.evaluate(() => _ND.lineups.length);
  // the ✕ on a lineup: gone from the page and from every copy this browser keeps, its neighbours' own things follow them, an
  // unsaved one is asked about first; the saved lineups on the site are not touched
  out.rm = await page.evaluate(async () => {
    const el = window.__el, keep = [_ND.lineups, _ND.checks, _ND.from, _ND.swap, _ND.res, _ND.keptTs, _ND.msg, localStorage.getItem(_ND_LU_KEY), window.confirm], asks = [], got = {};
    const a = _ND.saved[0].ids.slice(), b = [...a.slice(1), a[0]], c = [...a.slice(2), ...a.slice(0, 2)], was = JSON.stringify(_ND.saved);
    window.confirm = (t) => { asks.push(t); return asks.length > 1; };
    _ND.lineups = [a, b, c]; _ND.checks = [null, null, null]; _ND.from = {}; _ND.swap = { 0: { error: "s0" }, 1: { error: "s1" }, 2: { error: "s2" } };
    _ND.res = { lineups: [{ n: 0 }, { n: 1 }, { n: 2 }], portfolio: { entries: 3 } }; _ndKeepLineups();
    const all = JSON.parse(localStorage.getItem(_ND_LU_KEY)); all.older = { ts: 1, until: 9e12, confirmed: [], lineups: [[...a.slice(3), ...a.slice(0, 3)]] }; all.next = { ts: 1, until: 9e12, confirmed: [], lineups: [["another", "slate"]] }; localStorage.setItem(_ND_LU_KEY, JSON.stringify(all));
    const x = (i) => { const n = document.createElement("button"); n.dataset.nd = "rmlu"; n.dataset.i = i; el.querySelector(".nd-body").appendChild(n); const d = window._ndDraw; window._ndDraw = () => {}; n.click(); window._ndDraw = d; n.remove(); };
    x(1); got.no = _ND.lineups.length;
    x(1); got.yes = [_ND.lineups.length, _ND.lineups[1] === c, _ND.swap[1].error, _ND.swap[2] === undefined, _ND.res.lineups.map((y) => y.n), _ND.res.portfolio, localStorage.getItem(_ND_LU_KEY).includes(JSON.stringify(b))];
    got.msg = _ND.msg; _ND.lineups = []; _ndRestoreLineups(); got.back = _ND.lineups.length;
    x(1); x(0); got.last = [_ND.lineups.length, _ND.res, Object.keys(JSON.parse(localStorage.getItem(_ND_LU_KEY))), asks.length]; _ndRestoreLineups(); got.none = _ND.lineups.length; got.saved = JSON.stringify(_ND.saved) === was;
    // an answer on its way for #2 finds it as #1; one for a lineup that is gone goes nowhere
    const real = window._ndJSON, dr = window._ndDraw; let go = []; window._ndDraw = () => {}; window._ndJSON = () => new Promise((r) => go.push(r)); window.confirm = () => true;
    _ND.lineups = [a, b, c]; _ND.checks = [null, null, null]; _ND.from = {}; _ND.swap = {}; _ND.saving = {};
    const call = window._ndSavedCall; window._ndSavedCall = () => new Promise((r) => go.push(r));
    const p2 = _ndLateSwap(el, 1), p3 = _ndLateSwap(el, 2), p4 = _ndSave(el, 1); x(0); x(1); go[0]({ error: "two" }); go[1]({ error: "three" }); go[2]({ id: "new" }); await p2; await p3; await p4;
    got.flight = [_ND.swap[0].error, Object.keys(_ND.swap).length, _ND.from[0], Object.keys(_ND.saving).length]; window._ndSavedCall = call; window._ndJSON = real; window._ndDraw = dr;
    [_ND.lineups, _ND.checks, _ND.from, _ND.swap, _ND.res, _ND.keptTs, _ND.msg] = keep; localStorage.setItem(_ND_LU_KEY, keep[7]); window.confirm = keep[8]; _ndDraw(el);
    got.btn = [...document.querySelectorAll('[data-nd="rmlu"]')].map((y) => [y.innerText, y.getAttribute("aria-label")]);
    return got; });
  // a change too small to matter is "leave it"; his last change goes with the question
  out.small = await page.evaluate(async () => {
    const was = _ND.swap, real = window._ndJSON, took = _ND.took, base = { locked: [{ name: "L" }], changes: [{ slot: "C", out: "A", in: "B" }], lineup: { proven: true }, held: [], gain: 1.3, bar: 3, worth: false };
    const say = (o) => { _ND.swap = { 0: Object.assign({}, base, o) }; const d = document.createElement("div"); d.innerHTML = _ndSwapBox(0); return [d.textContent.replace(/\s+/g, " "), !!d.querySelector("details [data-nd=takeswap]"), !!d.querySelector("[data-nd=takeswap]")]; };
    const got = [say({}), say({ bar: 5, locked: [] }), say({ worth: true, gain: 4.2 }), say({ worth: true, gain: -2, held: ["Hurt <Man>"] }), say({ worth: null, gain: 0 }), say({ gain: -2 })];
    let body = null; window._ndJSON = async (u, b) => { body = b; return { error: "x" }; }; _ND.took = { [JSON.stringify(_ND.lineups[0])]: 123, other: 999 }; await _ndLateSwap(window.__el, 0); const sent = [body.changed_ts];
    const r = _ndSavedOf(0), had = r && r.changed_ts; if (r) { r.changed_ts = 456; await _ndLateSwap(window.__el, 0); sent.push(body.changed_ts); r.changed_ts = had; }
    window._ndJSON = real; _ND.took = took; _ND.swap = was; _ndDraw(window.__el); return [got, sent, !!r]; });
  await page.click('[data-nd="savtoggle"]'); await page.click('.nd-saved li:nth-child(1) [data-nd="delsaved"]'); await page.waitForFunction(() => _ND.saved.length === 1, null, { timeout: 20000 }); out.deleted = [await list(), await btn()];
  // a taken change says Save change only while there is a saved copy to change; and a read that failed in between never
  // leaves one slate's lineups and confirmations on the next one
  out.words = await page.evaluate(() => { const on = _ND.lineups.findIndex((l, i) => _ndSavedOf(i)), off = _ND.lineups.findIndex((l, i) => !_ndSavedOf(i)); const say = (i) => { _ND.swap[i] = { done: [{ slot: "C", out: "A", in: "B" }] }; const t = _ndSwapBox(i); delete _ND.swap[i]; return t.includes("Tap Save change"); }; return [say(on), say(off)]; });
  out.failed = await page.evaluate(async () => { const real = _ndJSON, was = _ND.slate, el = window.__el, had = [_ND.lineups.length, _ND.confirmed.length];
    window._ndJSON = async () => ({ error: "the server answered 502" }); await _ndReadSlate(el); const gone = _ND.slate === null;
    window._ndJSON = async (u) => (u.includes("/slate") ? Object.assign({}, was, { signature: "another", players: [] }) : { error: "x" }); await _ndReadSlate(el);
    window._ndJSON = real; return [had, gone, _ND.lineups.length, _ND.confirmed.length]; });
  out.width = await page.evaluate(() => document.scrollingElement.scrollWidth); out.errors = errs;
  console.log("RESULT " + JSON.stringify(out)); await b.close();
})().catch((e) => { console.log("FAILED " + String(e && e.stack || e).slice(0, 900)); process.exit(1); });
"""


def _browser_checks(ck):
    import guards_auto_mobile as MB
    js = open(os.path.join(_ROOT, "static", "nbadfs.js"), encoding="utf-8").read()
    seg = js[js.index("async function _ndPoll("):js.index("async function _ndOverride(")]
    static = ("_ndBuild" not in seg and "_ND.lineups" not in seg and "Vigil keeps a held player out of every lineup until you confirm him" in js
              and "if (_ndSettings.minutes_model) b.minutes_model = _ndSettings.minutes_model;" in js
              and js.count("csv: _ND.csv") == 1 and "csv_ts: _ND.csvTs" in js)
    node, path = MB._playwright()
    if not node:
        ck(f"UI1 the browser run is skipped here ({path}); the page's update never builds or touches a lineup, and every "
           "request carries the file's own time and the switch through one function", static)
        return
    import app as A
    from flask import Flask
    from werkzeug.middleware.dispatcher import DispatcherMiddleware
    from werkzeug.serving import make_server, WSGIRequestHandler
    import nba_dfs_live as L

    class _Quiet(WSGIRequestHandler):
        def log(self, *a, **k):
            pass
    with _Night() as E:
        nm = E.nm
        ctl = Flask("guard-control")

        @ctl.route("/<what>")
        def do(what):
            if what == "names":
                return json.dumps({"cleared": nm(1002), "dkout": nm(1004), "later": nm(1021), "other": nm(1010)})
            if what == "csv":
                return E.csv({1002: "Q", 1004: "O"})
            if what == "wanted":
                return json.dumps(L._load(L.ALT_WANT))
            if what == "word":
                return next(p["status"] for p in L._load(L.POOLS_FILE)[E.G.DATE]["players"] if p["name"] == nm(1010)) or "none"
            if what == "clear":
                E.rows["900"] = [("AAA", nm(1000), "Out")]
            elif what == "relist":
                E.rows["900"] = [("AAA", nm(1000), "Out"), ("AAA", nm(1002), "Day-To-Day")]
            elif what == "out":
                E.rows["901"] = [("BBB", nm(1013), "Out"), ("CCC", nm(1021), "Out")]
            elif what == "tick":
                E.tick()
            elif what == "lane":
                E.lane()
            return "ok"
        import nba_dfs as N
        keep_pool = N.fetch_pool
        N.fetch_pool = lambda dg: {"csv": E.csv({1002: "Q", 1004: "O", 1010: "O"}), "draft_group_id": int(dg),
                                   "source": "draftkings", "age_s": 0.0, "fetched_ts": time.time()}
        # The page boots the whole site: every other route is answered here. Let through, they start the boards' own
        # background builds in this process, which went looking for the network long after this check (it failed the
        # next guard file, which counts connections: BR6, 2026-12-22).
        ours = ("/api/nba/dfs/", "/api/tiers")

        def site(env, start):
            if env.get("PATH_INFO", "").startswith("/api/") and not env["PATH_INFO"].startswith(ours):
                start("503 Service Unavailable", [("Content-Type", "application/json")])
                return [b'{"error": "not in this check"}']
            return A.app(env, start)
        reached, keep_conn = [], socket.create_connection
        keep_saved = os.environ.get("VIGIL_LINEUPS_PATH")
        os.environ["VIGIL_LINEUPS_PATH"] = os.path.join(E.dir, "vigil_lineups.json")     # never beside a real ledger

        def reach(address, *a, **k):
            reached.append(address)
            return keep_conn(address, *a, **k)
        socket.create_connection = reach
        srv = make_server("127.0.0.1", 0, DispatcherMiddleware(site, {"/__guard": ctl}), threaded=True, request_handler=_Quiet)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            f = os.path.join(E.dir, "drive.js")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(_DRIVE)
            r = subprocess.run([node, f, f"http://127.0.0.1:{srv.server_port}"], capture_output=True, text=True, timeout=150,
                               env=dict(os.environ, NODE_PATH=path))
        finally:
            N.fetch_pool, socket.create_connection = keep_pool, keep_conn
            os.environ.pop("VIGIL_LINEUPS_PATH")
            if keep_saved is not None:
                os.environ["VIGIL_LINEUPS_PATH"] = keep_saved
            srv.shutdown()
            th.join(timeout=10)
        line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")), None)
        o = json.loads(line[7:]) if line else {}
        c, w = o.get("cleared") or {}, o.get("csv") or {}
        want = {} if not o else {
            "held, best value first": o["held"] == o["order"] == [nm(1002), nm(1021)] and o["built"] >= 1,
            "cleared without a tap": c["avail"] == "ok" and "off ESPN's list" in c["cell"] and o["held2"] == [nm(1021)],
            "DraftKings' Out stands": o["dkout"]["avail"] == "out" and "DK file" in o["dkout"]["cell"],
            "typing in the settings": o["typing"] == ["team_max", "3"], "the open fold": o["fold"] is True,
            "typing in the table": o["busybox"][0] == ["ovmin", "2"],
            "the later Out": o["later"]["avail"] == "out" and o["later"]["mean"] is None and "Out" in o["later"]["cell"],
            "the built lineup": o["same"] is True and "when built" in o["head"],
            "the CSV": w["dk_status"] == "Q" and w["minutes_model"] == "standard" and w["status_read"].endswith(" MT")
            and w["simulated"].endswith(" MT") and w["status"].startswith("No designation"),
            "the switch waits": o["off"] is False and "Not ready yet" in o["waiting"][0] and o["waiting"][1] is True,
            "the switch lands": "this table and your next build use it" in o["on"][0]
            and o["on"][2] is True and "newer minutes model (unproven)" in o["on"][1] and "Built on the newer minutes model (unproven)" in o["builton"],
            "the switch goes back": o["offagain"][0] is True and json.loads(o["offagain"][1]) == {} and o["offagain"][2] == ["", "me"],
            "the switch is on until he unticks it": o["mm0"] == ["headroom", ""] and o["mmdef"] == [["1", "headroom", "headroom"], ["3", "headroom", "headroom"], ["3", "", ""],
                                                                   ["1", "headroom", "headroom"], ["1", "headroom", "headroom"]],
            "one tap": nm(1002) in o["relisted"] and "Confirmed" in o["tap"] and o["allowed"] is True,
            "the reload": o["repool"][0] is True and o["repool"][1]["avail"] == "out" and "DK file" in o["repool"][1]["cell"]
            and o["repool"][2] is True, "the paste": o["pasted"][0] == "O" and "pasted text (loaded " in o["pasted"][1],
            "late swap says it is working": "looking at the games that have not started" in o["nswap"],
            "late swap before the first tip": "none of this lineup's games has started" in o["swap"][0]
            and "same job as Build" in o["swap"][0] and o["swapsame"] is True,
            "its answer is by the button": o["swap"][1] is True and o["swapped"][1] is True,
            "late swap after a tip": "1 locked (Tipped <Man>)" in o["swapped"][0] and "Old Man" in o["swapped"][0]
            and "Use it" in o["swapped"][0],
            "a taken swap": o["moved"] is True and "make the same change in your DraftKings entry" in o["taken"][0],
            "news after the answer": o["since"] == [True, False], "his own edit drops the answer": o["edited"] == [True, True],
            "who leaves and who comes in": o["moves"][0].startswith("<b>A</b> out, <b>C</b> in. Slot by slot: PG A → <b>B</b>")
            and o["moves"][1].startswith("the same players in other slots") and o["moves"][2] == "C A → <b>&lt;i&gt;</b>",
            "the head's mean is the lineup's": o["mean"][0] == o["mean"][1] and o["mean"][2] == o["mean"][3],
            "the lineups outlive the page": o["kept"][0] is True and "kept in this browser" in o["kept"][1],
            "so do his confirmations": o["conf"][0] == o["conf"][1] and json.loads(o["conf"][0]),
            "a new build is not an old lineup": o["rebuilt"] == 0,
            "the Save button's words": o["save"][0] == "☆ Save" and o["save"][1] == "✓ Saved" and "Saved lineups (1)" in o["save"][2]
            and o["save"][3] == "Save change" and o["save"][4] == "Not saved · Save",
            "a rebuilt lineup is not the saved one": len(o["other"][0]) == 1 and o["other"][0][0].startswith("Not the lineup you saved (")
            and all(o["other"][1]) and f"In: {o['other'][1][0]}. Out: {o['other'][1][1]}. Yours has not changed. Open my saved lineup" in o["other"][0][0]
            and o["other"][2] != o["mark"],
            "said once over a portfolio": [len(x) for x in o["others"]] == [1, 1, 1, 0, 0] and o["others"][0][0].startswith("None of these 4 is a lineup you saved. Yours has not changed.")
            and o["others"][1][0].startswith("Only #3 is a lineup you saved.") and "The same players in other spots." in o["others"][2][0],
            "one tap brings the saved one beside it": o["back"][0] == [2, True] and o["back"][1] == ["Not saved · Save", "✓ Saved"]
            and len(o["back"][2]) == 1 and "Yours is #2." in o["back"][2][0],
            "a change is saved over its own copy": len(o["lists"][0]) == 1 and len(o["lists"][1]) == 2
            and o["lists"][1][0][0] == "4242" and o["lists"][1][1] == o["lists"][0][0] and o["lists"][0][0][0] is None,
            "the list stands before any slate": o["strip"][0] is True and len(o["strip"][1]) == 2 and o["strip"][2] <= 412
            and all("$" in t and "game classic" in t and h >= 44 for t, h in o["strip"][1]),
            "one tap brings it back": o["opened"][0] is True and o["opened"][1] is True and o["opened"][2] == "✓ Saved"
            and "saved" in o["opened"][3] and o["opened"][4][:3] == ["", True, "pasted text"] and 60 <= o["opened"][4][3] <= 400
            and "Saved lineups (2)" in o["opened"][5],
            "off DraftKings' slate, read again": o["opened2"] == [True, "4242", "✓ Saved"] and o["both"] == 2,
            "deleted": len(o["deleted"][0]) == 1 and o["deleted"][1] == "Not saved · Save", "Save change only with a copy": o["words"] == [True, False],
            "✕ takes a lineup off the page": o["rm"]["no"] == 3 and o["rm"]["yes"] == [2, True, "s2", True, [0, 2], None, False]
            and "Your saved lineups are still in the list" in o["rm"]["msg"] and o["rm"]["back"] == 2 and o["rm"]["last"] == [0, None, ["next"], 3] and o["rm"]["flight"] == ["two", 1, "new", 0]
            and o["rm"]["none"] == 0 and o["rm"]["saved"] is True and o["rm"]["btn"] == [["✕", f"Remove lineup #{k} from this page"] for k in (1, 2)],
            "too small to matter: leave it": o["small"][0][0][0].startswith("Late swap: 1 locked (L). Leave it. The best change left is only 1.3 projected points better, too little to matter. See it anyway")
            and o["small"][0][0][1] is True and "you changed this lineup within the hour, so the next change has to be worth 5 points" in o["small"][0][1][0]
            and "Better for the open slots by 4.2 points: C A → B. Use it" in o["small"][0][2][0] and o["small"][0][2][1:] == [False, True]
            and "Hurt <Man> may not play" in o["small"][0][3][0] and "Better for the open slots: C A → B." in o["small"][0][3][0]
            and "Better for the open slots: C A → B." in o["small"][0][4][0]
            and "Leave it. Nothing left adds projected points. See it anyway" in o["small"][0][5][0],
            "his last change goes with the question": o["small"][1:] == [[123, 456], True],
            "a failed read between two slates": o["failed"][0][0] == 2 and o["failed"][0][1] >= 1 and o["failed"][1:] == [True, 0, 0],
            "the screen": o["width"] <= 412 and o["errors"] == [], "no network": reached == []}
        ok = bool(want) and static and all(want.values())
        why = str([k for k, v in want.items() if not v] or (r.stdout[-900:] + r.stderr[-300:])) + " " + json.dumps(
            {k: o.get(k) for k in ("held", "held2", "busybox", "later", "head", "waiting", "offagain", "relisted", "tap",
                                   "allowed", "repool", "pasted", "nswap", "swap", "swapsame", "swapped", "taken",
                                   "moved", "moves", "mean", "conf", "kept", "rebuilt", "since", "edited", "save", "lists",
                                   "other", "others", "back", "mark", "strip", "opened", "opened2", "both", "deleted", "words", "failed", "rm", "small")}) + str(reached[:3])
    ck("UI1 the real page at 412 px, the app's own routes, a night played through: the held players lead the card, best "
       "value first; when ESPN drops one the table, the strip and the next build let him in without a tap, while "
       "DraftKings' own Out stays out; the setting he is typing, a minutes limit typed inside the table and the folds he "
       "opened are left alone; an Out read later reaches the table once the PC lands, and the lineup he built keeps "
       "its players, its own figure beside today's; the CSV says whose word each status is, when it was read and "
       "simulated and on which minutes model; the switch says it is waiting, changes over by itself, labels the table "
       "and the lineups unproven, and gives the standard figures back; one tap on the strip lets a held man into the "
       "next build; Reload takes DraftKings' newest words and leaves his lineups and confirmations alone, and old text "
       "pasted after it does not undo them for the PC; Late swap answers beside its own button (working, nobody locked "
       "yet, or who is locked and what is better, who leaves and who comes in before the slots), says when the table has "
       "moved on since, and goes when he edits the lineup himself; a taken change says to make it on DraftKings and the "
       "lineup's head shows its own mean, and the lineups and his confirmations are back "
       "after the page is closed and opened; Save keeps a lineup on the site: after a reload that empties the browser the "
       "list stands above everything with no slate loaded, one tap reads that slate again and brings back the lineup and "
       "his confirmations; a rebuilt lineup never passes for the saved one (amber, who is in and who is out, once over a "
       "portfolio, and one tap to the saved one), a change is saved over its own copy, and ✕ deletes it; ✕ on a lineup takes it off the page and out of the browser for good, asked first when it is not saved, "
       "the others keeping what is theirs; a change too small to matter reads \"Leave it\", the names one tap away; nothing wider than the screen, no "
       "script error", ok, why if not ok else "")


def _waiting_checks(ck):
    import errlog
    import nba_dfs as N
    import nba_dfs_live as L
    notes, keep, got = [], errlog.note, {}
    with _Night() as E:
        errlog.note = lambda code, *a, **k: notes.append((code, k.get("msg"))) if code == "NBAALT-slow" else keep(code, *a, **k)
        try:
            d, s = E.G.DATE, N.parse_csv(E.csv())
            L.register_pool(d, s["players"])
            L.want_alt(d)
            live, ovs, t, pool = {"games": {}}, {}, time.time(), L._load(L.POOLS_FILE)[d]

            def step(at, five=()):
                """The pass's own part at `at`, the file marking `five` (a club's five men) as starting."""
                rows = [dict(p, starter=(N._norm(p["name"]) in five)) for p in pool["players"]]
                L._alt_step(live, E.gl, ovs, {d: dict(pool, players=rows)}, at)
                r = L._load(L.ALT_REQ)[d]
                st = L.alt_state(d, at)
                return round(r["req_ts"] - t), None if st["since"] is None else round(st["since"] - t), st["tries"], st["pending"]
            club = s["players"][0]["team"]
            men = [N._norm(p["name"]) for p in s["players"] if p["team"] == club]
            got["asked"] = step(t)
            got["five"] = step(t + 200, set(men[:5]))
            got["same"] = step(t + 300, set(men[:5]))
            before = len(notes)
            got["slow"] = step(t + 601, set(men[:5]))
            got["again"] = step(t + 700, set(men[:5]))
            got["told"] = (before, [m for _c, m in notes])
            got["six"] = step(t + 800, set(men[1:6]))
            got["still told once"] = (step(t + 900, set(men[1:6])), len(notes))
            L._alt_answer(d, L._load(L.ALT_REQ)[d], ts=t + 850, n=1)
            got["landed"] = step(t + 950, set(men[1:6]))
            got["moved"] = step(t + 960, set(men[:5]))                  # ... then two updates, the first played to its
            older = dict(L._load(L.ALT_REQ)[d])                          # end after the second came
            got["moved2"] = step(t + 980, set(men[1:6]))
            L._alt_answer(d, older, ts=t + 990, n=1)
            got["older landed"] = step(t + 995, set(men[1:6]))
            L._alt_answer(d, L._load(L.ALT_REQ)[d], ts=t + 997, n=1)
            step(t + 998, set(men[1:6]))
            got["next"] = step(t + 1000, set(men[:5]))
        finally:
            errlog.note = keep
    js = open(os.path.join(_ROOT, "static", "nbadfs.js"), encoding="utf-8").read()
    said, picker = {}, []
    if shutil.which("node"):
        live_fn = js[js.index("function _ndLive() {"):]
        live_fn = live_fn[:live_fn.index("\n}\n") + 3]
        pick_fn = js[js.index("function _ndSlatePicker() {"):]
        pick_fn = pick_fn[:pick_fn.index("\n}\n") + 3]
        code = """
const _ND = {dg: "", open: {}}, _ndEsc = (x) => String(x == null ? "" : x), _ndMT = (t) => t == null ? "–" : "T" + t;
const _ndLobbyMT = () => "Fri 10:00", _ndTeamReports = () => "", _ndFresh = () => "", _ndSettings = {};
""" + live_fn + pick_fn + """
const view = (mm, p, alt) => { _ND.slate = {projections: {minutes_model: mm}}; _ND.live = {games: [], changes: [], recalc_pending: p, alt};
  let h; try { h = _ndLive(); } catch (e) { h = "ERR " + e; } return h.replace(/<[^>]*>/g, ""); };
const out = {
  first: view({served: "standard"}, {why: "w", since: 5}, {tries: 1}),
  again: view({served: "headroom", ts: 3}, {why: "w", since: 5}, {tries: 3}),
  std: view({}, {why: "busy", since: 7}, null)};
_ND.slates = [
  {draft_group_id: 1, contest_type: 70, games: 5, n_contests: 465, top_name: "NBA $400K  Holiday BBall Special [$100K to 1st]"},
  {draft_group_id: 2, contest_type: 70, games: 2, n_contests: 9, tag: "(Night)", top_name: "NBA $5.7K Courtside Special (Must Fill) (Night)"},
  {draft_group_id: 3, contest_type: 81, games: 1, matchup: "DEN @ GSW", n_contests: 4, top_name: "NBA Showdown $100K Holiday Finale [$25K to 1st] (DEN @ GSW)"},
  {draft_group_id: 4, contest_type: 70, games: 3, in_progress: true, last_start_ts: 9, top_name: ""}];
out.opts = _ndSlatePicker().split("</option>").map((x) => x.replace(/<[^>]*>/g, "")).slice(1, 5);
console.log(JSON.stringify(out));
"""
        r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
        try:
            said = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            said = {"error": (r.stdout + r.stderr)[-500:]}
        picker = said.get("opts") or []
    words = not shutil.which("node") or (
        "asked for T5)" in said.get("first", "") and "started over" not in said["first"] and "You can build now" in said["first"]
        and "the standard model's numbers" in said["first"] and "started over 2×" in said["again"]
        and "last finished numbers, from T3" in said["again"] and "Recalculation pending since T7 (busy)" in said["std"]
        and picker == ["Fri 10:00 · Classic, 5 games · $400K Holiday BBall Special · 465 contests",
                       "Fri 10:00 · Classic, 2 games (Night) · $5.7K Courtside Special · 9 contests",
                       "Fri 10:00 · DEN @ GSW showdown · $100K Holiday Finale · 4 contests",
                       "Fri 10:00 · Classic, 3 games · in progress · late swap until T9"])
    ck("MS8 a night waiting for the second minutes model says since when it was first asked for, however often the inputs "
       "moved, and how many times it was started over; past ten minutes it is ledgered, once; a simulation that lands "
       "ends the wait and the next one starts its own; the card says what the table shows meanwhile and that he can build "
       "on it; the slate picker names each slate's biggest contest",
       got["asked"] == (0, 0, 1, True) and got["five"] == (200, 0, 2, True) and got["same"] == (200, 0, 2, True)
       and got["slow"] == got["again"] == (200, 0, 2, True) and got["told"] == (0, ["no newer-minutes simulation in 10 min over 2 request(s)"])
       and got["six"] == (800, 0, 3, True) and got["still told once"] == ((800, 0, 3, True), 1)
       and got["landed"] == (800, None, None, False) and got["moved"] == (960, 960, 1, True)
       and got["moved2"] == (980, 960, 2, True) and got["older landed"] == (980, 980, 1, True) and got["next"] == (1000, 1000, 1, True) and words, str((got, said))[:1700])


def _windows_checks(ck):
    import win_nba_child
    got = win_nba_child.main()
    ck("MS9 the lane's real child, started as the lane starts it, answers after using the simulation's own worker processes, "
       "with the null device as its standard input by then (on Windows they stopped at the pipe it watches: "
       ".github/workflows/windows.yml runs this there), and still ends when the lane goes away in the middle of it",
       got["ok"] and got["end_secs"] < 10, str(got))


def run(ck):
    import traceback
    for label, fn in (("HS1", _cleared_checks), ("HS2/HS3", _gate_checks), ("HS4", _pool_checks), ("HS5/HS6", _sig_checks),
                      ("MS1-MS3", _switch_checks), ("MS4-MS6", _lane_checks), ("MS7", _upload_checks), ("MS8", _waiting_checks), ("MS9", _windows_checks), ("UI1", _browser_checks)):
        try:
            fn(ck)
        except Exception as e:
            ck(f"{label} (the checks raised)", False, f"{type(e).__name__}: {e} " + traceback.format_exc()[-900:])


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {str(detail)[:1800]}"))
    t_all = time.time()
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed ({time.time() - t_all:.0f} s)")
    sys.exit(1 if FAIL else 0)
