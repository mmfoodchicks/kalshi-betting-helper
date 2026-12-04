"""Guards for the NBA name key (2026-12-04; section NN).

On the 12-04 two-game slate DraftKings listed "PJ Washington" ($5,000, a starter) and ESPN "P.J. Washington":
nba_projection._norm turned the periods into spaces, "p j washington" against "pj washington", so the join every NBA
screen makes between the DraftKings pool and the board found nothing -- no projection, no injury read ("status
unknown, no read time") -- and the NBA DFS optimizer never considered him. The key now joins a run of single
letters (initials); every name without one keys exactly as before.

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


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
