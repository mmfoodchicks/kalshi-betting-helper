"""Guards for tonight's starting five in the NBA DFS projection (2026-12-24; section FV; the owner: "Build starter fix").

The rule was registered and read once on 2023-24 (research/reports/nba_starters.md, guards SR1-SR2). These hold the
BUILD: where the five come from, that only the owner's newer-minutes simulation reads them, and that it reads them to
the letter of the registered rule.

  FV1  DraftKings' "In Starting Lineup" mark becomes the table's Starting column: Y for a marked man, N for his
       teammates only when exactly five of the club are marked, found by DraftKings' own name for the attribute
  FV2  production's move is the registered one (every value on a grid, the constants the read's), copied, not imported
  FV3  off (the default, and everything standard): marks in the file move no figure and no world on either minutes
       fill, nor in the injury watch's own recalculation (run here on a marked pool); the standard paths never ask
  FV4  on: a club with exactly five marked is moved man by man by the rule, its starters sure to play, the other game
       untouched world for world; four, six, or a marked man who is ruled out move nothing and say why; several
       processes give the one-process answer
  FV5  the remembered file keeps the marks (a newer file WITH the column replaces them; an older one, or one with no
       such column, never), they are not in the standard request's signature, and they are in the newer-minutes
       request's only once a club has five
  FV6  a look at a saved lineup remembers the file it read and is always MADE: an Out is told at once; only a classic
       look with nothing urgent, from a PC that says it understands, is put off (bounded) while the PC plays a five of
       that slate that has just arrived -- and a wait is never one of the PC's three tries
  FV7  through the routes: the newer-minutes page shows whose five the simulation SERVED knew and each moved man's note
  FV8  the card: the starter column, the two flags' explanations and the line on whose five was used

    python3 tests/guards_auto_nba_five.py      # exits 1 on any failed check
"""
import contextlib
import inspect
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

N_CHECKS = 9


def _mark(text, ys, ns=()):
    """The fixture file with a Starting column: Y for `ys`, N for `ns`, blank for the rest."""
    out = []
    for ln in text.splitlines():
        c = ln.split(",")
        if c[0] == "Position":
            ln += ",Starting"
        elif len(c) > 3:
            ln += "," + ("Y" if c[2] in ys else "N" if c[2] in ns else "")
        out.append(ln)
    return "\n".join(out) + "\n"


def _draftables(marked, n_def="In Starting Lineup", showdown=False, defs=True):
    """A DraftKings draftables answer: two clubs of seven, `marked` {club: how many of its men carry attribute 100}."""
    rows, k = [], 0
    for team, opp in (("AAA", "BBB"), ("BBB", "AAA")):
        for j in range(7):
            k += 1
            on = j < marked.get(team, 0)
            for slot in ((476, 475) if showdown else (458, 464, 465)):
                rows.append({"displayName": f"{team} Man {j}", "draftableId": 1000 * k + slot, "playerId": k,
                             "rosterSlotId": slot, "salary": 5000 + 100 * j, "teamAbbreviation": team, "position": "PG",
                             "status": "None", "competition": {"name": "BBB @ AAA", "startTime": "2026-12-25T19:00:00.0000000Z"},
                             "playerGameAttributes": [{"id": 100, "value": "true"}] if on else [],
                             "draftStatAttributes": []})
    d = {"draftables": rows, "draftStats": []}
    if defs:
        d["playerGameAttributes"] = [{"id": 100, "name": n_def, "type": "boolean"}, {"id": 99, "name": "Starting Lineup Order"}]
    return d


def _marks_checks(ck):
    import collections
    import csv
    import io
    import nba_dfs as N

    def read(d, parse=False):
        text = N.csv_from_draftables(d)
        if parse:                                    # a showdown is one game: the page's own reader takes it whole
            return dict(collections.Counter((p["team"], p["starting"]) for p in N.parse_csv(text)["players"]))
        men = {(r[2], r[7], N._starting(r[10])) for r in list(csv.reader(io.StringIO(text)))[1:]}     # a man once
        return dict(collections.Counter((t, st) for _n, t, st in men))
    five = read(_draftables({"AAA": 5, "BBB": 5}))
    four = read(_draftables({"AAA": 4, "BBB": 5}))
    six = read(_draftables({"AAA": 6}))
    none = read(_draftables({}))
    other = read(_draftables({"AAA": 5, "BBB": 5}, n_def="Probable Pitcher"))
    bare = read(_draftables({"AAA": 5}, defs=False))
    sd = read(_draftables({"AAA": 5, "BBB": 5}, showdown=True), parse=True)
    text = N.csv_from_draftables(_draftables({"AAA": 5}))
    # an attribute list of a shape never seen: the salaries and statuses still read, nobody is marked, and it is said
    import errlog
    said, keep = [], errlog.note
    errlog.note = lambda code, *a, **k: said.append(code)
    try:
        odd = read(dict(_draftables({"AAA": 5, "BBB": 5}), playerGameAttributes={"id": 100, "name": "In Starting Lineup"}))
    except Exception as e:                           # the file did not read at all
        odd = f"raised {type(e).__name__}"
    finally:
        errlog.note = keep
    cols = (N.parse_csv(N.csv_from_draftables(_draftables({"AAA": 5}, showdown=True)))["starting_col"],
            N.parse_csv("\n".join(ln.rsplit(",", 1)[0] for ln in N.csv_from_draftables(
                _draftables({"AAA": 5}, showdown=True)).splitlines()) + "\n")["starting_col"])
    ck("FV1 DraftKings' starting mark fills the Starting column: Y for a marked man, N for his teammates only once "
       "exactly five of the club are marked (four or six say nothing of the rest), nothing while none is marked; the "
       "attribute is found by DraftKings' name for it (a list that does not name it marks nobody; only a file with no "
       "list uses the id), a showdown's two rows are one man, and the column is the header's last; a list of a shape "
       "never seen marks nobody, is ledgered, and the file still reads; the reader says whether a file HAS the column",
       five == {("AAA", True): 5, ("AAA", False): 2, ("BBB", True): 5, ("BBB", False): 2}
       and four == {("AAA", True): 4, ("AAA", None): 3, ("BBB", True): 5, ("BBB", False): 2}
       and six == {("AAA", True): 6, ("AAA", None): 1, ("BBB", None): 7}
       and none == {("AAA", None): 7, ("BBB", None): 7} == other
       and bare == {("AAA", True): 5, ("AAA", False): 2, ("BBB", None): 7}
       and sd == five and N.HEADER[-1] == "Starting" and sum(ln.endswith(",Y") for ln in text.splitlines()) == 5
       and sum(ln.endswith(",N") for ln in text.splitlines()) == 2
       and N.STARTING_ATTR == "in starting lineup" and N.FIVE == 5
       and odd == none and said == ["NBADFS-marks"] and cols == (True, False),
       str((five, four, six, none, other, bare, sd, odd, said, cols))[:500])


def _rule_checks(ck):
    import nba_dfs_proj as X
    from research import nba_starter_read as R
    with open(R.OUT, encoding="utf-8") as fh:
        d = json.load(fh)
    grid = [(m / 2.0, s / 10.0, on) for m in range(0, 97) for s in range(0, 11) for on in (True, False)]
    same = all(X.five_minutes(*g) == R.moved(*g) for g in grid)
    src = open(os.path.join(_ROOT, "nba_dfs_proj.py"), encoding="utf-8").read()
    live = open(os.path.join(_ROOT, "nba_dfs_live.py"), encoding="utf-8").read()
    imports = re.findall(r"^\s*(?:from|import)\s[^#\n]*(?:research|nba_starter)[^\n]*", src + "\n" + live, re.M)
    ck("FV2 production's starting-five move is the registered one -- equal on every half minute and tenth of a starter "
       "rate, both ways -- with the read's own four numbers, five men to a lineup, and the research script never "
       "imported",
       same and (X.FIVE_TARGET, X.FIVE_UP, X.FIVE_UP_ST, X.FIVE_DOWN) == (d["TARGET"], d["UP"], d["UP_ST"], d["DOWN"])
       == (R.TARGET, R.UP, R.UP_ST, R.DOWN) and X.FIVE_N == 5 and not imports
       and d["rule"]["verdict"] == "PASS" and d["rule_sha256"] == R.PREREG_SHA256,
       f"{same} {imports}")


def _players(N, text):
    sl = N.parse_csv(text)
    return [{"dk_id": p["id"], "name": p["name"], "team": p["team"], "opp": p["opp"], "positions": p["positions"],
             "salary": p["salary"], "status": p["status"], "start_ts": p["start_ts"], "starter": p["starting"]}
            for p in sl["players"]]


def _engine_checks(ck):
    import app as A
    import guards_auto_nba_held as H
    import nba_dfs as N
    import nba_dfs_live as L
    import nba_dfs_proj as X
    import nba_projection as NP
    with H._Night(worlds=300) as E:
        G, nm, now = E.G, E.nm, time.time()
        text = E.csv()

        def night(t, five, fill="headroom", **kw):
            pl = _players(N, t)
            recs = NP.for_pool(G.DATE, pl, now=now, engine_fill=True, state=E.state)
            return X.build(pl, G.DATE, records=recs, now=now, n_worlds=300, seed=11, simulate=True, state=E.state,
                           entries=E.entries, fill=fill, starting_five=five, **kw)

        def figs(o):
            return [(r.get("fp"), r.get("minutes")) for r in o["players"]]
        bbb = [nm(1010 + j) for j in range(6)]
        aaa = [nm(1000 + j) for j in range(6)]
        base = night(text, False)
        b0 = {r["name"]: r for r in base["players"]}
        # the regular with the most minutes left out of BBB's five, the other five in it
        out_man = max(bbb, key=lambda n: b0[n]["meta"]["minutes_projected"] * (b0[n]["starter_prob"] >= 0.5))
        five = [n for n in bbb if n != out_man]
        t5 = _mark(text, set(five), {out_man})
        off = night(t5, False)
        on = night(t5, True)
        o1, o2 = {r["name"]: r for r in off["players"]}, {r["name"]: r for r in on["players"]}
        std_src = inspect.getsource(L.recalc) + inspect.getsource(X.precompute) + inspect.getsource(X._web_build)
        flags_off = sorted({f for r in off["players"] for f in r["flags"]} - {f for r in base["players"] for f in r["flags"]})
        # the standard fill, and the injury watch's own recalculation (L.recalc) on a pool that carries the marks
        p_base, p_off = night(text, False, fill="proportional"), night(t5, False, fill="proportional")
        c = A.app.test_client()
        H._post(c, "slate", csv=text, csv_ts=now - 600)
        E.tick()
        r0 = L._load(L.REQ_FILE)[G.DATE]
        marked_pool = [dict(q, starter=(q["name"] in five) if q["name"] in bbb else None) for q in r0["payload"]["pool"]]

        def recalced(pool):
            L.recalc(G.DATE, dict(r0["payload"], pool=pool), state=E.state, entries=E.entries)
            o = L.published(G.DATE)["out"]
            return ([(q.get("fp"), q.get("minutes")) for q in o["players"]], [bytes(w) if w is not None else None for w in o["worlds"]],
                    sorted({f for q in o["players"] for f in q.get("flags") or []}))
        w0, w1 = recalced(r0["payload"]["pool"]), recalced(marked_pool)
        ck("FV3 off, the default: a file with a club's five marked gives the figures and the worlds of a file with none, "
           "man for man, on BOTH minutes fills, and so does the injury watch's own recalculation run on a marked pool "
           "(the marked men only say the simulation did not use it); the standard paths -- the night's store, the "
           "injury recalculation, the server's read -- never ask for it",
           figs(off) == figs(base) and off["worlds"] == base["worlds"] and flags_off == ["confirmed_starter_not_modelled"]
           and figs(p_off) == figs(p_base) and p_off["worlds"] == p_base["worlds"] and figs(p_base) != figs(base)
           and w1[0] == w0[0] and w1[1] == w0[1] and len(w0[0]) > 10
           and sorted(set(w1[2]) - set(w0[2])) == ["confirmed_starter_not_modelled"]
           and "starting_five" not in off["meta"] and all(r.get("starting_five") is None for r in off["players"])
           and "starting_five" not in std_src
           and inspect.signature(X.build).parameters["starting_five"].default is False,
           f"{figs(off) == figs(base)} {flags_off}")
        moved_ok, why = True, []
        for n in bbb:
            a, b = o1[n], o2[n]
            want = X.five_minutes(a["meta"]["minutes_projected"], a["starter_prob"], n in five)
            f = b["starting_five"] or {}
            # the row's starter rate is rounded to three places: the rule's own figure sits within its last digit
            if abs(b["meta"]["minutes_projected"] - want) > 0.004 or f.get("starting") != (n in five) \
                    or (n in five and b["minutes"]["p_play"] != 1.0) or b["starter"] != ("confirmed" if n in five else "bench"):
                moved_ok = False
                why.append((n, a["meta"]["minutes_projected"], b["meta"]["minutes_projected"], want, b["minutes"]["p_play"]))
        left = o2[out_man]
        other_game = [i for i, r in enumerate(on["players"]) if r["team"] in ("AAA", "DDD")]
        t4 = _mark(text, set(five[:4]))
        t6 = _mark(text, set(bbb))
        four, six = night(t4, True), night(t6, True)
        # BBB's five marked, one of them listed OUT in DraftKings' own file: the two reads disagree
        gone = "\n".join((ln.rsplit(",", 2)[0] + ",O," + ln.rsplit(",", 1)[1]) if ln.split(",")[2:3] == [five[0]] else ln
                         for ln in t5.splitlines()) + "\n"
        ruled = night(gone, True)
        base_gone = night(gone, False)
        # the several-process path, its two shares played here one after the other (`runner`): inside the suite a
        # spawned process re-imports the whole suite and the pool falls back to one process, which is the serial
        # answer and would prove nothing (the first version passed alone and failed in CI for exactly that). Real
        # spawned processes are NW4's, from a clean child.
        pl5 = _players(N, t5)
        par = X._build_parallel(pl5, G.DATE, now, 300, 11, E.state, "play", True, E.entries, None,
                                NP.for_pool(G.DATE, pl5, now=now, engine_fill=True, state=E.state), time.time(),
                                "headroom", None, 2, runner=lambda fn, tasks, w: [fn(t) for t in tasks],
                                starting_five=True)
        # AAA: one man out, one questionable and in the five -- his "if he sits" scenario starts every teammate from
        # the minutes the five gave him (the men under the board's floor too, whose minutes are the engine's own)
        seen, real = [], X.simulate

        def spy(game, *a, **k):
            seen.append([[(q.key, q.m_hat) for q in side] for side in game["parts"]])
            return real(game, *a, **k)
        ta = _mark(text, {nm(1000 + j) for j in range(1, 6)}, {nm(1000)})
        X.simulate = spy
        try:
            scen = night(ta, True)
        finally:
            X.simulate = real
        main = {k: m for call in seen if call[1] for side in call for k, m in side}
        scen_parts = [(k, m) for call in seen if not call[1] for k, m in call[0] if k[0] == "p"]
        scen_ok = (scen["meta"]["starting_five"]["teams"]["AAA"]["applied"] and len(scen_parts) >= 3
                   and all(m == main[k] for k, m in scen_parts)
                   and any(r.get("scenarios") for r in scen["players"] if r["team"] == "AAA"))
        teams = on["meta"]["starting_five"]["teams"]

        def why_of(o):
            return str(o["meta"]["starting_five"]["teams"]["BBB"]["why"])
        spot = [r["name"] for r in on["players"] if "spot_start" in r["flags"]]
        bench_starter = [n for n in five if o1[n]["starter_prob"] < 0.5]
        ck("FV4 on: a club with exactly five marked is played with them known -- every projected man's minutes moved by "
           "the rule, the five sure to play, a regular left out flagged and lower, a bench man who starts flagged -- "
           "and the other game is the same world for world; four or six marked, or a marked man who is ruled out, "
           "move nothing and say why; the several-process path's two shares give the one-process answer; a questionable man's \"if he sits\" "
           "scenario starts his teammates from the same moved minutes",
           moved_ok and teams["BBB"]["applied"] and teams["BBB"]["marked"] == 5 and not teams["AAA"]["applied"]
           and "no starting five" in teams["AAA"]["why"]
           and "left_out_of_five" in left["flags"] and left["starter_prob"] >= 0.5
           and left["meta"]["minutes_projected"] < o1[out_man]["meta"]["minutes_projected"]
           and sorted(spot) == sorted(bench_starter)
           and all(on["worlds"][i] == off["worlds"][i] for i in other_game)
           and figs(four) == figs(base) and "4 men are marked starting, not five" in why_of(four)
           and figs(six) == figs(base) and "6 men are marked starting, not five" in why_of(six)
           and figs(ruled) == figs(base_gone) and "ruled out" in why_of(ruled) and five[0] in why_of(ruled)
           and not ruled["meta"]["starting_five"]["teams"]["BBB"]["applied"]
           and (par["meta"].get("parallel") or {}).get("processes") == 2 and figs(par) == figs(on)
           and par["worlds"] == on["worlds"] and par["meta"]["starting_five"]["teams"] == dict(sorted(teams.items()))
           and [r["flags"] for r in par["players"]] == [r["flags"] for r in on["players"]]
           and figs(on) != figs(off) and aaa and scen_ok,
           f"{moved_ok} {why[:2]} {teams.get('BBB')} left={left['flags']} spot={spot}/{bench_starter} "
           f"par={(par['meta'].get('parallel') or {}).get('processes')} scen={scen_ok} {scen_parts[:3]}")


def _watch_checks(ck):
    import app as A
    import guards_auto_nba_held as H
    import nba_dfs as N
    import nba_dfs_live as L
    import swap_watch
    with H._Night(worlds=200) as E:
        G, nm = E.G, E.nm
        c = A.app.test_client()
        text = E.csv()
        bbb = [nm(1010 + j) for j in range(6)]
        t5, t4 = _mark(text, set(bbb[:5]), {bbb[5]}), _mark(text, set(bbb[:4]))
        t5b, blank = _mark(text, set(bbb[1:]), {bbb[0]}), _mark(text, set())
        t0 = time.time() - 600

        def pool():
            return L._load(L.POOLS_FILE)[G.DATE]

        def marks():
            return sorted(p["name"] for p in pool()["players"] if p.get("starter") is True)

        def alt_sig():
            return L._load(L.ALT_REQ)[G.DATE]["sig"]
        H._post(c, "slate", csv=text, csv_ts=t0, minutes_model=L.ALT)
        sig0, five0 = pool()["sig"], pool().get("five")
        E.tick()
        std0, alt0 = L._load(L.REQ_FILE)[G.DATE]["sig"], alt_sig()
        H._post(c, "slate", csv=t4, csv_ts=t0 + 60, minutes_model=L.ALT)
        E.tick()
        alt4, m4 = alt_sig(), marks()
        H._post(c, "slate", csv=t5, csv_ts=t0 + 120, minutes_model=L.ALT)
        E.tick()
        sig5, alt5, m5, std5 = pool()["sig"], alt_sig(), marks(), L._load(L.REQ_FILE)[G.DATE]["sig"]
        ts5 = pool().get("five_ts")
        H._post(c, "slate", csv=blank, csv_ts=t0 + 30, minutes_model=L.ALT)         # an OLDER file with the column, blank
        older = marks()
        H._post(c, "slate", csv=t5b, csv_ts=t0 + 180, minutes_model=L.ALT)          # the five changed
        E.tick()
        alt5b, m5b = alt_sig(), marks()
        payload = L._load(L.ALT_REQ)[G.DATE]["payload"]
        sent = sorted(p["name"] for p in payload["pool"] if p.get("starter") is True)
        # a NEWER file with no Starting column at all (DraftKings' own export): it says nothing about starters
        H._post(c, "slate", csv=text, csv_ts=t0 + 240, minutes_model=L.ALT)
        E.tick()
        nocol, alt_nocol = marks(), alt_sig()
        # a NEWER file WITH the column and nobody marked: DraftKings took the marks back
        H._post(c, "slate", csv=blank, csv_ts=t0 + 300, minutes_model=L.ALT)
        E.tick()
        gone, alt_gone = marks(), alt_sig()
        ck("FV5 the remembered file keeps DraftKings' marks -- a newer file with the column replaces them (a blank one "
           "takes them back), an older one never does, and one with no such column says nothing -- outside the pool's "
           "signature: the standard recalculation's request is the same with and without them, and the newer-minutes "
           "request changes only when a club has five (four marked is the old signature), again when the five change, "
           "and carries the marked men to the PC",
           five0 in (None, "") and m4 == sorted(bbb[:4]) and alt4 == alt0 and "+" not in alt0
           and m5 == sorted(bbb[:5]) == older and sig5 == sig0 and std5 == std0
           and alt5 == alt0 + "+" + L.five_sig(_players(N, t5)) and isinstance(ts5, float)
           and m5b == sorted(bbb[1:]) == sent and alt5b not in (alt5, alt0) and alt5b.startswith(alt0 + "+")
           and nocol == m5b and alt_nocol == alt5b and gone == [] and alt_gone == alt0
           and "starter" in L.POOL_FIELDS and L.five_sig([]) == "" and L.five_sig(_players(N, t4)) == "",
           str((five0, m4, alt4 == alt0, m5, older, sig5 == sig0, std5 == std0, alt5, alt5b, nocol, alt_nocol == alt5b, gone,
                alt_gone == alt0))[:500])

    # ---- the automatic look at a saved lineup -------------------------------------------------------------------
    with H._Night(worlds=200) as E:
        G, nm = E.G, E.nm
        c = A.app.test_client()
        text = E.csv()
        # DDD: nobody listed by the watch, six men in the file -- five marked, the sixth left out
        ddd = [nm(1030 + j) for j in range(6)]
        t5 = _mark(text, set(ddd[:5]), {ddd[5]})
        H._post(c, "slate", csv=text, csv_ts=time.time() - 900, minutes_model=L.ALT)       # the morning's load, no marks
        E.tick()
        E.lane()
        E.lane()
        # a real lineup, built on the newer model before any mark: nobody in it is out or in doubt
        built = H._post(c, "build", settings={"n": 1}, minutes_model=L.ALT, csv=text, csv_ts=time.time() - 900)
        ids = [x["id"] for x in built["lineups"][0]["lineup"]]
        rec_real = {"sport": "nba", "dg": 4242, "file": None, "model": L.ALT, "ts": 1.0, "ids": ids, "confirmed": [],
                    "settings": {}}
        late_man = next(x for x in built["lineups"][0]["lineup"] if x["team"] in ("BBB", "CCC"))     # the later game
        keep = (N.fetch_pool, swap_watch.nba, A._nba_dfs_input)
        served = {"csv": text}
        N.fetch_pool = lambda dg: {"csv": served["csv"], "draft_group_id": int(dg), "source": "draftkings", "age_s": 0.0,
                                   "fetched_ts": time.time()}
        stub = {}
        fake = lambda slate, pj, rec, now: dict({"act": False, "error": None, "out": [], "doubt": [], "looked": True,
                                                 "model": ((pj or {}).get("minutes_model") or {}).get("served")}, **stub)
        pcw = open(os.path.join(_ROOT, "pc_worker.py"), encoding="utf-8").read()
        rec_new = {"sport": "nba", "dg": 4242, "file": None, "model": L.ALT, "ts": 1.0}
        rec_std = dict(rec_new, model=None)
        try:
            swap_watch.nba = fake
            plain = A._swap_look(rec_new, may_wait=True)     # no marks anywhere: looked at once
            served["csv"] = t5                               # DraftKings marks DDD's five
            first = A._swap_look(rec_new, may_wait=True)
            held = sorted(p["name"] for p in L._load(L.POOLS_FILE)[G.DATE]["players"] if p.get("starter") is True)
            std = A._swap_look(rec_std, may_wait=True)       # a lineup on the standard model never waits
            last = A._swap_look(rec_new)                     # nor a caller that does not say it understands a wait
            urgent = []
            for k in ({"out": ["A Man"]}, {"doubt": ["A Man (questionable)"]}, {"error": "no store tonight"}):
                stub.clear()
                stub.update(k)
                urgent.append(A._swap_look(rec_new, may_wait=True).get("wait"))        # told at once, never put off
            # a better lineup: put off when there is time to act on the newer answer, sent NOW when the change must
            # be made within FIVE_NEAR_S (or says no time at all) -- two waits would carry it past the PC's hurry rule
            near = []
            for by in (time.time() + L.FIVE_NEAR_S + 600, time.time() + L.FIVE_NEAR_S - 60, None):
                stub.clear()
                stub.update(act=True, by_ts=by)
                got = A._swap_look(rec_new, may_wait=True)
                near.append((got.get("wait"), (got.get("held") or {}).get("by_ts") == by if got.get("wait") else got.get("act")))
            stub.clear()
            A._nba_dfs_input = lambda d: (dict(keep[2](d)[0], mode="showdown"), "")
            showdown = A._swap_look(rec_new, may_wait=True)  # one game: its answer never reads minutes
            A._nba_dfs_input = keep[2]
            other_slate = L.five_wait(G.DATE, teams={"AAA", "BBB", "CCC"})      # none of THIS slate's clubs has a five
            this_slate = L.five_wait(G.DATE, teams={"DDD", "AAA"})
            # the real look (swap_watch.nba itself): nothing urgent -> put off; then DraftKings rules one of his men
            # out in the same file -> he is named at once, wait or no wait
            swap_watch.nba = keep[1]
            real_wait = A._swap_look(dict(rec_real), may_wait=True)
            served["csv"] = "\n".join((ln.rsplit(",", 2)[0] + ",O," + ln.rsplit(",", 1)[1])
                                      if ln.split(",")[2:3] == [late_man["name"]] else ln for ln in t5.splitlines()) + "\n"
            N._PROJ_CACHE.clear()
            real_out = A._swap_look(dict(rec_real), may_wait=True)
            served["csv"] = t5
            swap_watch.nba = fake
            # the route: only a PC that says it understands a wait is given one
            import saved_lineups
            keep_sv = (saved_lineups.get, saved_lineups.note_look, saved_lineups.starts_ahead, A._SIM_TOKEN)
            noted = []
            saved_lineups.get = lambda ident: dict(rec_new, id=ident) if ident == "L1" else None
            saved_lineups.note_look = lambda ident, act, why=None, **k: noted.append(why) or True
            saved_lineups.starts_ahead = lambda *a, **k: []
            A._SIM_TOKEN = "guard-token"
            try:
                def ask(**body):
                    v = c.post("/api/pc/swaps", json=dict(id="L1", **body), headers={"X-Sim-Token": "guard-token"}).get_json()
                    return "wait" if v.get("wait") is True and "marked the starters" in str(v.get("error")) \
                        else "looked" if v.get("looked") else str(v)[:80]
                route = [ask(**b) for b in ({"wait_ok": True}, {}, {"wait_ok": False}, {"wait_ok": "yes"}, {"wait_ok": 1},
                                            {"n": 1, "of": 3})]
            finally:
                saved_lineups.get, saved_lineups.note_look, saved_lineups.starts_ahead, A._SIM_TOKEN = keep_sv
            E.pc = "off"
            pc_off = L.five_wait(G.DATE)
            E.pc = "on"
            late = L.five_wait(G.DATE, now=time.time() + L.FIVE_WAIT_S + 1)
            no_want = L.five_wait("2020-01-01")
            E.tick()
            did = E.lane()
            did += E.lane()
            after = A._swap_look(rec_new, may_wait=True)
            answered = L.alt_result(G.DATE)[0] or {}
        finally:
            N.fetch_pool, swap_watch.nba, A._nba_dfs_input = keep
        retry = int(re.search(r"^SWAP_RETRY_S = (\d+)", pcw, re.M).group(1))
        ck("FV6 a look at a saved lineup remembers DraftKings' file as it read it, so the marks reach the PC between his "
           "visits, and is always MADE: a man who is out or in doubt, or a look that failed, is answered at once, with "
           "the real late swap too. Only a classic look on the newer minutes model with nothing urgent in it, from a "
           "PC that says it understands, is put off while the PC plays a five of THAT slate that has just arrived -- "
           "never on the standard model, a showdown, with the PC off, past the bound, or once that simulation landed; a "
           "change that must be made within twelve minutes is sent now; a look put off carries the answer it had and "
           "is not written on his page as one that could not be made",
           plain.get("looked") is True and first.get("wait") is True and "marked the starters" in first["error"]
           and first["act"] is False and held == sorted(ddd[:5]) and std.get("looked") is True
           and last.get("looked") is True and urgent == [None, None, None] and showdown.get("looked") is True
           and other_slate is None and "marked the starters" in str(this_slate)
           and real_wait.get("wait") is True and real_wait["act"] is False
           and real_out.get("wait") is None and real_out["act"] is True and late_man["name"] in real_out["out"]
           and route == ["wait"] + ["looked"] * 5 and noted == [None] * 5
           and near == [(True, True), (None, True), (None, True)] and first.get("held", {}).get("looked") is True
           and 480 + 2 * retry <= L.FIVE_NEAR_S
           and pc_off is None and late is None and no_want is None and "alt" in did
           and after.get("looked") is True and after.get("model") == L.ALT
           and (answered.get("five") or {}).get("DDD", {}).get("applied") is True
           and 0 < L.FIVE_WAIT_S < 2 * retry,
           str((plain, first, held, std, last, urgent, near, showdown, other_slate, this_slate, real_wait, real_out, route,
                noted, pc_off, late, did, after, answered.get("five")))[:1100])

        # ---- FV7: what the pages show ------------------------------------------------------------------------------
        q5 = dict(csv=t5, csv_ts=time.time())
        new = H._post(c, "slate", minutes_model=L.ALT, **q5)
        std_marks = H._post(c, "slate", **q5)
        rows = {p["name"]: p for p in new["players"]}
        mm = new["projections"]["minutes_model"] or {}

        def fig(s):
            return {p["name"]: (p["mean"], (p["minutes"] or {}).get("mean"), p["floor"], p["ceiling"]) for p in s["players"]}
        five_rows = [rows[n].get("starting_five") for n in ddd]
        # a newer run that FAILS says nothing about the simulation on the page: its five stay
        L._alt_answer(G.DATE, L._load(L.ALT_REQ)[G.DATE], why="the simulation failed (ValueError)")
        N._PROJ_CACHE.clear()
        still = (H._post(c, "slate", minutes_model=L.ALT, **q5)["projections"]["minutes_model"] or {}).get("five")
        ck("FV7 through the routes: the newer-minutes page says whose five the simulation it SERVES knew (read from that "
           "simulation's own file, so a newer run that failed does not take it away), marks each of the club's men in "
           "or out of it with his minutes before and after, and shows DraftKings' own mark; the standard page of the "
           "same file carries no such note and its own figures",
           mm.get("served") == L.ALT and (mm.get("five") or {}).get("DDD") == {"applied": True, "why": None, "by": "DraftKings"}
           and (mm.get("five") or {}).get("AAA", {}).get("applied") is False and still == mm.get("five")
           and "five" not in new["alt"]
           and [f and f["starting"] for f in five_rows] == [True] * 5 + [False]
           and all(isinstance(f["minutes_before"], float) and isinstance(f["minutes_after"], float) for f in five_rows)
           and [rows[n]["starting"] for n in ddd] == [True] * 5 + [False]
           and [rows[n]["starter"] for n in ddd] == ["confirmed"] * 5 + ["bench"]
           and all(p.get("starting_five") is None for p in std_marks["players"])
           and (std_marks["projections"]["minutes_model"] or {}).get("five") is None and fig(new) != fig(std_marks),
           str((mm, still, new["alt"], five_rows[:2]))[:500])


def _pc_checks(ck):
    """The PC's side of a wait (pc_worker.swap_step), with the site played by a function."""
    import pc_worker as PW
    t = 2000000000.0
    look = {"sport": "nba", "wave_ts": t, "due_ts": t - 900, "ids": ["a"]}
    asked, clock, mode = [], [0.0], ["wait"]
    keep = (PW._notify, PW.pcstamp.banner)
    quiet = {"act": False, "error": None, "out": [], "doubt": []}
    better = {"act": True, "error": None, "out": [], "doubt": [], "by_ts": t + 3600}

    mailed = []

    class _Mail(object):
        swap_found = staticmethod(lambda look, v: mailed.append(v) or "found")
        swap_unrun = staticmethod(lambda look, v: "unrun")

    def api(body):
        if body is None:
            return {"now": clock[0], "looks": [look]}
        asked.append(body.get("wait_ok"))
        m = mode[0]
        if m.startswith("wait") and body.get("wait_ok") is True:
            held = {"wait": quiet, "waitact": better}.get(m)                 # "waitbare": a site that sends none
            return dict({"act": False, "error": "DraftKings just marked the starters", "wait": True, "saved_ts": t - 7200,
                         "sport": "nba", "next_ts": t}, **({"held": held} if held else {}))
        if m == "down":
            raise OSError("restarting")
        if m == "unread":                            # the look ran again and could not be made
            return {"act": False, "error": "no fresh injury read for A Man"}
        return dict(quiet)

    def run(steps, modes):
        state, out = {}, []
        asked.clear()
        for k in range(steps):
            clock[0] = t - 900 + 61 * k
            mode[0] = modes[min(k, len(modes) - 1)]
            out += [g for _i, g in PW.swap_step(state, api, now=clock[0])]
        return out, list(asked)
    PW._notify = lambda fn: fn(_Mail)
    PW.pcstamp.banner = lambda *a, **k: None
    try:
        with contextlib.redirect_stdout(io.StringIO()):          # the PC's console lines are not this suite's output
            # the site keeps saying wait: after SWAP_WAITS the PC stops offering, and the look is made
            forever = run(6, ["wait"])
            # one wait, then the site stops answering: three real tries, and then the answer the look HAD made --
            # nothing to change is silence, a better lineup is his email, and with no such answer he is told to look
            dropped = run(6, ["wait", "down"]), run(6, ["waitact", "down"]), run(6, ["waitbare", "down"])
            # one wait, then the look runs three times and cannot be made: that is not silence, and he is told
            unread = run(6, ["wait", "unread"])
            # one wait, then the answer
            once = run(3, ["wait", "ok"])
    finally:
        PW._notify, PW.pcstamp.banner = keep
    ck("FV6b the PC's side: an answer that says wait is not one of its tries -- it asks again a minute later with all "
       f"three left -- it offers a wait at most SWAP_WAITS ({PW.SWAP_WAITS}) times a look, and the look after that is "
       "made; when the site stops ANSWERING after a wait, the answer the look had made stands (nothing to change: "
       "silence; a better lineup: his email, with when he saved the lineup and that the answer is minutes old) and "
       "only a look with no such answer tells him to look himself; a look that ran again and could not be made is "
       "told whatever was held",
       forever == (["waiting"] * PW.SWAP_WAITS + ["nothing better"], [True] * PW.SWAP_WAITS + [False])
       and dropped[0][0] == ["waiting", "again", "again", "nothing better"]
       and dropped[1][0] == ["waiting", "again", "again", "found"]
       and dropped[2][0] == ["waiting", "again", "again", "unrun"]
       and all(len(d[1]) == 1 + PW.SWAP_TRIES for d in dropped)
       and unread[0] == ["waiting", "again", "again", "unrun"]
       and len(mailed) == 1 and mailed[0].get("saved_ts") == t - 7200 and mailed[0].get("id") == "a"
       and "min ago; the site has not answered since" in str(mailed[0].get("note"))
       and once == (["waiting", "nothing better"], [True, True]) and PW.SWAP_WAITS * PW.SWAP_RETRY_S <= 300,
       str((forever, dropped, unread, mailed, once))[:700])


_DRIVE = r"""
const { chromium } = require("playwright");
const fs = require("fs");
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent("<html><body><div id='nbaDfs'></div></body></html>");
  await p.addScriptTag({ content: fs.readFileSync(process.argv[2], "utf8") });
  const o = await p.evaluate(() => {
    const five = { starting: true, minutes_before: 14.6, minutes_after: 22.64 };
    const men = [{ starting_five: five }, { starting_five: { starting: false } }, { starting: true }, { starting: false },
      { starter: "confirmed" }, { starter: "bench" }, { starter: "projected" }, { starter: "unknown" }, {},
      { starting_five: { starting: false }, starting: true }, { starting_five: five, starting: false }];
    return {
      col: men.map(_ndStarter),
      spot: _ndFlagWhy("spot_start", { starting_five: five }),
      left: _ndFlagWhy("left_out_of_five", { starting_five: { starting: false, minutes_before: 31, minutes_after: 25.5 } }),
      not: _ndFlagWhy("confirmed_starter_not_modelled", {}),
      line: _ndFiveLine({ five: { BBB: { applied: true, why: null }, AAA: { applied: false, why: "no starting five in the file yet" },
        CCC: { applied: false, why: "4 men are marked starting, not five" }, "D<D": { applied: true, why: null } } }),
      none: _ndFiveLine({ five: { AAA: { applied: false, why: "no starting five in the file yet" } } }),
      old: _ndFiveLine({}),
    };
  });
  console.log("RESULT " + JSON.stringify(o));
  await b.close();
})().catch((e) => { console.log("ERROR " + e.message); process.exit(1); });
"""


def _card_checks(ck):
    import guards_auto_mobile as MB
    js = open(os.path.join(_ROOT, "static", "nbadfs.js"), encoding="utf-8").read()
    static = (js.count("_ndStarter(p)") >= 2 and "p.starter === true ? \"yes\"" not in js and "${_ndFiveLine(mm)}" in js
              and "spot_start:" in js and "left_out_of_five:" in js and "passed its one test, on 2023-24 games" in js
              and "has not been measured yet" in js and "shortly before" not in js
              and "5.3 points before and 1.5 after" in js
              and "5.4" not in js[js.index("function _ndFlagWhy"):js.index("function _ndOfficialLink")])
    node, path = MB._playwright()
    if not node:
        ck(f"FV8 the browser run is skipped here ({path}); the card's starter column, flags and line are in the page's "
           "script", static)
        return
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "drive.js")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(_DRIVE)
        r = subprocess.run([node, f, os.path.join(_ROOT, "static", "nbadfs.js")], capture_output=True, text=True,
                           timeout=120, env=dict(os.environ, NODE_PATH=path))
    line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")), None)
    o = json.loads(line[7:]) if line else {}
    ck("FV8 the card: the starter column reads DraftKings' mark in the file loaded, then the simulation's own note, and "
       "is blank where neither says; the two flags say what moved, from and to, with the read's figures for THIS "
       "minutes model; the minutes box names the clubs whose five was used, how many had none marked and why "
       "another's was not used, claims no timing that was not measured, and says nothing for an older simulation",
       static and bool(o) and o["col"] == ["yes", "no", "yes", "no", "yes", "no", "", "", "", "yes", "no"]
       and "14.6 to 22.6" in o["spot"] and "usually comes off the bench" in o["spot"] and "5.3 points" in o["spot"]
       and "31.0 to 25.5" in o["left"] and "not in it" in o["left"]
       and "did not use that" in o["not"]
       and "used for BBB, D&lt;D (2 of 4 clubs)" in o["line"] and "not used: CCC (4 men are marked starting, not five)" in o["line"]
       and "1 club had no five marked in the file this ran on" in o["line"] and "AAA" not in o["line"]
       and "how long before is not measured yet" in o["line"]
       and "used for no club; 1 club had no five marked" in o["none"] and o["old"] == "",
       (r.stdout + r.stderr)[-400:])


def run(ck):
    _marks_checks(ck)
    _rule_checks(ck)
    _engine_checks(ck)
    _watch_checks(ck)
    _pc_checks(ck)
    _card_checks(ck)


if __name__ == "__main__":
    bad = []

    def _check(name, ok, detail=""):
        print(("  ok  " if ok else "FAIL  ") + name + ("" if ok else f"  [{detail}]"))
        if not ok:
            bad.append(name)
    run(_check)
    print(f"{N_CHECKS - len(bad)} passed, {len(bad)} failed")
    sys.exit(1 if bad else 0)
