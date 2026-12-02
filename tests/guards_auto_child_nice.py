"""Guards for two faults the 2026-12-02 NBA research found (research/reports/nba_research_2026_12.md).

1. Child processes niced themselves with a bare `import os; os.nice(10)`. Windows Python has no os.nice, so on
   the owner's PC the child died with AttributeError before it computed anything: the NBA and NHL deep figures
   (nba_deep_data / nhl_deep_data -- the `nba_deep` / `nhl_deep` shadow buckets logged on 6 of 34 days, and the
   NHL headline's 0.5 deep blend went missing whenever the PC built the board), two NBA Matchups children,
   soccer's child, the NBA/NHL season job and two baseball children. Every prelude now catches
   (AttributeError, OSError), as deep_cache.run_child's and matchups.py's always did.
2. team_backtest.season_games asked ESPN for 10-day DATE RANGES, which ESPN answers 400; each failure was
   swallowed, run() saw no games, and model_trust.refresh recorded no team weight after 2026-09-14. It now asks
   one scoreboard a MONTH, keeps the old window, and never keeps a partial season.

    python3 tests/guards_auto_child_nice.py      # exits 1 on any failed check
"""
import glob
import os
import re
import subprocess
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

GUARDED = 'import os\ntry:\n    os.nice(10)\nexcept (AttributeError, OSError):\n    pass\n'


def _sources():
    pats = [os.path.join(_ROOT, "*.py"), os.path.join(_ROOT, "research", "*.py")]
    return sorted(p for pat in pats for p in glob.glob(pat))


def run(ck):
    # 1a. no child prelude anywhere nices itself unguarded (the literal every one of the eight used)
    bare = [os.path.basename(p) for p in _sources() if 'import os; os.nice(' in open(p, errors="replace").read()]
    ck("NC1 no code string runs a bare `import os; os.nice(...)` -- Windows has no os.nice, and the PC's child "
       "died before computing anything", not bare, str(bare))

    # 1b. every inline os.nice call sits directly under a try:
    loose = []
    for p in _sources():
        lines = open(p, errors="replace").read().splitlines()
        for i, ln in enumerate(lines):
            if re.match(r"\s*os\.nice\(", ln):
                prev = next((x for x in reversed(lines[:i]) if x.strip()), "")
                if not prev.strip().startswith("try:"):
                    loose.append(f"{os.path.basename(p)}:{i + 1}")
    ck("NC2 every inline os.nice call is the first statement of a try: block", not loose, str(loose))

    # 1c. the guarded prelude really survives a Python without os.nice (as Windows is), and still nices on posix
    for name, src in (("nba_deep_data", "nba_deep_data.py"), ("nhl_deep_data", "nhl_deep_data.py")):
        text = open(os.path.join(_ROOT, src)).read()
        ck(f"NC3 {name}'s deep-figure child starts with the guarded prelude",
           '"' + GUARDED.replace("\n", "\\n") + '"' in text)
    code = "import os\ndel os.nice\n" + GUARDED.replace("import os\n", "", 1) + "print('ran')\n"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    ck("NC4 the prelude runs to its next line where os.nice does not exist (rc 0, 'ran')",
       r.returncode == 0 and r.stdout.strip() == "ran", r.stderr[-300:])
    old = "import os\ndel os.nice\nos.nice(10)\nprint('ran')\n"
    r0 = subprocess.run([sys.executable, "-c", old], capture_output=True, text=True, timeout=60)
    ck("NC5 ...where the old bare prelude died (the fault, reproduced)", r0.returncode != 0 and "ran" not in r0.stdout)

    # 2. team_backtest.season_games: one scoreboard a MONTH, the old window, no partial season kept
    import racing
    import team_backtest as T
    import errlog
    saved = (racing._get_json, errlog.note)
    urls, notes = [], []

    def fake(url, timeout=25):
        urls.append(url)
        m = re.search(r"dates=(\d+)", url)
        ym = m.group(1)
        if "-" in url.split("dates=")[1].split("&")[0]:
            raise RuntimeError("HTTP Error 400: Bad Request")       # ESPN's answer to a date range
        y, mo = int(ym[:4]), int(ym[4:6])
        ev = []
        for day in (1, 28, 30):
            if mo == 2 and day == 30:
                continue
            ev.append({"id": f"{ym}{day:02d}", "date": f"{y}-{mo:02d}-{day:02d}T23:00Z",
                       "competitions": [{"status": {"type": {"state": "post"}},
                                         "competitors": [{"homeAway": "home", "score": "101",
                                                          "team": {"abbreviation": "AAA"}},
                                                         {"homeAway": "away", "score": "99",
                                                          "team": {"abbreviation": "BBB"}}]}]})
        return {"events": ev}

    try:
        racing._get_json = fake
        errlog.note = lambda *a, **k: notes.append(a[0] if a else k.get("code"))
        racing._form_cache.pop(("btg_season", "nba", 2025), None)
        g = T.season_games("nba", 2025)
        months = [re.search(r"dates=(\d+)", u).group(1) for u in urls]
        ck("NC6 the NBA 2025 season is read one scoreboard a month, October 2024 to April 2025 (7 calls, "
           "`dates=YYYYMM`, never a range)",
           sorted(months) == ["202410", "202411", "202412", "202501", "202502", "202503", "202504"]
           and all("-" not in m for m in months), str(months))
        days = sorted(r["date"] for r in g)
        ck("NC7 the old window holds: games from the 1st of October to the 28th of April, the 30th of April "
           "dropped", days and days[0] == "2024-10-01" and days[-1] == "2025-04-28"
           and "2025-04-30" not in days and len(g) == 7 * 3 - 2, f"{len(g)} {days[:2]} {days[-2:]}")

        # one month fails -> no season, ledgered, and nothing kept in the 30-day cache
        urls.clear()
        racing._form_cache.pop(("btg_season", "nhl", 2025), None)

        def flaky(url, timeout=25):
            if "dates=202412" in url:
                raise RuntimeError("HTTP Error 503")
            return fake(url, timeout)
        racing._get_json = flaky
        g2 = T.season_games("nhl", 2025)
        ck("NC8 a month that fails gives no season at all (a partial one backtests another sample), is "
           "ledgered BTG-season, and is not held in racing's 30-day cache",
           g2 == [] and "BTG-season" in notes and ("btg_season", "nhl", 2025) not in racing._form_cache,
           f"{len(g2)} {notes}")
        racing._get_json = fake
        g3 = T.season_games("nhl", 2025)
        ck("NC9 ...so the next run asks again and gets the whole season", len(g3) == 7 * 3 - 2, str(len(g3)))
    finally:
        racing._get_json, errlog.note = saved
        for k in (("btg_season", "nba", 2025), ("btg_season", "nhl", 2025)):
            racing._form_cache.pop(k, None)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
