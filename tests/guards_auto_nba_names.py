"""Guards for the NBA name key (2026-12-04; section NN).

On the 12-04 two-game slate DraftKings listed "PJ Washington" ($5,000, a starter) and ESPN "P.J. Washington":
nba_projection._norm turned the periods into spaces, "p j washington" against "pj washington", so the join every NBA
screen makes between the DraftKings pool and the board found nothing -- no projection, no injury read ("status
unknown, no read time") -- and the NBA DFS optimizer never considered him. The key now joins a run of single
letters (initials); every name without one keys exactly as before.

2026-12-22: "Alexandre Sarr" on DraftKings, "Alex Sarr" on ESPN -- a healthy $5,000 centre with a dash for a
projection on every Washington night, and nothing on the page said why (NN4-NN6).

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_nba_names.py      # exits 1 on any failed check
"""
import os
import re
import sys
import unicodedata

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def _old_norm(n):
    """The key as it was before 2026-12-04, for the 'nothing else moved' check."""
    s = unicodedata.normalize("NFKD", n or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", " ", s)
    return " ".join(re.sub(r"[^a-z ]", " ", s).split())


def run(ck):
    import nba_projection as NP
    import nba_dfs_proj as P

    same = [("P.J. Washington", "PJ Washington"), ("P. J. Washington", "PJ Washington"),
            ("T.J. McConnell", "TJ McConnell"), ("O.G. Anunoby", "OG Anunoby"), ("R.J. Barrett", "RJ Barrett")]
    plain = ["Jaren Jackson Jr.", "Nickeil Alexander-Walker", "Kentavious Caldwell-Pope", "Dereck Lively II",
             "Victor Wembanyama", "Nikola Jokić", "Shai Gilgeous-Alexander", "Gary Trent Jr.", "Kyrie Irving"]
    ck("NN1 the NBA name key joins initials -- ESPN's 'P.J. Washington' and DraftKings' 'PJ Washington' are one "
       "player (the 12-04 slate's missing starter), as are 'P. J.', 'T.J.', 'O.G.', 'R.J.' -- and every name without "
       "a run of single letters keys exactly as the old key did",
       all(NP._norm(a) == NP._norm(b) for a, b in same) and NP._norm("PJ Washington") == "pj washington"
       and all(NP._norm(n) == _old_norm(n) for n in plain),
       str([(a, NP._norm(a), NP._norm(b)) for a, b in same if NP._norm(a) != NP._norm(b)]))

    # the join every NBA screen makes: the DraftKings pool against the board's records (for_pool)
    saved = NP.load
    try:
        NP.load = lambda date, now=None, boards=None: {"records": [
            {"name": "P.J. Washington", "team": "DAL", "player_id": 4278078},
            {"name": "Daniel Gafford", "team": "DAL", "player_id": 4278049}]}
        got = NP.for_pool("2026-12-04", [{"name": "PJ Washington", "team": "DAL"},
                                         {"name": "Daniel Gafford", "team": "DAL"},
                                         {"name": "PJ Washington", "team": "SAS"}])
    finally:
        NP.load = saved
    ck("NN2 the DraftKings pool's 'PJ Washington' (DAL) finds the board's 'P.J. Washington' record -- his projection "
       "and his injury read -- while the club still has to match (the same name on another club finds nothing)",
       got[0] is not None and got[0]["player_id"] == 4278078 and got[1]["player_id"] == 4278049 and got[2] is None,
       str(got))

    old_store = {"names": {"p j washington|DAL": "4278078", "daniel gafford|DAL": "4278049"}}
    ck("NN3 a simulation store keyed before the fix ('p j washington|DAL') still answers the new key, so the store "
       "built earlier the same day serves him without a rebuild; a direct hit and a miss stay what they were",
       P._store_pid(old_store, "PJ Washington", "DAL") == "4278078"
       and P._store_pid(old_store, "Daniel Gafford", "DAL") == "4278049"
       and P._store_pid(old_store, "PJ Washington", "SAS") is None, "")

    # ---- NN4: a first name the two sides spell differently (2026-12-22) ----------------------------------------------
    import nba_dfs_live as L
    apart = [("Jalen Williams", "Jaylin Williams"), ("Alex Sarr", "Alex Caruso"), ("Cam Thomas", "Cam Whitmore"),
             ("Sarr", "Alexandre")]
    whole = ["Nickeil Alexander-Walker", "Shai Gilgeous-Alexander", "Alex Caruso", "Alexandre"]
    try:
        NP.load = lambda date, now=None, boards=None: {"records": [
            {"name": "Alex Sarr", "team": "WSH", "player_id": 4845367},
            {"name": "Tristan Vukcevic", "team": "WSH", "player_id": 1}]}
        got4 = NP.for_pool("2026-12-22", [{"name": "Alexandre Sarr", "team": "WAS"},
                                          {"name": "Alexandre Sarr", "team": "OKC"}])
    finally:
        NP.load = saved
    listed = {"401": {"read_ts": 200.0, "listed": {"9": {"name": "Alex Sarr", "team": "WSH", "value": "Out",
                                                         "level": "out", "espn": "Out"}}}}
    st4 = L._watch_status(None, "401", "Alexandre Sarr", "WAS", listed)
    ck("NN4 DraftKings' 'Alexandre Sarr' is ESPN's 'Alex Sarr' at every join -- the board's record, the simulation "
       "store (one keyed before the fix too), and the injury watch's listing, where an Out on 'Alex' must reach him "
       "-- while the club still has to match, two teammates stay two, and a last name is never shortened",
       got4[0] is not None and got4[0]["player_id"] == 4845367 and got4[1] is None
       and P._store_pid({"names": {"alex sarr|WSH": "7"}}, "Alexandre Sarr", "WAS") == "7"
       and P._store_pid({"names": {"alexandre sarr|WSH": "7"}}, "Alex Sarr", "WAS") == "7"
       and L.key_of("Alexandre Sarr", "WAS") == L.key_of("Alex Sarr", "WSH") and (st4 or {}).get("level") == "out"
       and all(NP._norm(a) != NP._norm(b) for a, b in apart) and all(NP._norm(n) == _old_norm(n) for n in whole),
       f"{got4} {st4}")

    # ---- NN5: the engine's own pool join uses the same key -----------------------------------------------------------
    import nba_matchup as NM
    ck("NN5 the engine's join for a man under the board's 18-minute floor (nba_matchup._dfs) keys names as every other "
       "NBA join does -- it used Kalshi's title key, which joins neither 'P.J.' to 'PJ' nor 'Alexandre' to 'Alex'",
       all(NM._norm(a) == NM._norm(b) for a, b in same + [("Alexandre Sarr", "Alex Sarr")])
       and all(NM._norm(n) == NP._norm(n) for n in plain + whole),
       str([(a, NM._norm(a), NM._norm(b)) for a, b in same if NM._norm(a) != NM._norm(b)]))

    # ---- NN6: the card says when a priced, healthy man has no projection ---------------------------------------------
    import shutil
    import subprocess
    src = open(os.path.join(_ROOT, "static", "nbadfs.js"), encoding="utf-8").read()
    body = src[src.index("const _ND_PRICED"):src.index("// The projection model's own verdict with its caveats")]
    node = shutil.which("node")
    code = ('const _ndEsc = (x) => String(x == null ? "" : x).replace(/</g, "&lt;"), _ndMoney = (x) => "$" + Number(x).toLocaleString("en-US");\n'
            + body + """
const P = (name, salary, mean, level, start_ts) => ({ name, team: "WAS", salary, mean, gate: { level }, start_ts: start_ts || 900 });
const one = [P("Alexandre Sarr", 5000, null, "unknown"), P("Bench Man", 3000, null, "unknown"), P("Out Man", 9000, null, "out"),
  P("Fine Man", 8000, 31.2, "active"), P("Tipped Man", 7000, null, "active", 100)];
const many = ["A", "B", "C", "D", "E<b>"].map((n, i) => P(n, 4000 + 100 * i, null, "active"));
console.log(JSON.stringify([_ndUnmatched(one, 500).map((p) => p.name), _ndUnmatchedLine(one, 500), _ndUnmatchedLine(many, 500),
  _ndUnmatchedLine([P("Fine Man", 8000, 31.2, "active")], 500)]));""")
    if not node:
        ck("NN6 node is available to run the card's own code", False, "node not found")
    else:
        import json
        r = subprocess.run([node, "-e", code], capture_output=True, text=True, timeout=30)
        try:
            names, line1, line5, none = json.loads(r.stdout)
        except ValueError:
            names, line1, line5, none = None, r.stderr[:400], "", ""
        ck("NN6 the card names every priced ($4,000+) player DraftKings does not list as out who has no projection, "
           "dearest first, and says no built lineup can hold him; a bench price, a man ruled out, a projected man and "
           "one whose game has started are never named, and with nobody to name it says nothing",
           names == ["Alexandre Sarr"] and "Alexandre Sarr" in line1 and "$5,000" in line1 and "by hand" in line1
           and "Bench Man" not in line1 and "and 1 more" in line5 and "E&lt;b>" in line5 and none == ""
           and "h += _ndUnmatchedLine(s.players, Date.now() / 1000);" in src, f"{names} {line1[:300]}")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
