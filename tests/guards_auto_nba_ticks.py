"""Guards for the owner's own starting five in the NBA DFS projection (2026-12-24; section TK; the owner: "build the
starting five ticks before Christmas").

DraftKings marks a club's five some time before its game, and how long before was not known when this was built. So the
five he ticks on the card (Confirm a club, "Ticked: the starting five") are that club's five for the newer minutes
model too, by the same rule as DraftKings' marks (guards FV1-FV8, tests/guards_auto_nba_five.py).

  TK1  whose five stands: exactly five he calls starting, all in the file; where DraftKings has a different one the
       NEWER stands, and ticking his again overrules it; four, six, a stranger or an expired word are no five; one
       club's never touches another's; and the card says which, by name
  TK2  through the routes and the PC's side: his ticks are played as marks are, by the newer-minutes simulation alone
       (the standard request carries none, and its figures are those of five men simply called available)
  TK3  a new five replaces the old one: the man no longer in it loses that word only (a minutes limit stays, an
       "available" stays), and nothing is replaced by four men, by two clubs' men or by a send that was partly refused
  TK4  a ticked man who is ruled out moves nothing, and the card says why
  TK5  a look at a saved lineup waits for the simulation that reads his ticks as it does for DraftKings' marks: bounded,
       only for his slate, and not once it has landed
  TK6  how early DraftKings marked each five is ledgered once a club a night, from dated files with the column, read
       before the tip
  TK7  the card: his five in the starter column, whose five each club goes by, and what the button did

    python3 tests/guards_auto_nba_ticks.py      # exits 1 on any failed check
"""
import json
import os
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

N_CHECKS = 7
MEN = ["Al One", "Bo Two", "Cy Three", "Di Four", "Ed Five", "Flo Six", "Gus Seven"]


def _rule_checks(ck):
    import nba_dfs_live as L
    t = 1_000_000.0
    day = L.board_date(t + 3600)

    def cur(dk=None, ts=None, club="AAA"):
        rows = [{"name": n, "team": c, "starter": (n in dk if dk is not None and c == club else None)}
                for c in ("AAA", "BBB") for n in MEN]
        return {"players": rows, "fives": {club: {"names": sorted(L._norm(n) for n in dk), "ts": ts}} if dk else {}}

    def ovs(names, ts=t, team="AAA", kind="starting", **more):
        return {L.key_of(n, team): {"name": n, "team": team, "tip_ts": t + 3600, "minutes": None,
                                    "status": dict({"kind": kind, "ts": ts}, **more)} for n in names}

    def got(c, o):
        f = L.fives_in_force(c, o, day)
        rows = L.with_fives(c["players"], f)
        said = L.fives_said(day, o, pools={day: c})
        return ({k: (v["by"], sorted(x["name"] for x in rows if x["team"] == k and x["starter"] is True))
                 for k, v in f.items()}, said["notes"], sorted(said["yours"]))
    his, dk = MEN[:5], MEN[1:6]                      # he has Al, DraftKings has Flo
    alone = got(cur(), ovs(his))
    older = got(cur(dk, t - 60), ovs(his))
    newer = got(cur(dk, t + 60), ovs(his))
    again = got(cur(dk, t + 60), ovs(his, reconfirmed_ts=t + 90))
    same = got(cur(his, t + 60), ovs(his))
    four, six = got(cur(), ovs(his[:4])), got(cur(dk, t - 60), ovs(MEN[:6]))
    avail = got(cur(), ovs(his, kind="available"))
    stranger = got(cur(), ovs(his[:4] + ["Not Here"]))
    stranger_dk = got(cur(dk, t - 60), ovs(his[:4] + ["Not Here"]))
    pair = got(cur(), ovs(his[:2]))
    tomorrow = {k: dict(v, tip_ts=t + 30 * 3600) for k, v in ovs(his).items()}        # the club's next game's file
    two = got(cur(dk, t - 60, club="BBB"), ovs(his))
    raw = ovs(his)
    wiz = cur()                                      # DraftKings' file writes WAS, ESPN's code is WSH
    wiz["players"] = [dict(r, team="WAS") if r["team"] == "AAA" else r for r in wiz["players"]]
    was = L.fives_said(day, ovs(his, team="WAS"), pools={day: wiz})
    expired = got(cur(), L.active_overrides(t + 3601, raw))
    base = cur(dk, t - 60)
    before = json.dumps(base, sort_keys=True)
    row0 = L.with_fives(base["players"], L.fives_in_force(base, ovs(his), day))
    others = [r["starter"] for r in row0 if r["team"] == "AAA"]
    ck("TK1 the five he calls starting are the club's five, every other man of it out of it, and no other club is "
       "touched; where DraftKings marks a different five the newer of the two stands and ticking his again overrules "
       "it; the same five is DraftKings'; four, six, five called available, a man not in the file, words past the tip "
       "and words on another night's game are no five; each case is said on the card by name, and the loaded file is not changed",
       alone[0] == {"AAA": ("you", sorted(his))} and alone[2] == ["AAA"] and alone[1] == ["AAA: going by your five."]
       and older[0] == {"AAA": ("you", sorted(his))} and "has Flo Six instead of Al One" in older[1][0]
       and newer[0] == {"AAA": ("DraftKings", sorted(dk))} and newer[2] == []
       and "after your ticks and it has Flo Six instead of Al One" in newer[1][0]
       and again[0] == older[0] and same[0] == {"AAA": ("DraftKings", sorted(his))}
       and same[1] == ["AAA: DraftKings marks the same five you ticked."]
       and four[0] == {} and "you ticked 4 as starting" in four[1][0]
       and six[0] == {"AAA": ("DraftKings", sorted(dk))} and "going by DraftKings' five" in six[1][0]
       and avail == ({}, [], []) and stranger[0] == {} and "not all of them are in the file" in stranger[1][0]
       and two[0] == {"BBB": ("DraftKings", sorted(dk)), "AAA": ("you", sorted(his))}
       and stranger_dk[0] == {"AAA": ("DraftKings", sorted(dk))} and "going by DraftKings' five" in stranger_dk[1][0]
       and "not all of them are in the file" in stranger_dk[1][0] and pair == ({}, [], [])
       and got(cur(), tomorrow) == ({}, [], [])
       and was == {"notes": ["WAS: going by your five."], "yours": {"WSH": sorted(L._norm(n) for n in his)}}
       and expired == ({}, [], []) and others == [True] * 5 + [False] * 2
       and json.dumps(base, sort_keys=True) == before,
       str((alone, older, newer, again, same, four, six, avail, stranger, two, expired))[:900])


def _night_checks(ck):
    import app as A
    import guards_auto_nba_five as FV
    import guards_auto_nba_held as H
    import nba_dfs as N
    import nba_dfs_live as L
    with H._Night(worlds=200) as E:
        G, nm = E.G, E.nm
        c = A.app.test_client()
        text, t0 = E.csv(), time.time() - 900
        q = dict(csv=text, csv_ts=t0)
        ddd = [nm(1030 + j) for j in range(6)]       # nobody of DDD is listed
        page = H._post(c, "slate", minutes_model=L.ALT, **q)
        ids = {p["name"]: p["id"] for p in page["players"]}

        def words(names, kind, **more):
            return H._post(c, "override", ids=[ids[n] for n in names], kind=kind, source="team", **dict(q, **more))

        def fig(s):
            return {p["name"]: (p["mean"], (p["minutes"] or {}).get("mean"), p["floor"], p["ceiling"]) for p in s["players"]}

        def play():
            E.tick()
            did = []
            for _i in range(3):
                did += E.lane()
            E.tick()                                 # the watch applies the standard answer
            N._PROJ_CACHE.clear()
            return did

        def sent(name):
            p = L._load(name)[G.DATE]["payload"]
            return sorted(x["name"] for x in p["pool"] if x.get("starter") is True), p.get("five_by")
        words(ddd[:5], "available")
        play()
        avail_std, avail_new = H._post(c, "slate", **q), H._post(c, "slate", minutes_model=L.ALT, **q)
        # a word is stamped to the millisecond it was typed; the standard request below differs by the words alone
        r = words(ddd[:5], "starting")
        waits = (L.five_wait(G.DATE, teams={"DDD", "AAA"}), L.five_wait(G.DATE, teams={"BBB", "CCC"}),
                 L.five_wait(G.DATE, now=time.time() + L.FIVE_WAIT_S + 1))
        E.pc = "off"
        waits += (L.five_wait(G.DATE),)
        E.pc = "on"
        E.tick()
        std_sent, new_sent = sent(L.REQ_FILE), sent(L.ALT_REQ)
        did = play()
        landed = L.five_wait(G.DATE, teams={"DDD"})
        std, new = H._post(c, "slate", **q), H._post(c, "slate", minutes_model=L.ALT, **q)
        rows = H._rows(new)
        mm = new["projections"]["minutes_model"] or {}
        moved = [rows[n].get("starting_five") for n in ddd]
        polled = H._post(c, "live", minutes_model=L.ALT, **q)
        # a club DraftKings and ESPN write differently: the simulation's five is kept under ESPN's code
        two = [dict(p, pid=i, team=t) for i, (p, t) in enumerate(zip(N.parse_csv(text)["players"], ("WAS", "UTA")))]
        note = {"starting": True, "minutes_before": 20.0, "minutes_after": 24.0}
        view = N.pool_view({"players": two}, {"players": {i: {"starting_five": note} for i in (0, 1)}, "minutes_model": {
            "five": {"WSH": {"applied": True, "by": "you"}, "UTAH": {"applied": True, "by": "DraftKings"}}}}, gates={})
        coded = [(p["team"], p["starting_five"]["by"]) for p in view]
        ck("TK2 his five ticks are played as DraftKings' marks are: the newer-minutes request carries exactly them and "
           "whose they are, its simulation moves each of the club's men by the rule, and the page shows them in the "
           "starter column as his and says whose five was used; the standard request carries no starter, and its "
           "figures are to the last digit those of the same five men called available",
           r["set"] == ddd[:5] and r["replaced"] == [] and "alt" in did
           and std_sent == ([], None) and new_sent == (sorted(ddd[:5]), {"DDD": "you"})
           and (mm.get("five") or {}).get("DDD") == {"applied": True, "why": None, "by": "you"}
           and mm["five"]["AAA"]["applied"] is False and mm["five"]["AAA"]["by"] == "DraftKings"
           and [f and f["starting"] for f in moved] == [True] * 5 + [False] and {f["by"] for f in moved} == {"you"}
           and r["five"] == {"used": True, "note": "DDD: going by your five."} and coded == [("WAS", "you"), ("UTA", "DraftKings")]
           and [rows[n]["starting"] for n in ddd] == [True] * 5 + [False]
           and {rows[n]["starting_by"] for n in ddd} == {"you"}
           and {p["starting_by"] for p in new["players"] if p["team"] != "DDD"} == {None}
           and fig(std) == fig(avail_std) and fig(new) != fig(avail_new)
           and polled["fives"] == ["DDD: going by your five."]
           and all(p.get("starting_five") is None for p in std["players"]),
           str((r.get("set"), did, std_sent, new_sent, mm.get("five"), moved[:1], polled.get("fives"),
                fig(std) == fig(avail_std), fig(new) != fig(avail_new)))[:700])
        ck("TK5 after his ticks a look at a saved lineup of that slate is put off, in his words, until the simulation "
           "that reads them lands -- never past the bound, for another slate, or with the PC off",
           "You just ticked a starting five" in str(waits[0]) and waits[1:] == (None, None, None) and landed is None,
           str((waits, landed)))

        # ---- TK3: a new five replaces the old one ---------------------------------------------------------------
        limit = H._post(c, "override", id=ids[ddd[0]], kind="minutes", minutes=30, **q)
        fewer = words(ddd[1:5], "starting")          # four men: nothing is replaced
        bbb = [nm(1010 + j) for j in range(3)]       # five men of two clubs are nobody's five
        mixed = words(ddd[1:3] + bbb, "starting")
        bad = H._post(c, "override", ids=[ids[n] for n in ddd[1:5]] + ["999999999"], kind="starting", **q)   # one refused
        kept = {k: v for k, v in L.active_overrides().items() if v["team"] == "DDD"}
        words([bbb[0]], "available")
        swap = words(ddd[1:6], "starting")
        now = L.active_overrides()
        first = now.get(L.key_of(ddd[0], "DDD")) or {}
        starters = sorted(v["name"] for v in now.values() if v["team"] == "DDD" and (v.get("status") or {}).get("kind") == "starting")
        other = {v["name"]: v["status"]["kind"] for v in now.values() if v["team"] == "BBB"}
        E.tick()
        after = sent(L.ALT_REQ)
        words([ddd[0]], "available")
        words([ddd[1]], "starting")                  # one man alone never replaces anybody
        still = L.active_overrides()[L.key_of(ddd[0], "DDD")]["status"]["kind"]
        words(ddd[1:6], "starting")                  # and five starters never take back a man's "available"
        still2 = L.active_overrides()[L.key_of(ddd[0], "DDD")]["status"]["kind"]
        H._post(c, "slate", csv=FV._mark(text, set(ddd[1:6]), {ddd[0]}), csv_ts=time.time(), minutes_model=L.ALT)
        agreed = words(ddd[1:6], "starting")         # DraftKings has marked those very five by now
        ck("TK3 five men of one club ticked at once replace the five before: the man left out loses that word alone -- "
           "his minutes limit stays, another club's words stay, and his \"available\" is never taken back -- and he is "
           "named; four men, two clubs' men or a send with a man refused replace nobody; and the answer says whether "
           "his five is the one that counts",
           (limit.get("override") or {}).get("minutes", {}).get("limit") == 30.0
           and fewer["replaced"] == [] and mixed["replaced"] == [] and bad["replaced"] == [] and len(bad["skipped"]) == 1
           and len(kept) == 5 and all(v["status"]["kind"] == "starting" for v in kept.values())
           and swap["replaced"] == [ddd[0]] and first.get("status") is None and first["minutes"]["limit"] == 30.0
           and starters == sorted(ddd[1:6]) and other == {bbb[0]: "available", bbb[1]: "starting", bbb[2]: "starting"}
           and after == (sorted(ddd[1:6]), {"DDD": "you"}) and still == still2 == "available"
           and agreed["five"] == {"used": False, "note": "DDD: DraftKings marks the same five you ticked."}
           and "five" not in fewer and "five" not in mixed and "five" not in bad,
           str((fewer.get("replaced"), mixed.get("replaced"), bad, len(kept), swap.get("replaced"), first, starters, other,
                after, still, still2))[:800])

        # ---- TK4: ESPN rules one of his five out ------------------------------------------------------------------
        E.rows["900"] = E.rows["900"] + [("DDD", ddd[2], "Out")]
        play()
        out = H._post(c, "slate", minutes_model=L.ALT, **q)
        why = ((out["projections"]["minutes_model"] or {}).get("five") or {}).get("DDD") or {}
        man = H._rows(out)[ddd[2]]
        ck("TK4 a ticked man ESPN then lists out stays out, his club is not moved by a five that cannot be right, and "
           "the page names him",
           man["avail"] == "out" and why.get("applied") is False and ddd[2] in str(why.get("why"))
           and "ruled out" in str(why.get("why")) and all(p.get("starting_five") is None for p in out["players"]),
           str((man.get("avail"), why))[:400])


def _seen_checks(ck):
    import guards_auto_nba_five as FV
    import guards_auto_nba_held as H
    import errlog
    import nba_dfs as N
    import nba_dfs_live as L
    said, keep = [], errlog.note
    with H._Night(worlds=200) as E:
        G, nm = E.G, E.nm
        text = E.csv()
        ddd, bbb, aaa = ([nm(k + j) for j in range(n)] for k, n in ((1030, 6), (1010, 6), (1000, 5)))
        tip = E.games[0]["start_ts"]
        five = FV._mark(text, set(ddd[:5]), {ddd[5]})
        both = FV._mark(text, set(ddd[:5]) | set(bbb[:5]), {ddd[5], bbb[5]})
        nocol, four = text, FV._mark(text, set(ddd[:4]))

        def load(csv, before_tip, dated=True):
            s = N.parse_csv(csv)
            L.register_pool(G.DATE, s["players"], file_ts=tip - 60 * before_tip, dated=dated,
                            marks=s.get("starting_col") is True)
        errlog.note = lambda code, *a, **k: said.append((code, k.get("msg")))
        try:
            load(five, 59, dated=False)              # pasted text, the night's first file: its age is not known
            load(four, 58)
            load(nocol, 50)                          # no Starting column: says nothing about when
            n0 = len([x for x in said if x[0] == "NBAFIVE-seen"])
            load(five, 35)
            load(five, 30)
            load(both, 20)
            load(both, 20)
            load(FV._mark(text, set(ddd[1:6]) | set(bbb[:5]) | set(aaa), {ddd[0], bbb[5]}), -5)   # after AAA's tip
        finally:
            errlog.note = keep
        cur = L._load(L.POOLS_FILE)[G.DATE]
        load(FV._mark(text, set(bbb[:4])), -6)
        load(FV._mark(text, set(bbb[:5]), {bbb[5]}), -7)
        flick = L._load(L.POOLS_FILE)[G.DATE]["fives"]["BBB"]["ts"]
    lines = [m for code, m in said if code == "NBAFIVE-seen"]
    ck("TK6 the first dated file that holds a club's five is ledgered once, with how long before the tip it was read and "
       "the newest file without it; a file with no Starting column, pasted text and a file read after the tip say "
       "nothing about when; a five that goes and comes back the same keeps the time it first stood",
       n0 == 0 and lines == ["DDD: five marked in the file read 35 min before its tip; not in the one read 58 min before",
                             lines[1] if len(lines) == 2 else None]
       and lines[1].startswith("BBB: five marked in the file read") and lines[1].count("not in the one read") == 1
       and abs(cur["fives_seen"]["DDD"]["first_ts"] - (tip - 2100)) < 1
       and not cur["fives_seen"]["AAA"].get("first_ts") and cur["fives"]["AAA"]["ts"] == tip + 300
       and cur["fives"]["DDD"]["ts"] == tip + 300 and cur["fives"]["BBB"]["ts"] == tip - 1200 == flick,
       str((n0, lines, cur.get("fives_seen"), cur.get("fives")))[:600])


_DRIVE = r"""
const { chromium } = require("playwright");
const fs = require("fs");
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent("<html><body><div id='nbaDfs'></div></body></html>");
  await p.addScriptTag({ content: fs.readFileSync(process.argv[2], "utf8") });
  const o = await p.evaluate(async () => {
    const five = { starting: true, minutes_before: 14.6, minutes_after: 22.6 };
    const box = document.getElementById("nbaDfs"), posts = [];
    const men = Array.from({ length: 7 }, (_x, i) => ({ id: "p" + i, name: "Man " + i, team: "ATL", start_ts: Date.now() / 1000 + 3600, avail: "ok" }));
    const answer = { set: ["Man 0", "Man 1", "Man 2", "Man 3", "Man 4"], skipped: [], replaced: ["Man <6>"], live: { fives: ["ATL: going by your <five>."] }, five: { used: true, note: "ATL: going by your five." } };
    _ndJSON = async (u, body) => { posts.push([u, body && body.kind, body && body.ids]); return JSON.parse(JSON.stringify(answer)); };
    _ndReadSlate = async () => {}; _ndDraw = () => {};
    const press = async (on, ids) => {
      _ndSettings.minutes_model = on; _ND.slate = { players: men, projections: {} }; _ND.live = null;
      _ND.cfm = { team: "ATL", ids: ids || ["p0", "p1", "p2", "p3", "p4"] };
      const form = _ndCfmForm();
      await _ndConfirmTeam(box, "starting");
      return { msg: _ND.msg, box: _ndModelBox(), form };
    };
    const on = await press(true), off = await press(false);
    answer.five = { used: false, note: "ATL: DraftKings marks the same five you ticked." };
    const same = await press(true);
    answer.set = ["Man 0"]; answer.replaced = []; delete answer.five;
    const one = await press(true, ["p0"]);
    const his = Object.assign({ by: "you" }, five);
    return {
      col: [{ starting: true, starting_by: "you" }, { starting: false, starting_by: "you" }, { starting: true }].map(_ndStarter),
      spot: _ndFlagWhy("spot_start", { starting_five: his, starting_by: null }),
      left: _ndFlagWhy("left_out_of_five", { starting_five: his }),
      dk: _ndFlagWhy("spot_start", { starting_five: Object.assign({ by: "DraftKings" }, five), starting_by: "you" }),
      line: _ndFiveLine({ five: { ATL: { applied: true, by: "you" }, BOS: { applied: true, by: "DraftKings" } } }),
      on, off, one, same, posts,
    };
  });
  console.log("RESULT " + JSON.stringify(o));
  await b.close();
})().catch((e) => { console.log("ERROR " + e.message); process.exit(1); });
"""


def _card_checks(ck):
    import guards_auto_mobile as MB
    js = open(os.path.join(_ROOT, "static", "nbadfs.js"), encoding="utf-8").read()
    static = ("does not use confirmed starters" not in js and "no automatic source confirms a starter" not in js
              and "Ticking a new five replaces the old one" in js and "the newer of the two counts" in js)
    node, path = MB._playwright()
    if not node:
        ck(f"TK7 the browser run is skipped here ({path}); the card's words on his ticks are in the page's script", static)
        return
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "drive.js")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(_DRIVE)
        r = subprocess.run([node, f, os.path.join(_ROOT, "static", "nbadfs.js")], capture_output=True, text=True,
                           timeout=120, env=dict(os.environ, NODE_PATH=path))
    line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")), None)
    o = json.loads(line[7:]) if line else {}
    ck("TK7 the card: his five read \"yes (you)\" in the starter column and the flags say it was his tick; the button "
       "sends exactly the five, says the numbers are being redone with them (or that the standard model does not count "
       "them), and names who no longer counts as starting; the minutes box says whose five each club goes by, with the "
       "newer model on only; a player's flags name whose five the simulation on the page was played with; the button needs exactly five ticked",
       static and bool(o) and o["col"] == ["yes (you)", "no", "yes"]
       and o["spot"].startswith("You ticked him as one of tonight's starting five") and o["left"].startswith("You ticked his club's")
       and o["dk"].startswith("DraftKings marks him in tonight's starting five")
       and "used for ATL (your ticks), BOS (2 of 2 clubs)" in o["line"]
       and "Your PC redoes the numbers with this five next (it has to be on)" in o["on"]["msg"] and "no longer counted as starting: Man <6> (if he is held" in o["on"]["msg"]
       and "DraftKings marks the same five" in o["same"]["msg"] and "redoes" not in o["same"]["msg"]
       and "Only the newer minutes model counts a starting five, and it is off" in o["off"]["msg"]
       and "going by your &lt;five&gt;." in o["on"]["box"] and "going by your" not in o["off"]["box"]
       and "redoes" not in o["one"]["msg"] and "no longer" not in o["one"]["msg"]
       and 'data-kind="starting" title' in o["on"]["form"] and 'data-kind="starting" disabled' in o["one"]["form"]
       and o["posts"][0] == ["/api/nba/dfs/override", "starting", ["p0", "p1", "p2", "p3", "p4"]],
       (json.dumps(o) + r.stderr)[-700:])


def run(ck):
    _rule_checks(ck)
    _night_checks(ck)
    _seen_checks(ck)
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
