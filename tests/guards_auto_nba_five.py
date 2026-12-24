"""Guards for tonight's starting five in the NBA DFS projection (2026-12-24; section FV; the owner: "Build starter fix").

The rule was registered and read once on 2023-24 (research/reports/nba_starters.md, guards SR1-SR2). These hold the
BUILD: where the five come from, that only the owner's newer-minutes simulation reads them, and that it reads them to
the letter of the registered rule.

  FV1  DraftKings' "In Starting Lineup" mark becomes the table's Starting column: Y for a marked man, N for his
       teammates only when exactly five of the club are marked, found by DraftKings' own name for the attribute
  FV2  production's move is the registered one (every value on a grid, the constants the read's), copied, not imported
  FV3  off (the default, and everything standard): marks in the file move no figure and no world; the night's store,
       the watch's recalculation and its request never read them
  FV4  on: a club with exactly five marked is moved man by man by the rule, its starters sure to play, the other game
       untouched world for world; four, six, or a marked man who is ruled out move nothing and say why; several
       processes give the one-process answer
  FV5  the remembered file keeps the marks (a newer file replaces them, an older never), they are not in the standard
       request's signature, and they are in the newer-minutes request's only once a club has five
  FV6  a look at a saved lineup remembers the file it read, waits (bounded, under two of the PC's retries) while the
       PC plays a five that has just arrived, and never waits on the standard model, with the PC off, or afterwards
  FV7  through the routes: the newer-minutes page shows whose five the simulation knew and each moved man's note; the
       standard page is figure for figure the page of a night with no marks
  FV8  the card: the starter column, the two flags' explanations and the line on whose five was used

    python3 tests/guards_auto_nba_five.py      # exits 1 on any failed check
"""
import inspect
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

N_CHECKS = 8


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
    ck("FV1 DraftKings' starting mark fills the Starting column: Y for a marked man, N for his teammates only once "
       "exactly five of the club are marked (four or six say nothing of the rest), nothing while none is marked; the "
       "attribute is found by DraftKings' name for it (a list that does not name it marks nobody; only a file with no "
       "list uses the id), a showdown's two rows are one man, and the column is the header's last",
       five == {("AAA", True): 5, ("AAA", False): 2, ("BBB", True): 5, ("BBB", False): 2}
       and four == {("AAA", True): 4, ("AAA", None): 3, ("BBB", True): 5, ("BBB", False): 2}
       and six == {("AAA", True): 6, ("AAA", None): 1, ("BBB", None): 7}
       and none == {("AAA", None): 7, ("BBB", None): 7} == other
       and bare == {("AAA", True): 5, ("AAA", False): 2, ("BBB", None): 7}
       and sd == five and N.HEADER[-1] == "Starting" and sum(ln.endswith(",Y") for ln in text.splitlines()) == 5
       and sum(ln.endswith(",N") for ln in text.splitlines()) == 2
       and N.STARTING_ATTR == "in starting lineup" and N.FIVE == 5,
       str((five, four, six, none, other, bare, sd))[:400])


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
    import guards_auto_nba_held as H
    import nba_dfs as N
    import nba_dfs_live as L
    import nba_dfs_proj as X
    import nba_projection as NP
    with H._Night(worlds=300) as E:
        G, nm, now = E.G, E.nm, time.time()
        text = E.csv()

        def night(t, five, **kw):
            pl = _players(N, t)
            recs = NP.for_pool(G.DATE, pl, now=now, engine_fill=True, state=E.state)
            return X.build(pl, G.DATE, records=recs, now=now, n_worlds=300, seed=11, simulate=True, state=E.state,
                           entries=E.entries, fill="headroom", starting_five=five, **kw)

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
        ck("FV3 off, the default: a file with a club's five marked gives the figures and the worlds of a file with none, "
           "man for man (the marked men only say the simulation did not use it), and the standard paths -- the night's "
           "store, the injury recalculation, the server's read -- never ask for it",
           figs(off) == figs(base) and off["worlds"] == base["worlds"] and flags_off == ["confirmed_starter_not_modelled"]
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
        par = night(t5, True, workers=2)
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
           "move nothing and say why; two processes give the one-process answer; a questionable man's \"if he sits\" "
           "scenario starts his teammates from the same moved minutes",
           moved_ok and teams["BBB"]["applied"] and teams["BBB"]["marked"] == 5 and not teams["AAA"]["applied"]
           and "no starting five" in teams["AAA"]["why"]
           and "left_out_of_five" in left["flags"] and left["starter_prob"] >= 0.5
           and left["meta"]["minutes_projected"] < o1[out_man]["meta"]["minutes_projected"]
           and sorted(spot) == sorted(bench_starter)
           and all(on["worlds"][i] == off["worlds"][i] for i in other_game)
           and figs(four) == figs(base) and "marks 4 starters, not five" in why_of(four)
           and figs(six) == figs(base) and "marks 6 starters, not five" in why_of(six)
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
        t5b = _mark(text, set(bbb[1:]), {bbb[0]})
        t0 = time.time() - 600

        def pool():
            return L._load(L.POOLS_FILE)[G.DATE]

        def marks():
            return sorted(p["name"] for p in pool()["players"] if p.get("starter") is True)
        H._post(c, "slate", csv=text, csv_ts=t0, minutes_model=L.ALT)
        sig0, five0 = pool()["sig"], pool().get("five")
        E.tick()
        std0 = L._load(L.REQ_FILE)[G.DATE]["sig"]
        alt0 = L._load(L.ALT_REQ)[G.DATE]["sig"]
        H._post(c, "slate", csv=t4, csv_ts=t0 + 60, minutes_model=L.ALT)
        E.tick()
        alt4, m4 = L._load(L.ALT_REQ)[G.DATE]["sig"], marks()
        H._post(c, "slate", csv=t5, csv_ts=t0 + 120, minutes_model=L.ALT)
        E.tick()
        sig5, alt5, m5, std5 = pool()["sig"], L._load(L.ALT_REQ)[G.DATE]["sig"], marks(), L._load(L.REQ_FILE)[G.DATE]["sig"]
        ts5 = pool().get("five_ts")
        H._post(c, "slate", csv=text, csv_ts=t0 + 30, minutes_model=L.ALT)          # an OLDER file: nothing moves
        older = marks()
        H._post(c, "slate", csv=t5b, csv_ts=t0 + 180, minutes_model=L.ALT)          # the five changed
        E.tick()
        alt5b, m5b = L._load(L.ALT_REQ)[G.DATE]["sig"], marks()
        payload = L._load(L.ALT_REQ)[G.DATE]["payload"]
        sent = sorted(p["name"] for p in payload["pool"] if p.get("starter") is True)
        ck("FV5 the remembered file keeps DraftKings' marks -- a newer file replaces them, an older one never -- outside "
           "the pool's signature: the standard recalculation's request is the same with and without them, and the "
           "newer-minutes request changes only when a club has five (four marked is the old signature), again when "
           "the five change, and carries the marked men to the PC",
           five0 in (None, "") and m4 == sorted(bbb[:4]) and alt4 == alt0 and "+" not in alt0
           and m5 == sorted(bbb[:5]) == older and sig5 == sig0 and std5 == std0
           and alt5 == alt0 + "+" + L.five_sig(_players(N, t5)) and isinstance(ts5, float)
           and m5b == sorted(bbb[1:]) == sent and alt5b not in (alt5, alt0) and alt5b.startswith(alt0 + "+")
           and "starter" in L.POOL_FIELDS and L.five_sig([]) == "" and L.five_sig(_players(N, t4)) == "",
           str((five0, m4, alt4 == alt0, m5, sig5 == sig0, std5 == std0, alt5, alt5b))[:400])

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
        keep = (N.fetch_pool, swap_watch.nba)
        served = {"csv": text}
        N.fetch_pool = lambda dg: {"csv": served["csv"], "draft_group_id": int(dg), "source": "draftkings", "age_s": 0.0,
                                   "fetched_ts": time.time()}
        swap_watch.nba = lambda slate, pj, rec, now: {"act": False, "error": None, "looked": True,
                                                      "model": ((pj or {}).get("minutes_model") or {}).get("served")}
        pcw = open(os.path.join(_ROOT, "pc_worker.py"), encoding="utf-8").read()
        rec_new = {"sport": "nba", "dg": 4242, "file": None, "model": L.ALT, "ts": 1.0}
        rec_std = dict(rec_new, model=None)
        try:
            plain = A._swap_look(rec_new, may_wait=True)     # no marks anywhere: looked at once
            served["csv"] = t5                               # DraftKings marks DDD's five
            first = A._swap_look(rec_new, may_wait=True)
            held = sorted(p["name"] for p in L._load(L.POOLS_FILE)[G.DATE]["players"] if p.get("starter") is True)
            std = A._swap_look(rec_std, may_wait=True)       # a lineup on the standard model never waits
            last = A._swap_look(rec_new)                     # nor the PC's last try, nor a caller that will not ask again
            # the route: the PC says which try it is, and only one that is not its last may be asked to come back
            import saved_lineups
            keep_sv = (saved_lineups.get, saved_lineups.note_look, saved_lineups.starts_ahead, A._SIM_TOKEN)
            saved_lineups.get = lambda ident: dict(rec_new, id=ident) if ident == "L1" else None
            saved_lineups.note_look = lambda *a, **k: True
            saved_lineups.starts_ahead = lambda *a, **k: []
            A._SIM_TOKEN = "guard-token"
            try:
                def ask(**body):
                    v = c.post("/api/pc/swaps", json=dict(id="L1", **body), headers={"X-Sim-Token": "guard-token"}).get_json()
                    return "wait" if "marked the starters" in str(v.get("error")) else "looked" if v.get("looked") else str(v)[:80]
                route = [ask(**b) for b in ({"n": 1, "of": 3}, {"n": 2, "of": 3}, {"n": 3, "of": 3}, {}, {"n": True, "of": 3},
                                            {"n": 0, "of": 3}, {"n": "1", "of": "3"})]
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
            N.fetch_pool, swap_watch.nba = keep
        retry = int(re.search(r"^SWAP_RETRY_S = (\d+)", pcw, re.M).group(1))
        tries = int(re.search(r"^SWAP_TRIES = (\d+)", pcw, re.M).group(1))
        ck("FV6 a look at a saved lineup remembers DraftKings' file as it read it, so the marks reach the PC between his "
           "visits; on the newer minutes model it asks to be made again while the PC plays a five that has just "
           "arrived -- for less than two of the PC's retries, and never on the try the PC says is its last (or from a "
           "caller that does not say) -- and never on the standard model, with the PC off, afterwards, or once that "
           "simulation has landed",
           plain.get("looked") is True and first.get("error") and "marked the starters" in first["error"]
           and first["act"] is False and held == sorted(ddd[:5]) and std.get("looked") is True
           and last.get("looked") is True and route == ["wait", "wait"] + ["looked"] * 5
           and '"n": n, "of": SWAP_TRIES' in pcw
           and pc_off is None and late is None and no_want is None and "alt" in did
           and after.get("looked") is True and after.get("model") == L.ALT
           and (answered.get("five") or {}).get("DDD", {}).get("applied") is True
           and 0 < L.FIVE_WAIT_S < 2 * retry and tries >= 3,
           str((plain, first, held, std, last, route, pc_off, late, did, after, answered.get("five")))[:600])

        # ---- FV7: what the pages show ------------------------------------------------------------------------------
        q5 = dict(csv=t5, csv_ts=time.time())
        new = H._post(c, "slate", minutes_model=L.ALT, **q5)
        std_marks = H._post(c, "slate", **q5)
        std_plain = H._post(c, "slate", csv=text, csv_ts=time.time())
        rows = {p["name"]: p for p in new["players"]}

        def fig(s):
            return {p["name"]: (p["mean"], (p["minutes"] or {}).get("mean"), p["floor"], p["ceiling"]) for p in s["players"]}
        five_rows = [rows[n].get("starting_five") for n in ddd]
        ck("FV7 through the routes: the newer-minutes page says whose five its simulation knew, marks each of the club's "
           "men in or out of it with his minutes before and after, and shows DraftKings' own mark; the standard page of "
           "the same file is figure for figure the page of a file with no marks, and carries no such note",
           (new["projections"]["minutes_model"] or {}).get("served") == L.ALT
           and (new["alt"]["five"] or {}).get("DDD") == {"applied": True, "why": None}
           and (new["alt"]["five"] or {}).get("AAA", {}).get("applied") is False
           and [f and f["starting"] for f in five_rows] == [True] * 5 + [False]
           and all(isinstance(f["minutes_before"], float) and isinstance(f["minutes_after"], float) for f in five_rows)
           and [rows[n]["starting"] for n in ddd] == [True] * 5 + [False]
           and [rows[n]["starter"] for n in ddd] == ["confirmed"] * 5 + ["bench"]
           and fig(std_marks) == fig(std_plain) and all(p.get("starting_five") is None for p in std_marks["players"])
           and fig(new) != fig(std_marks),
           str((new["alt"], five_rows[:2], fig(std_marks) == fig(std_plain)))[:400])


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
      { starting_five: { starting: false }, starting: true }];
    return {
      col: men.map(_ndStarter),
      spot: _ndFlagWhy("spot_start", { starting_five: five }),
      left: _ndFlagWhy("left_out_of_five", { starting_five: { starting: false, minutes_before: 31, minutes_after: 25.5 } }),
      not: _ndFlagWhy("confirmed_starter_not_modelled", {}),
      line: _ndFiveLine({ five: { BBB: { applied: true, why: null }, AAA: { applied: false, why: "no starting five in the file yet" },
        CCC: { applied: false, why: "the file marks 4 starters, not five" }, "D<D": { applied: true, why: null } } }),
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
    static = (js.count("_ndStarter(p)") >= 2 and "p.starter === true ? \"yes\"" not in js and "${_ndFiveLine(alt)}" in js
              and "spot_start:" in js and "left_out_of_five:" in js and "passed its one test, on 2023-24 games" in js
              and "has not been measured yet" in js)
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
    ck("FV8 the card: the starter column reads the simulation's own note first, then DraftKings' mark, and is blank "
       "where neither says; the two flags say what moved, from and to; the minutes box names the clubs whose five was "
       "used and why another's was not, and says nothing for a simulation from before this",
       static and bool(o) and o["col"] == ["yes", "no", "yes", "no", "yes", "no", "", "", "", "no"]
       and "14.6 to 22.6" in o["spot"] and "usually comes off the bench" in o["spot"]
       and "31.0 to 25.5" in o["left"] and "not in it" in o["left"]
       and "did not use that" in o["not"]
       and "BBB, D&lt;D known and used (2 of 4 clubs)" in o["line"] and "CCC (the file marks 4 starters, not five)" in o["line"]
       and "AAA (" not in o["line"] and "none of the 1 clubs' fives" in o["none"] and o["old"] == "",
       (r.stdout + r.stderr)[-400:])


def run(ck):
    _marks_checks(ck)
    _rule_checks(ck)
    _engine_checks(ck)
    _watch_checks(ck)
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
