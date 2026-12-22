"""Guards for the NBA DFS injury watch, recalculation and the owner's overrides (2026-12-02; nba_dfs_live.py, the
context-aware stale limit in nba_availability, the /api/nba/dfs/override and /live routes, static/nbadfs.js).
Section NL.

  NL1  the watch: only games inside 90 minutes of their tip are read, each at most every 5 minutes, at most
       MAX_READS_PER_TICK a pass, PACE_S apart, none before T-90 or after the tip; a failed read keeps the last
       listing and is tried again next cadence
  NL2  the change log: a listing that moves between two reads logs each move with ESPN's words and the read time
  NL3  the recalculation goes through the projection model itself (nba_dfs_proj.build(simulate=True), the real
       module, on the projection audit's synthetic league): a man the watch newly reads OUT is out and his
       teammates' figures are EXACTLY the model's own for that absence (the pool marking him out, same seed) --
       teammates-out applied once; the other game is bit for bit unchanged and logs nothing; the card serves the
       recalculation (newer than the store, covering the file; worlds float32 under the server's cap) and falls
       back to the store for a file it does not cover
  NL4  the stale limit near the tip: from 30 minutes before a game's tip a read older than 10 minutes is stale (the
       gate holds the player for a confirmation, in the pool and in validate); before that the hour stands; a watch
       read that changed nothing still refreshes the read time
  NL5  the owner's overrides: OWNER-CONFIRMED, time-stamped, expiring at the tip, refused after it; "out" is OUT in
       the gate whatever a read says; "starting" lets a questionable man in without a confirmation and beats
       DraftKings' (older) file, unless ESPN lists him OUT in a NEWER read; a minutes limit is recorded and shown NOT
       YET APPLIED (the model takes no cap); the routes answer and sit behind the dfs tier
  NL6  never in a web request: no route reads ESPN or recalculates; the loop starts in the background owner only
       (VIGIL_NO_BG and VIGIL_NBA_LIVE=off stop it); the recalculation runs in a niced child under the heavy-build
       gate and says "busy" rather than wait for it
  NL7  the card: the override buttons, the OWNER-CONFIRMED chip, the changes since the last build with a one-tap
       Rebuild, a 60-second poll that reads the watch and never builds; every server string escaped
  NL10 a recalculation the watch owes (busy, failed, or not saved) is asked again every pass until it lands
       or the games tip; the card says it is pending
  NL11 a minutes limit typed for a man goes through the recalculation (nba_dfs_proj's fork of the minutes pass) to the
       served projection: his minutes at or under it, his teammates' up, caps_applied true only for that exact limit
  NL9  an OUT is never overridden: an owner's 'starting' never lifts ESPN's OUT (any age, reads failing or
       not) or DraftKings' own; it lifts Day-To-Day and DraftKings' Q
  NL8  the owner's 2026-12-01 example (UTAH @ GS, ESPN event 401910075; trimmed box committed): Podziemski and Melton
       questionable at T-90 (SYNTHETIC reads -- ESPN keeps only the current listing), cleared at T-30: the log says
       so with the read time, the gate held both before and lets both in after, Brandon Williams ($4,100) was never
       held, Curry stays out -- and ESPN's box agrees (both started; Williams 18 minutes off the bench)

Hermetic: no network; every file goes to a temporary boardshare directory; every clock is passed in.

    python3 tests/guards_auto_nba_dfs_live.py       # exits 1 on any failed check
"""
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_FIX = os.path.join(_ROOT, "research", "data", "fixtures", "nba_dfs_live", "espn_401910075_utah_gs.json")


def _read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


def _guarded(ck, label, fn, *a):
    try:
        fn(*a)
    except Exception as e:
        import traceback
        ck("NL " + label + " (the checks raised)", False, f"{type(e).__name__}: {e} " + traceback.format_exc()[-900:])


class _Tmp(object):
    """A temporary boardshare directory for the watch's files."""

    def __enter__(self):
        import boardshare
        self.saved = boardshare._DIR
        self.dir = tempfile.mkdtemp(prefix="nbalive_guard_")
        boardshare._DIR = os.path.join(self.dir, "boards")
        return self

    def __exit__(self, *a):
        import shutil
        import boardshare
        boardshare._DIR = self.saved
        shutil.rmtree(self.dir, ignore_errors=True)


def _listing(team_rows, gid, read_ts):
    """fetch_statuses_read's shape for one game's listing: {id: record}, {gid: read}."""
    import nba_matchup as NM
    import zlib
    out = {}
    for team, name, word in team_rows:
        # ESPN's id: one man, one id, read to read
        out[900000 + zlib.crc32(name.encode()) % 90000] = {
                           "value": NM.status_of(word), "level": NM.status_level(word), "espn": word,
                           "source": "ESPN injury report (game summary)", "ts": read_ts - 600, "read_ts": read_ts,
                           "game_id": str(gid), "team": team, "name": name}
    return out, {str(gid): {"ok": True, "read_ts": read_ts, "listed": len(out)}}


# ---- NL1 / NL2: the watch -----------------------------------------------------------------------------------------
def _watch_checks(ck, L):
    t0 = 2000000000.0
    games = [{"game_id": str(i), "home": f"H{i}", "away": f"A{i}", "start_ts": t0 + 3600 * i, "date": "2033-05-18"}
             for i in range(2, 16)]
    calls, sleeps = [], []

    def read(gids):
        calls.append((now_box[0], tuple(gids)))
        return {}, {g: {"ok": True, "read_ts": now_box[0], "listed": 0} for g in gids}
    now_box = [0.0]
    log = []
    with _Tmp():
        for m in range(0, 15 * 60, 1):                 # one pass a minute for 15 hours
            now_box[0] = t0 + 60 * m
            r = L.tick(now=now_box[0], games=games, read=read, recalc=lambda d, p: None, sleep=sleeps.append)
            log.append(r)
    per_game = {}
    for ts, gids in calls:
        for g in gids:
            per_game.setdefault(g, []).append(ts)
    tip = {g["game_id"]: g["start_ts"] for g in games}
    # since 2026-12-05 every game of a night is read from 90 minutes before the NIGHT's first tip (the slate's lock;
    # section SL), each until its own tip
    opens = min(tip.values()) - L.WINDOW_S
    in_win = all(opens <= ts < tip[g] for g, tss in per_game.items() for ts in tss)
    full = all(len(per_game.get(g, [])) >= (tip[g] - opens - 180) // L.READ_EVERY_S for g in tip)
    cadence = all(b - a >= L.READ_EVERY_S for tss in per_game.values() for a, b in zip(tss, tss[1:]))
    counts = {g: len(tss) for g, tss in per_game.items()}
    bounded = all(len(r["read"]) <= L.MAX_READS_PER_TICK for r in log)
    paced = all(s == L.PACE_S for s in sleeps) and len(sleeps) == sum(max(0, len(r["read"]) - 1) for r in log)
    # a crowded pass: 14 games tipping together -> at most MAX_READS_PER_TICK read, the rest next pass
    crowd = [dict(g, start_ts=t0 + 3000) for g in games]
    got = []
    with _Tmp():
        r1 = L.tick(now=t0, games=crowd, read=lambda gids: (got.append(gids) or ({}, {gids[0]: {"ok": True, "read_ts": t0}})),
                    recalc=lambda d, p: None, sleep=lambda s: None)
        r2 = L.tick(now=t0 + 60, games=crowd, read=lambda gids: (got.append(gids) or ({}, {gids[0]: {"ok": True, "read_ts": t0 + 60}})),
                    recalc=lambda d, p: None, sleep=lambda s: None)
        # a failed read keeps the last listing and is due again after the cadence
        fails = []
        g1 = [dict(games[0], game_id="1", start_ts=t0 + 3000)]
        L.tick(now=t0 + 10, games=g1, read=lambda gids: _listing([("H1", "Some One", "Out")], "1", t0 + 10),
               recalc=lambda d, p: None, sleep=lambda s: None)
        L.tick(now=t0 + 400, games=g1, read=lambda gids: (fails.append(1) or ({}, {"1": {"ok": False}})),
               recalc=lambda d, p: None, sleep=lambda s: None)
        kept = L._load(L.LIVE_FILE)["games"]["1"]
        L.tick(now=t0 + 500, games=g1, read=lambda gids: (fails.append(2) or ({}, {"1": {"ok": False}})),
               recalc=lambda d, p: None, sleep=lambda s: None)
    ck("NL1 the watch reads a game only from 90 minutes before the night's first tip until its own tip (since "
       "2026-12-05; section SL), at most every 5 minutes, every 5 minutes over its whole window, at most 12 games a "
       "pass, 1 s apart; a failed read keeps the last listing (and its read time, which ages) and waits the cadence "
       "before the next try",
       in_win and cadence and full and len(counts) == 14 and bounded and paced
       and len(r1["read"]) == L.MAX_READS_PER_TICK and len(r2["read"]) == 14 - L.MAX_READS_PER_TICK
       and kept.get("ok") is False and len(kept.get("listed") or {}) == 1 and kept.get("read_ts") == t0 + 10
       and fails == [1], str((counts, r1["read"][:2], len(r2["read"]), fails)))
    with _Tmp():
        g = [{"game_id": "7", "home": "GS", "away": "UTAH", "start_ts": t0 + 3000, "date": "2033-05-18"}]
        L.tick(now=t0, games=g, read=lambda gids: _listing([("GS", "Brandin Podziemski", "Day-To-Day"),
                                                            ("GS", "Stephen Curry", "Out")], "7", t0),
               recalc=lambda d, p: None, sleep=lambda s: None)
        L.tick(now=t0 + 300, games=g, read=lambda gids: _listing([("GS", "Stephen Curry", "Out"),
                                                                  ("UTAH", "Josh Green", "Out")], "7", t0 + 300),
               recalc=lambda d, p: None, sleep=lambda s: None)
        ch = L._load(L.LIVE_FILE)["changes"]
    by = {c["name"]: c for c in ch}
    ck("NL2 the change log: between two reads Podziemski Day-To-Day -> not listed logs 'questionable -> active' and "
       "Josh Green not listed -> Out logs 'active -> out', each with ESPN's words and the read time; Curry, Out "
       "both times, logs nothing",
       len(ch) == 2 and by["Brandin Podziemski"]["from"] == "questionable" and by["Brandin Podziemski"]["to"] == "active"
       and by["Brandin Podziemski"]["from_word"] == "Day-To-Day" and by["Brandin Podziemski"]["ts"] == t0 + 300
       and by["Josh Green"]["to"] == "out" and "Stephen Curry" not in by, str(ch)[:400])


# ---- NL3: the recalculation through the real model ------------------------------------------------------------------
def _recalc_checks(ck, L):
    import array
    import matchups
    import nba_dfs as N
    import nba_dfs_proj as X
    import nba_matchup as NM
    import guards_auto_nba_projection as G
    import guards_auto_nba_dfs as T
    saved = (NM._PARAMS, os.environ.pop("VIGIL_PC_WORKER", None), L.N_WORLDS)
    with _Tmp():
        try:
            P = G._params()
            NM._PARAMS = P
            # the guard's count: production plays 50,000 (guard NW1); 2,000 keeps this file to seconds
            L.N_WORLDS = 2000
            now = time.time()
            state, entries = G._state(P), G._league()
            st = {1000: G._st("out", "Out", "AAA", now - 60), 1003: G._st("doubtful", "Doubtful", "AAA", now - 60)}
            games = G._games(now)
            matchups.publish("nba", G.DATE, NM.board(G.DATE, games=games, statuses=st, state=state,
                                                     with_market=False, min_minutes=18.0))
            X.precompute(G.DATE, n_worlds=300, state=state, entries=entries, now=now)
            slate = N.parse_csv(T._proj_fixture_csv(N, G))
            n_reg, grew = L.register_pool(N.slate_date(slate), slate["players"], now=now)
            t_read = now + 2000                          # game 900 (tip now + 7,200) is in its window; 901 is not

            def read(gids):
                rows = [("AAA", G._nm(1000), "Out"), ("AAA", G._nm(1002), "Out"), ("AAA", G._nm(1003), "Doubtful")]
                return _listing(rows, "900", t_read) if gids == ["900"] else ({}, {})
            gl = [dict(g, date=G.DATE) for g in games]
            res = L.tick(now=t_read, games=gl, read=read, sleep=lambda s: None,
                         recalc=lambda d, p: L.recalc(d, p, state=state, entries=entries))
            rc = L.published(G.DATE)
            # the model's OWN path for the same absence: the pool marks him out, the same seed
            pool2 = [dict(p, status="O" if p["name"] == G._nm(1002) else p.get("status"))
                     for p in L._load(L.POOLS_FILE)[G.DATE]["players"]]
            own = X.build(pool2, G.DATE, now=t_read, n_worlds=L.N_WORLDS, seed=rc["seed"], simulate=True, state=state,
                          entries=entries)
            live = L._load(L.LIVE_FILE)
            ch = live["changes"]
            N._PROJ_CACHE.clear()
            J = N.load_projections(slate)
            # a file with a player the recalculation does not cover is served the store's projection
            extra = dict(slate, players=slate["players"] + [dict(slate["players"][0], pid=len(slate["players"]),
                                                                 name="Late Addition", id="79998")])
            N._PROJ_CACHE.clear()
            Je = N.load_projections(extra)
            # ---- NL11: a minutes limit typed for a man, end to end (the same night, after NL3's recalculation) -------
            capped = next(p for p in slate["players"] if p["name"] == G._nm(1001))
            mates = [p for p in slate["players"] if p["team"] == capped["team"] and p["pid"] != capped["pid"]]
            # the watch's next read: baac is no longer listed (a team with men short of 48 minutes, so a limited
            # man's minutes have somewhere to go inside the file) -- the uncapped baseline J1
            def read_b(t):
                return lambda gids: (_listing([("AAA", G._nm(1000), "Out"), ("AAA", G._nm(1003), "Doubtful")], "900", t)
                                     if gids == ["900"] else ({}, {}))

            def tick_at(t):
                return L.tick(now=t, games=gl, read=read_b(t), sleep=lambda s: None,
                              recalc=lambda d, p: L.recalc(d, p, state=state, entries=entries))
            t1 = t_read + L.RECALC_MIN_S + 60
            res1 = tick_at(t1)
            N._PROJ_CACHE.clear()
            J1 = N.load_projections(slate)
            sig0 = L._ov_sig(L.active_overrides(t1 + 5), {"AAA", "DDD"})
            cap_p = dict(capped, start_ts=now + 7200)        # game 900 tips then (the fixture file's own date is not tonight)
            L.set_override(cap_p, "minutes", minutes=14, now=t1 + 10)
            sig1 = L._ov_sig(L.active_overrides(t1 + 15), {"AAA", "DDD"})
            j_wait = N.live_overlay(slate, J1, now=t1 + 20)
            t2 = t1 + L.RECALC_MIN_S + 60
            res2 = tick_at(t2)
            N._PROJ_CACHE.clear()
            J2 = N.load_projections(slate)
            j_on = N.live_overlay(slate, J2, now=t2 + 5)
            ch2 = [c for c in L._load(L.LIVE_FILE)["changes"] if c.get("ts") == t2 and c["kind"] == "projection"]
            # the limit changed after that recalculation: the projection served still holds the old one
            L.set_override(cap_p, "minutes", minutes=16, now=t2 + 10)
            j_changed = N.live_overlay(slate, J2, now=t2 + 20)
            # a projection that is NOT the recalculation (the store's) applied nothing, whatever the file on disk says
            j_store = L.overlay(slate, dict(J2, meta={k: v for k, v in J2["meta"].items() if k != "live_recalc_ts"}),
                                now=t2 + 5, overrides=L.active_overrides(t2 + 5))
        finally:
            NM._PARAMS = saved[0]
            L.N_WORLDS = saved[2]
            if saved[1] is not None:
                os.environ["VIGIL_PC_WORKER"] = saved[1]
            N._PROJ_CACHE.clear()
    out = rc["out"]
    a = {r["name"]: r for r in out["players"]}
    b = {r["name"]: r for r in own["players"]}
    same = all((a[k]["fp"] or {}).get("mean") == (b[k]["fp"] or {}).get("mean")
               and (a[k]["minutes"] or {}).get("mean") == (b[k]["minutes"] or {}).get("mean") for k in a)
    once = all(((a[k].get("meta") or {}).get("rung6") in ("re-derived", "board", None, "engine")) for k in a)
    moved_teams = {c["team"] for c in ch if c["kind"] == "projection"}
    ws = J.get("worlds") or {}
    ck("NL3 the recalculation is the projection model's own: a man the watch newly reads OUT (Player baac) is "
       "unprojected and his teammates' means and minutes EQUAL nba_dfs_proj.build's own answer for that absence (the "
       "pool marking him out, the same seed) -- teammates-out applied once, inside the model; the other game (BBB, "
       "CCC) is bit for bit unchanged and logs nothing; the change log names him (active -> out) and his "
       "teammates' moves; the card serves the recalculation (newer than the store, covering the file; every world "
       "it played, kept as quarter-point int16 -- the guard plays 2,000, production 50,000) and a file it does not "
       "cover gets the store's projection",
       grew and n_reg == 25 and res["recalc"] == [G.DATE] and a[G._nm(1002)]["fp"] is None and same and once
       and moved_teams <= {"AAA", "DDD"} and "AAA" in moved_teams
       and any(c["kind"] == "status" and c["name"] == G._nm(1002) and c["to"] == "out" for c in ch)
       and "recalculation" in (J["meta"].get("path") or "") and J["n_worlds"] == 2000
       and all(isinstance(w, array.array) and w.typecode in ("h", "i") for w in ws.values())
       and "recalculation" not in (Je["meta"].get("path") or "") and Je["available"],
       str((res, moved_teams, same, J["meta"].get("path"), Je["meta"].get("path")))[:600])


    r0, r1 = J1["players"][capped["pid"]], J2["players"][capped["pid"]]
    up = [(J1["players"][m["pid"]], J2["players"][m["pid"]]) for m in mates
          if J1["players"].get(m["pid"]) and J2["players"].get(m["pid"])]
    cap_on = (j_on["live"]["minutes_caps"] or [{}])[0]
    ck("NL11 a minutes limit, end to end: typing one changes the game's override signature (so a recalculation is "
       "scheduled) and reads NOT YET APPLIED on the projection made without it; the next pass recalculates through "
       "the model's fork and the SERVED projection shows him at or under the limit with fewer points and his "
       "teammates with more minutes, the change log naming the moves, caps_applied true and the card's words "
       "'your minutes limit applied; how the minutes are redistributed is not validated'; a limit changed after "
       "that reads NOT YET APPLIED again with the old one named as still held; a projection that is not that "
       "recalculation applied none",
       sig0 != sig1 and "min14" in sig1
       and j_wait["live"]["minutes_caps"][0]["applied"] is False and "NOT YET APPLIED" in j_wait["live"]["caps_note"]
       and j_wait["live"]["caps_applied"] is False
       and res1["recalc"] == [G.DATE] and res2["recalc"] == [G.DATE]
       and r0["minutes"]["mean"] > 14.5 and r1["minutes"]["mean"] <= 14.0 + 1e-9 and r1["minutes"]["p90"] <= 14.0 + 1e-9
       and r1["fp"]["mean"] < r0["fp"]["mean"]
       and up and all(b_["minutes"]["mean"] >= a_["minutes"]["mean"] - 1e-9 for a_, b_ in up)
       and sum(b_["minutes"]["mean"] - a_["minutes"]["mean"] for a_, b_ in up) > 0.5
       and any(c["name"] == capped["name"] and c["minutes_to"] <= 14.0 for c in ch2)
       and cap_on.get("applied") is True and j_on["live"]["caps_applied"] is True and not j_on["live"]["caps_stale"]
       and j_on["live"]["caps_note"] == L.CAPS_APPLIED_NOTE
       and L.CAPS_APPLIED_NOTE == "your minutes limit applied; how the minutes are redistributed is not validated"
       and j_changed["live"]["minutes_caps"][0]["applied"] is False and j_changed["live"]["caps_applied"] is False
       and [x["limit"] for x in j_changed["live"]["caps_stale"]] == [14.0]
       and "NOT YET APPLIED" in j_changed["live"]["caps_note"]
       and j_store["live"]["minutes_caps"][0]["applied"] is False,
       str((sig1, res2, r0.get("minutes"), r1.get("minutes"), r0["fp"].get("mean"), r1["fp"].get("mean"),
            [(a_["minutes"]["mean"], b_["minutes"]["mean"]) for a_, b_ in up], j_on["live"].get("caps_note"),
            j_changed["live"].get("caps_stale"), ch2[:2]))[:1400])


# ---- NL4: the stale limit near the tip ------------------------------------------------------------------------------
def _gen(tip_year=2099):
    head = "Position,Name + ID,Name,ID,Roster Position,Salary,Game Info,TeamAbbrev,AvgPointsPerGame,Status\n"
    rows = [("PG", "Alpha One", 50001, "PG/G/UTIL", 7000, "AAA"), ("SG", "Beta Two", 50002, "SG/G/UTIL", 6000, "BBB"),
            ("SF", "Gamma Three", 50003, "SF/F/UTIL", 5000, "AAA"), ("PF", "Delta Four", 50004, "PF/F/UTIL", 5000, "BBB"),
            ("C", "Eps Five", 50005, "C/UTIL", 5000, "CCC"), ("PG", "Zeta Six", 50006, "PG/G/UTIL", 5000, "DDD"),
            ("SF", "Eta Seven", 50007, "SF/F/UTIL", 5000, "CCC"), ("C", "Theta Eight", 50008, "C/UTIL", 5000, "DDD")]
    lines = [head]
    for pos, name, uid, rp, sal, team in rows:
        gi = f"BBB@AAA 05/18/{tip_year} 07:00PM ET" if team in ("AAA", "BBB") else f"DDD@CCC 05/18/{tip_year} 09:00PM ET"
        lines.append(f"{pos},{name} ({uid}),{name},{uid},{rp},{sal},{gi},{team},20.0,\n")
    return "".join(lines)


def _stale_checks(ck, L):
    import nba_availability as AV
    import nba_dfs as N
    slate = N.parse_csv(_gen())
    tip1 = slate["players"][0]["start_ts"]
    ids = [p["id"] for p in slate["players"]]

    def joined(read_ts, watched=True):
        # `watched`: the injury watch is reading these games (nba_dfs_live.watching) -- only then the 10 minutes
        return {"available": False, "players": {}, "statuses": {
            p["pid"]: dict({"value": "active", "level": "active", "source": "ESPN injury report (not listed)",
                            "read_ts": read_ts}, **({"watched": True} if watched else {})) for p in slate["players"]}}
    # 20 minutes before the 7 PM tip, a read 11 minutes old: stale for the 7 PM game, fine for the 9 PM game
    now = tip1 - 1200
    g = N.gate_pool(slate, joined(now - 660), now=now)
    early = [g[p["pid"]]["decision"] for p in slate["players"] if p["team"] in ("AAA", "BBB")]
    late = [g[p["pid"]]["decision"] for p in slate["players"] if p["team"] in ("CCC", "DDD")]
    v_bad = N.validate(slate, [ids], now=now, gate={"proj": joined(now - 660), "confirmed": ()})
    v_ok = N.validate(slate, [ids], now=now, gate={"proj": joined(now - 540), "confirmed": ()})
    g40 = N.gate_pool(slate, joined(tip1 - 2400 - 3000), now=tip1 - 2400)
    unit = (AV.stale_limit(tip1, tip1 - 1801) == 3600 and AV.stale_limit(tip1, tip1 - 1800) == 600
            and AV.stale_limit(tip1, tip1 + 60) == 600 and AV.stale_limit(None, tip1) == 3600
            and AV.STATUS_STALE_S == 3600)
    # a watch read that changed nothing refreshes the read time the gate ages
    live = {"games": {"g1": {"home": "AAA", "away": "BBB", "tip_ts": tip1, "listed": {}, "read_ts": now - 60,
                             "ok": True}}}
    j2 = L.overlay(slate, joined(now - 660, watched=False), now=now, live=live, overrides={})
    g2 = N.gate_pool(slate, j2, now=now)
    # S1 (the review of 83481c2): with the watch NOT reading a game -- switched off, or its reads refused -- nothing
    # refreshes a read every few minutes, so the game keeps the hour (and the card says so) instead of holding every
    # player for a one-by-one confirmation
    g_off = N.gate_pool(slate, joined(now - 660, watched=False), now=now)
    dead = {"games": {"g1": {"home": "AAA", "away": "BBB", "tip_ts": tip1, "listed": {}, "read_ts": now - 60,
                             "ok": False}}}
    j_dead = L.overlay(slate, joined(now - 660, watched=False), now=now, live=dead, overrides={})
    g_dead = N.gate_pool(slate, j_dead, now=now)
    g_stale_hr = N.gate_pool(slate, joined(now - 3700, watched=False), now=now)
    v_off = L.view(slate, now=now, live=dead, overrides={})
    v_on = L.view(slate, now=now, live=live, overrides={})
    # B2 (the review of 967575f): the watch read him OUT 3 minutes ago and its NEXT read failed -- the last good listing
    # still stands (blocked), whether or not the game counts as watched; and a broken overlay fails closed (S3)
    tip_n = tip1
    t_now = tip_n - 37 * 60
    board_rec = joined(t_now - 33 * 60, watched=False)
    a_pid = slate["players"][0]["pid"]
    a_name, a_team = slate["players"][0]["name"], slate["players"][0]["team"]
    out_listing = {"x": {"name": a_name, "team": a_team, "value": "out", "level": "out", "espn": "Out"}}
    res_b2 = {}
    for ok in (True, False):
        lv_ = {"games": {"g1": {"home": "AAA", "away": "BBB", "tip_ts": tip_n, "listed": out_listing,
                                "read_ts": t_now - 180, "ok": ok}}}
        jj = L.overlay(slate, board_rec, now=t_now, live=lv_, overrides={})
        res_b2[ok] = (N.gate_pool(slate, jj, now=t_now)[a_pid]["decision"], bool(jj["statuses"][a_pid].get("watched")))
    saved_ov = L.overlay
    try:
        L.overlay = lambda *a_, **k_: (_ for _ in ()).throw(RuntimeError("overlay down"))
        jb = N.live_overlay(slate, joined(now - 660, watched=False), now=now)
    finally:
        L.overlay = saved_ov
    g_broken = N.gate_pool(slate, jb, now=now)
    early_b = [g_broken[p["pid"]]["decision"] for p in slate["players"] if p["team"] in ("AAA", "BBB")]
    ck("NL4c a man the watch read OUT stays blocked when its NEXT read fails (the last good listing is laid on; `ok` "
       "decides only the 10-minute tag), and a broken overlay fails CLOSED: every record keeps the 10-minute rule, so "
       "an 11-minute-old read 20 minutes out waits for a confirmation and the card says why",
       res_b2[True] == ("blocked", True) and res_b2[False] == ("blocked", False)
       and set(early_b) == {"confirm"} and "confirmation" in (jb.get("live") or {}).get("error", ""),
       str((res_b2, early_b, jb.get("live"))))
    ck("NL4b the 10 minutes apply only to a game the injury watch is READING: unwatched (the watch off) or with its "
       "last read failed, an 11-minute-old read 20 minutes before the tip passes on the hour rule, an hour-old one is "
       "still held; the card names the rule per game ('the injury watch is not reading this game')",
       all(x["decision"] == "ok" for x in g_off.values()) and all(x["decision"] == "ok" for x in g_dead.values())
       and all(x["decision"] == "confirm" for x in g_stale_hr.values())
       and not any(L.watching(e, tip1) for e in dead["games"].values())
       and L.watching(live["games"]["g1"], tip1)
       and "not reading" in v_off["games"][0]["near_tip_rule"] and v_on["games"][0]["watching"] is True,
       str(([x["decision"] for x in g_off.values()][:3], [x["decision"] for x in g_dead.values()][:3],
            v_off["games"][0].get("near_tip_rule"))))
    ck("NL4 the stale limit near the tip (nba_availability.stale_limit): from 30 minutes before a game's tip a read "
       "older than 10 minutes is stale -- 20 minutes out, an 11-minute-old read holds the 7 PM game's players for a "
       "confirmation (the pool and validate alike) while the 9 PM game's pass; a 9-minute-old read passes; 40 minutes "
       "out a 50-minute-old read passes; a watch read that changed nothing refreshes the read time and lets them in",
       unit and set(early) == {"confirm"} and set(late) == {"ok"} and not v_bad["ok"]
       and "availability" in json.dumps(v_bad["results"]) and v_ok["ok"]
       and all(x["decision"] == "ok" for x in g40.values())
       and all(g2[p["pid"]]["decision"] == "ok" for p in slate["players"]) and j2["live"]["refreshed"] == 4,
       str((early, late, v_bad["results"][0]["errors"][:1], j2["live"]["refreshed"])))


# ---- NL5: the owner's overrides --------------------------------------------------------------------------------------
def _override_checks(ck, L):
    import nba_dfs as N
    import app as A
    text = _gen().replace("Alpha One,50001,PG/G/UTIL,7000,BBB@AAA 05/18/2099 07:00PM ET,AAA,20.0,",
                          "Alpha One,50001,PG/G/UTIL,7000,BBB@AAA 05/18/2099 07:00PM ET,AAA,20.0,Q")
    slate = N.parse_csv(text)
    P = {p["name"]: p for p in slate["players"]}
    tip = P["Alpha One"]["start_ts"]
    now = tip - 2400
    q = {"value": "questionable", "level": "questionable", "espn": "Day-To-Day", "read_ts": now - 120,
         "source": "ESPN injury report (game summary)"}

    def joined(rec):
        st = {p["pid"]: {"value": "active", "level": "active", "read_ts": now - 120, "source": "x"}
              for p in slate["players"]}
        st[P["Alpha One"]["pid"]] = rec
        return {"available": False, "players": {}, "statuses": st}
    with _Tmp():
        ov = L.set_override(P["Alpha One"], "starting", now=now)
        held = N.gate_pool(slate, joined(q), now=now)[P["Alpha One"]["pid"]]["decision"]
        j = L.overlay(slate, joined(q), now=now + 60, live={}, overrides=None)
        g_start = N.gate_pool(slate, j, now=now + 60)[P["Alpha One"]["pid"]]
        newer_out = dict(q, level="out", value="out", espn="Out", read_ts=now + 30)
        j_no = L.overlay(slate, joined(newer_out), now=now + 60, live={}, overrides=None)
        g_no = N.gate_pool(slate, j_no, now=now + 60)[P["Alpha One"]["pid"]]
        L.set_override(P["Beta Two"], "out", now=now)
        L.set_override(P["Beta Two"], "minutes", minutes=24, now=now + 1)
        j_out = L.overlay(slate, joined(q), now=now + 60, live={}, overrides=None)
        g_out = N.gate_pool(slate, j_out, now=now + 60)[P["Beta Two"]["pid"]]
        caps = j_out["live"]["minutes_caps"]
        live_ovs = L.active_overrides(now + 60)
        gone = L.active_overrides(tip + 1)
        try:
            L.set_override(P["Alpha One"], "out", now=tip + 5)
            after_tip = "accepted"
        except ValueError as e:
            after_tip = str(e)
        try:
            L.set_override(P["Alpha One"], "minutes", minutes=60, now=now)
            bad_min = "accepted"
        except ValueError:
            bad_min = "refused"
        # the routes
        c = A.app.test_client()
        tok = {"X-Sim-Token": "guard-token"}
        saved_tok = A._SIM_TOKEN
        A._SIM_TOKEN = "guard-token"
        try:
            r1 = c.post("/api/nba/dfs/override", json={"csv": text, "id": "50003", "kind": "starting"}, headers=tok)
            r2 = c.post("/api/nba/dfs/override", json={"csv": text, "id": "50003", "kind": "maybe"}, headers=tok)
            r3 = c.post("/api/nba/dfs/override", json={"csv": text, "id": "123", "kind": "out"}, headers=tok)
            r4 = c.post("/api/nba/dfs/live", json={"csv": text, "since": 0}, headers=tok)
            r5 = c.post("/api/nba/dfs/slate", json={"csv": text}, headers=tok)
        finally:
            A._SIM_TOKEN = saved_tok
        j5 = r5.get_json()
        row5 = next(p for p in j5["players"] if p["id"] == "50003")
    src = _read(_ROOT, "app.py")
    routes_locked = all('_locked("dfs")' in src[src.index(f"\ndef api_nba_dfs_{n}("):src.index("\n@app.route", src.index(
        f"\ndef api_nba_dfs_{n}("))] for n in ("override", "live"))
    ck("NL5 the owner's overrides: each is OWNER-CONFIRMED and time-stamped, expires at the tip and is refused after "
       "it; 'starting' lets a Day-To-Day man in without a confirmation and beats DraftKings' older Q -- unless ESPN "
       "lists him OUT in a read NEWER than the word; 'out' blocks a man every read calls active; a minutes limit is "
       "kept and shown NOT YET APPLIED until a recalculation applies it (NL11), 60 minutes refused; the override and live routes "
       "answer (400 for a bad kind or an id not in the file), the pool row carries the owner's chip, both routes sit "
       "behind the dfs tier",
       ov["label"] == "OWNER-CONFIRMED" and ov["status"]["ts"] == now and ov["tip_ts"] == tip
       and held == "confirm" and g_start["decision"] == "ok" and "OWNER-CONFIRMED" in g_start["source"]
       and g_no["decision"] == "blocked" and g_out["decision"] == "blocked"
       and len(caps) == 1 and caps[0]["limit"] == 24 and caps[0]["applied"] is False
       and "NOT YET APPLIED" in (j_out["live"]["caps_note"] or "")
       and len(live_ovs) == 2 and gone == {} and "tipped" in after_tip and bad_min == "refused"
       and r1.status_code == 200 and r1.get_json()["override"]["label"] == "OWNER-CONFIRMED"
       and r2.status_code == 400 and r3.status_code == 400 and r4.status_code == 200 and "games" in r4.get_json()
       and (row5["owner"] or {}).get("label") == "OWNER-CONFIRMED" and routes_locked,
       str((held, g_start.get("decision"), g_no.get("decision"), g_out.get("decision"), caps, after_tip,
            r1.status_code, r2.status_code, r3.status_code, r4.status_code, row5.get("owner")))[:600])


# ---- NL6: never in a web request ---------------------------------------------------------------------------------
def _placement_checks(ck, L):
    src = _read(_ROOT, "app.py")
    bodies = []
    for n in ("pool", "slate", "build", "validate", "lateswap", "override", "live"):
        i = src.index(f"\ndef api_nba_dfs_{n}(")
        bodies.append(src[i:src.index("\n@app.route", i)])
    i = src.index("\ndef _nba_dfs_proj(")
    bodies.append(src[i:src.index("\n@app.route", i)])
    web = "".join(bodies)
    no_fetch = not any(x in web for x in ("tick(", "recalc(", "_recalc_child", "fetch_statuses", "nba_matchup"))
    start_at = src.index("nba_dfs_live.start()")
    owner_only = "if _BG_OWNER:" in src[start_at - 80:start_at]
    saved = (L._started, os.environ.get("VIGIL_NBA_LIVE"))
    try:
        L._started = False
        L.start()                                    # VIGIL_NO_BG is set in this process
        no_bg = L._started is False
        os.environ.pop("VIGIL_NO_BG", None)
        os.environ["VIGIL_NBA_LIVE"] = "off"
        L.start()
        off = L._started is False
    finally:
        os.environ["VIGIL_NO_BG"] = "1"
        L._started = saved[0]
        if saved[1] is None:
            os.environ.pop("VIGIL_NBA_LIVE", None)
        else:
            os.environ["VIGIL_NBA_LIVE"] = saved[1]
    lsrc = _read(_ROOT, "nba_dfs_live.py")
    step = lsrc[lsrc.index("def _pc_step("):lsrc.index("\n\n\n", lsrc.index("def _pc_step("))]
    ck("NL6 never in a web request and never on the server: no NBA DFS route reads ESPN or recalculates (they read "
       "two small files and the published projection); the loop starts only in the background owner (`if "
       "_BG_OWNER:`), never under VIGIL_NO_BG or VIGIL_NBA_LIVE=off; since 2026-12-05 the server's pass only ASKS the "
       "PC (_pc_step: no build, no child, no heavy-build gate -- the old niced child is gone)",
       no_fetch and owner_only and no_bg and off and not hasattr(L, "_recalc_child") and "run_child" not in lsrc
       and "build(" not in step and "HEAVY_BUILD" not in lsrc,
       str((no_fetch, owner_only, no_bg, off, hasattr(L, "_recalc_child"))))


# ---- NL7: the card --------------------------------------------------------------------------------------------------
def _card_checks(ck, L):
    js = _read(_ROOT, "static", "nbadfs.js")
    poll = js[js.index("async function _ndPoll("):js.index("async function _ndOverride(")]
    ck("NL7 the card: per-player buttons for 'Confirmed starting', 'Confirmed out' and a minutes limit (sent to "
       "/api/nba/dfs/override), the OWNER-CONFIRMED chip and its NOT YET APPLIED minutes note; the changes since the "
       "last build with a Rebuild button only a tap starts; a 60-second poll that reads /api/nba/dfs/live and never "
       "builds; every name from the server escaped",
       'data-kind="starting"' in js and 'data-kind="out"' in js and 'data-kind="minutes"' in js
       and "/api/nba/dfs/override" in js and "OWNER-CONFIRMED" in js and "NOT YET APPLIED" in js
       and 'data-nd="rebuild"' in js and 'act === "rebuild"' in js and "_ND_POLL_MS = 60000" in js
       and "/api/nba/dfs/live" in poll and "_ndBuild" not in poll and "_ndRebuild" not in poll
       and "${_ndEsc(c.name)}" in js and "No lineup is rebuilt, entered or changed until you tap it" in js)


def _quantile_note_checks(ck, L):
    js = _read(_ROOT, "static", "nbadfs.js")
    ck("NL12 a quantile objective (median / floor / ceiling) says on the lineups card that a sum of each player's own "
       "figure is not the lineup's own, and points to each lineup's simulated line (an outside review: the ceiling sum "
       "rewards teammates' big nights that rarely coincide); mean and value carry no such note",
       'r.objective !== "mean" && r.objective !== "value"' in js and "is not the lineup's own" in js
       and "${qNote}" in js and "Simulated (" in js)


# ---- NL8: the owner's 2026-12-01 example ---------------------------------------------------------------------------
def _regression_checks(ck, L):
    import datetime
    import nba_dfs as N
    fx = json.loads(_read(_FIX))
    tip = datetime.datetime.strptime(fx["tip"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=datetime.timezone.utc).timestamp()
    box = {a["name"]: a for t in fx["box"].values() for a in t}
    # a DraftKings-shaped file of the game's men (salaries made up but Williams's, the owner's $4,100)
    head = "Position,Name + ID,Name,ID,Roster Position,Salary,Game Info,TeamAbbrev,AvgPointsPerGame,Status\n"
    names = [(a["name"], team) for team, rows in fx["box"].items() for a in rows] + [("Stephen Curry", "GS")]
    lines = [head]
    for k, (name, team) in enumerate(names):
        sal = fx["owner_example"]["williams_salary"] if name == "Brandon Williams" else 3500 + 300 * (k % 20)
        lines.append(f"PG,{name} ({60000 + k}),{name},{60000 + k},PG/G/UTIL,{sal},UTAH@GS 12/01/2026 10:00PM ET,"
                     f"{team},20.0,\n")
    for k, team in enumerate(("CCC", "DDD")):          # a classic file holds two games or more: another game
        lines.append(f"C,Other Man {k} ({69000 + k}),Other Man {k},{69000 + k},C/UTIL,4000,CCC@DDD 12/01/2026 "
                     f"07:00PM ET,{team},20.0,\n")
    slate = N.parse_csv("".join(lines))
    P = {p["name"]: p for p in slate["players"]}
    g = [{"game_id": fx["event"], "home": "GS", "away": "UTAH", "start_ts": tip, "date": "2026-12-01"}]
    reads = fx["synthetic_pregame_reads"]

    def read_at(label, ts):
        rows = [("GS", r["name"], r["status"]) for r in reads[label]["GS"]]
        return lambda gids: _listing(rows, fx["event"], ts)
    empty = {"available": False, "players": {}, "statuses": {}}
    with _Tmp():
        L.tick(now=tip - 5400, games=g, read=read_at("T-90", tip - 5400), recalc=lambda d, p: None,
               sleep=lambda s: None)
        j90 = L.overlay(slate, empty, now=tip - 5300, overrides={})
        g90 = N.gate_pool(slate, j90, now=tip - 5300)
        L.tick(now=tip - 1800, games=g, read=read_at("T-30", tip - 1800), recalc=lambda d, p: None,
               sleep=lambda s: None)
        j30 = L.overlay(slate, empty, now=tip - 1700, overrides={})
        g30 = N.gate_pool(slate, j30, now=tip - 1700)
        v = L.view(slate, now=tip - 1700, since=tip - 5400 + 1)
    d90 = {n: g90[P[n]["pid"]]["decision"] for n in ("Brandin Podziemski", "De'Anthony Melton", "Brandon Williams",
                                                       "Stephen Curry")}
    d30 = {n: g30[P[n]["pid"]]["decision"] for n in d90}
    ch = {c["name"]: c for c in v["changes"]}
    ok_box = (box["Brandin Podziemski"]["starter"] and box["De'Anthony Melton"]["starter"]
              and not box["Brandon Williams"]["starter"] and box["Brandon Williams"]["minutes"] == 18
              and "Stephen Curry" not in box and P["Brandon Williams"]["salary"] == 4100)
    ck("NL8 the owner's 2026-12-01 example (UTAH @ GS, ESPN event 401910075; the T-90 and T-30 listings SYNTHETIC, "
       "ESPN keeps only the current one): at T-90 Podziemski and Melton are Day-To-Day and the gate holds both for "
       "a confirmation, Curry is out, Williams ($4,100) is in; at T-30 both are cleared -- the log says "
       "'questionable -> active' for each with the read time and the gate lets both in unconfirmed; Curry stays "
       "out; ESPN's box agrees (both started, Williams 18 minutes off the bench, Curry did not appear)",
       d90 == {"Brandin Podziemski": "confirm", "De'Anthony Melton": "confirm", "Brandon Williams": "ok",
               "Stephen Curry": "blocked"}
       and d30 == {"Brandin Podziemski": "ok", "De'Anthony Melton": "ok", "Brandon Williams": "ok",
                   "Stephen Curry": "blocked"}
       and ch.get("Brandin Podziemski", {}).get("to") == "active" and ch["Brandin Podziemski"]["from"] == "questionable"
       and ch.get("De'Anthony Melton", {}).get("ts") == tip - 1800 and "SYNTHETIC" in reads["note"] and ok_box,
       str((d90, d30, sorted(ch)))[:500])


# ---- NL9: an OUT is never overridden (the review of 83481c2, B1) -----------------------------------------------------
def _out_never_checks(ck, L):
    import nba_dfs as N
    base = _gen()

    def slate_with(dk_word):
        return N.parse_csv(base.replace("Alpha One,50001,PG/G/UTIL,7000,BBB@AAA 05/18/2099 07:00PM ET,AAA,20.0,",
                                        f"Alpha One,50001,PG/G/UTIL,7000,BBB@AAA 05/18/2099 07:00PM ET,AAA,20.0,{dk_word}"))
    results = {}
    with _Tmp():
        for dk_word in ("", "Q", "O"):
            slate = slate_with(dk_word)
            P = {p["name"]: p for p in slate["players"]}
            a1 = P["Alpha One"]
            tip = a1["start_ts"]
            now = tip - 2400
            L.set_override(a1, "starting", now=now)          # typed 40 minutes before the tip

            def joined(rec):
                st = {p["pid"]: {"value": "active", "level": "active", "read_ts": now + 50, "source": "x"}
                      for p in slate["players"]}
                st[a1["pid"]] = rec
                return {"available": False, "players": {}, "statuses": st}
            out_old = {"value": "out", "level": "out", "espn": "Out", "read_ts": now - 600, "source": "ESPN"}
            out_new = dict(out_old, read_ts=now + 30)
            active = {"value": "active", "level": "active", "espn": None, "read_ts": now + 30, "source": "ESPN"}
            dtd = {"value": "questionable", "level": "questionable", "espn": "Day-To-Day", "read_ts": now + 30,
                   "source": "ESPN"}
            # a watch whose last read FAILED keeps the last good listing (OUT) and never lifts it
            failing = {"games": {"g1": {"home": "AAA", "away": "BBB", "tip_ts": tip, "read_ts": now - 600,
                                        "ok": False, "listed": {"x": {"name": "Alpha One", "team": "AAA",
                                                                       "value": "out", "level": "out"}}}}}
            for label, rec, live in (("espn out older", out_old, {}), ("espn out newer", out_new, {}),
                                     ("espn out, watch failing", out_old, failing),
                                     ("espn active", active, {}), ("espn day-to-day", dtd, {})):
                j = L.overlay(slate, joined(rec), now=now + 60, live=live, overrides=None)
                g = N.gate_pool(slate, j, now=now + 60)[a1["pid"]]
                built = N.build(slate, j, {"n": 3}, now=now + 60)
                in_lu = any(a1["id"] in N.lineup_ids(lu) for lu in built.get("lineups") or [])
                results[(dk_word or "-", label)] = (g["decision"], in_lu, bool(N.status_record(a1, j).get("owner_conflict")))
    outs = {k: v for k, v in results.items() if k[0] == "O" or k[1].startswith("espn out")}
    lifts = {k: v for k, v in results.items() if k not in outs}
    ck("NL9 an OUT is never overridden: with the owner's OWNER-CONFIRMED 'starting' typed, ESPN's OUT -- read before "
       "the word or after it, or kept while the watch's reads fail -- and DraftKings' own file 'O' each keep him "
       "BLOCKED and out of every built lineup, the record saying the word waits (owner_conflict); the word still lets "
       "in a man ESPN calls active or Day-To-Day and DraftKings' Q",
       len(results) == 15 and all(v[0] == "blocked" and not v[1] and v[2] for v in outs.values())
       and all(v[0] == "ok" for v in lifts.values()) and len(outs) == 11 and len(lifts) == 4,
       str(results))


# ---- NL10: a recalculation the watch owes is asked again (an outside review of 698dd0a, reproduced) -----------------
def _pending_checks(ck, L):
    import nba_dfs_proj as X
    import nba_projection as NP
    t0 = 2000000000.0
    date = L.board_date(t0 + 3000)          # the owner's Mountain-time night, as the card looks it up
    g = [{"game_id": "7", "home": "GS", "away": "UTAH", "start_ts": t0 + 3000, "date": date}]
    pool = [{"id": str(80000 + k), "name": n, "team": "GS", "salary": 5000, "start_ts": t0 + 3000,
             "positions": ["PG"]} for k, n in enumerate(("Some One", "Mate Two", "Mate Three"))]
    def read_at(word):
        return lambda ts: (lambda gids: _listing([("GS", "Some One", word)], "7", ts))
    ok_res = {"players": {"some one|GS": [None, 0.0, "out"]}, "changes": [], "status_read_ts": t0, "ts": None,
              "source": "stub"}

    def run(responses, steps):
        """Astra's sequence: the night's first recalculation LANDS (Day-To-Day), then the listing turns OUT and every
        later read carries the same OUT. `steps` [(time, word)]; recalc answers from `responses` in order."""
        calls = []

        def rc(d, payload):
            calls.append(payload["now"])
            r = responses[len(calls) - 1] if len(calls) <= len(responses) else responses[-1]
            return dict(r, ts=payload["now"]) if isinstance(r, dict) and r.get("players") is not None else r
        with _Tmp():
            L.register_pool(date, pool, now=t0)
            states, v = [], None
            for ts, word in steps:
                L.tick(now=ts, games=g, read=read_at(word)(ts), recalc=rc, sleep=lambda s: None)
                states.append(dict((L._load(L.LIVE_FILE).get("recalc") or {}).get(date) or {}))
            v = L.view({"players": [dict(p, pid=i) for i, p in enumerate(pool)], "games": {},
                        "first_start_ts": t0 + 3000}, now=steps[-1][0])
        return calls, states, v

    seq = [(t0 - 1200, "Day-To-Day"), (t0, "Out"), (t0 + 300, "Out"), (t0 + 600, "Out"), (t0 + 900, "Out")]
    # A: after a landed recalculation the OUT arrives while the gate is held ("busy"); the next reads carry the
    # same OUT: asked again each pass until it lands
    calls_a, st_a, v_a = run([ok_res, "busy", "busy", ok_res], seq)
    # B: a child that RAN and failed: pending, not asked again within RECALC_MIN_S, asked after it
    calls_b, st_b, _vb = run([ok_res, {"players": None, "why": "child timed out"}, ok_res],
                             [(t0 - 1200, "Day-To-Day"), (t0, "Out"), (t0 + 60, "Out"), (t0 + 120, "Out"),
                              (t0 + 360, "Out")])
    # C: pending at the tip: not asked after it
    calls_c, st_c, _vc = run([ok_res, "busy"], [(t0 - 1200, "Day-To-Day"), (t0, "Out"), (t0 + 2999, "Out"),
                                               (t0 + 3001, "Out"), (t0 + 3100, "Out")])
    # E: two games' changes a pass apart: the second, inside RECALC_MIN_S of the first's recalculation, is owed and
    # lands after the floor (it was skipped and never asked again)
    g2 = g + [{"game_id": "8", "home": "LAL", "away": "BOS", "start_ts": t0 + 60 + L.WINDOW_S, "date": date}]
    pool2 = pool + [{"id": "80009", "name": "Other Man", "team": "LAL", "salary": 5000, "start_ts": t0 + 60 + L.WINDOW_S,
                     "positions": ["C"]}]
    calls_e, st_e = [], []

    def rc_e(d, payload):
        calls_e.append(payload["now"])
        return dict(ok_res, ts=payload["now"])

    def read_e(ts):
        def rd(gids):
            if gids == ["8"]:
                # since 2026-12-05 both games of the night are read from its first tip's T-90 (section SL), so the
                # second game's change is made to land one pass after the first's recalculation: not listed at t0,
                # OUT from t0 + 60, read every pass (READ_EVERY_S 60 for this sequence)
                return _listing([("LAL", "Other Man", "Out")] if ts >= t0 + 60 else [], "8", ts)
            return _listing([("GS", "Some One", "Out")], "7", ts)
        return rd
    saved_every = L.READ_EVERY_S
    with _Tmp():
        try:
            L.READ_EVERY_S = 60
            L.register_pool(date, pool2, now=t0)
            for ts in (t0, t0 + 60, t0 + 120, t0 + 300, t0 + 360):
                L.tick(now=ts, games=g2, read=read_e(ts), recalc=rc_e, sleep=lambda s: None)
                st_e.append(dict((L._load(L.LIVE_FILE).get("recalc") or {}).get(date) or {}))
        finally:
            L.READ_EVERY_S = saved_every
    # D: the real recalc with its write failing reports a FAILURE (no new signatures), and the tick keeps it pending
    saved = (L._save_pickle, X.build, NP.for_pool)
    try:
        L._save_pickle = lambda name, obj: False
        NP.for_pool = lambda date_, players, **k: [{"status": None} for _ in players]
        X.build = lambda players, date_, **k: {"players": [{"name": p["name"], "team": p["team"], "fp": {"mean": 10.0},
                                                            "minutes": {"mean": 30.0}, "status": None}
                                                           for p in players], "meta": {}}
        res_d = L.recalc(date, {"now": t0, "pool": [dict(p, dk_id=p["id"]) for p in pool], "games": g, "reads": {},
                                "overrides": {}, "prev": {}}, state={})
        calls_d, st_d, v_d = run([ok_res, res_d, ok_res], [(t0 - 1200, "Day-To-Day"), (t0, "Out"), (t0 + 400, "Out")])
    finally:
        L._save_pickle, X.build, NP.for_pool = saved
    ck("NL10 a recalculation the watch owes is asked again until it lands (Astra's sequence: one recalculation landed, "
       "then a man read OUT while the heavy-build gate was held, and every later read the same OUT): refused 'busy' it "
       "is retried on each following pass (it was never retried) and the card says it is pending; a child that ran and "
       "failed waits RECALC_MIN_S and is retried; nothing is asked after the tip; a recalculation whose projections "
       "could not be SAVED reports a failure (it reported success, recorded the new signatures and was never retried) "
       "and stays pending; a second game's change inside RECALC_MIN_S of the first's is owed and lands after the floor",
       calls_a == [t0 - 1200, t0, t0 + 300, t0 + 600] and st_a[1].get("pending_why") == "busy"
       and st_a[2].get("pending") and not st_a[3].get("pending") and st_a[3].get("ts") == t0 + 600
       and v_a.get("recalc_pending") is None
       and calls_b == [t0 - 1200, t0, t0 + 360] and st_b[2].get("pending_why") == "child timed out"
       and not st_b[4].get("pending")
       and calls_c == [t0 - 1200, t0, t0 + 2999] and st_c[4].get("pending")
       and (_vc.get("recalc_pending") or {}).get("why") == "busy"
       and res_d.get("players") is None and "could not be saved" in (res_d.get("why") or "")
       and calls_d == [t0 - 1200, t0, t0 + 400] and st_d[1].get("pending") and not st_d[2].get("pending")
       and calls_e == [t0, t0 + 300] and st_e[1].get("pending") and "5 minutes" in st_e[1].get("pending_why", "")
       and not st_e[3].get("pending"),
       str((calls_a, [x.get("pending_why") for x in st_a], calls_b, calls_c, res_d.get("why"), calls_d,
            calls_e))[:700])
    # the card names a pending recalculation
    with _Tmp():
        L.register_pool(date, pool, now=t0)
        L.tick(now=t0, games=g, read=read_at("Out")(t0), recalc=lambda d, p: "busy", sleep=lambda s: None)
        v_p = L.view({"players": [dict(p, pid=i) for i, p in enumerate(pool)], "games": {}, "first_start_ts": t0 + 3000},
                     now=t0 + 10)
    js = _read(_ROOT, "static", "nbadfs.js")
    ck("NL10b the card says a recalculation is pending (since when, and why) while one is owed",
       (v_p.get("recalc_pending") or {}).get("why") == "busy" and v_p["recalc_pending"].get("since") == t0
       and "v.recalc_pending" in js and "Recalculation pending since" in js, str(v_p.get("recalc_pending")))


def run(ck):
    import nba_dfs_live as L
    _guarded(ck, "the watch", _watch_checks, ck, L)
    _guarded(ck, "the recalculation", _recalc_checks, ck, L)
    _guarded(ck, "the stale limit", _stale_checks, ck, L)
    _guarded(ck, "overrides", _override_checks, ck, L)
    _guarded(ck, "placement", _placement_checks, ck, L)
    _guarded(ck, "the card", _card_checks, ck, L)
    _guarded(ck, "the 2026-12-01 example", _regression_checks, ck, L)
    _guarded(ck, "an OUT is never overridden", _out_never_checks, ck, L)
    _guarded(ck, "a recalculation owed is asked again", _pending_checks, ck, L)
    _guarded(ck, "the quantile objectives' note", _quantile_note_checks, ck, L)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    t0 = time.time()
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed ({time.time() - t0:.0f} s)")
    sys.exit(1 if FAIL else 0)
