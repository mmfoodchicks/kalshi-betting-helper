"""Real outcomes for the frozen NFL prop logs: Sleeper's weekly box (one call a
week) and ESPN's scoreboard (one call a week), written as one compact file.

These are the two public sources the app itself grades NFL lines from
(pick6_ledger: Sleeper's week; nfl_props_log: ESPN's scoreboard). Fourteen
requests in all, two seconds apart; any 429 stops the run. The output,
outcomes_2026.json, is committed beside this script so nfl_drift.py runs
offline. Usage: python3 fetch_outcomes.py <out.json> [first_week last_week]
"""
import json
import re
import sys
import time
import unicodedata
import urllib.request

SEASON = 2026
SLEEPER = ("https://api.sleeper.com/stats/nfl/{season}/{week}?season_type=regular"
           "&position[]=QB&position[]=RB&position[]=WR&position[]=TE&order_by=pts_ppr")
ESPN = ("https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
        "?seasontype=2&week={week}&dates={season}")
KEEP = ("pass_yd", "rush_yd", "rec_yd", "rec", "rush_td", "rec_td", "st_td", "def_td",
        "fum_rec_td", "rush_att", "rec_tgt", "pass_att", "gp", "off_snp")


def norm(name):
    """kalshi_nfl._norm, copied (importing it pulls the app's fetch stack)."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", " ", s.lower())
    s = re.sub(r"[^a-z ]", " ", s)
    return " ".join(s.split())


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "research-client"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode())


def main(out, w0=7, w1=13):
    res = {"season": SEASON, "source": "api.sleeper.com stats + site.api.espn.com scoreboard",
           "fetched_ts": int(time.time()), "weeks": {}}
    for wk in range(w0, w1 + 1):
        rows = get(SLEEPER.format(season=SEASON, week=wk))
        time.sleep(2)
        players = {}
        for r in rows:
            pl, st = r.get("player") or {}, r.get("stats") or {}
            nm = norm("%s %s" % (pl.get("first_name", ""), pl.get("last_name", "")))
            if not nm or not st:
                continue
            rec = {k: st[k] for k in KEEP if st.get(k) is not None}
            rec["team"] = r.get("team") or pl.get("team")
            rec["pos"] = pl.get("position")
            # two players can share a normalised name: keep both, the reader matches the team
            players.setdefault(nm, []).append(rec)
        sb = get(ESPN.format(season=SEASON, week=wk))
        time.sleep(2)
        games = {}
        for e in sb.get("events") or []:
            c = (e.get("competitions") or [{}])[0]
            side = {x.get("homeAway"): x for x in c.get("competitors") or []}
            if "home" not in side or "away" not in side:
                continue
            games[str(e.get("id"))] = {
                "home": (side["home"].get("team") or {}).get("abbreviation"),
                "away": (side["away"].get("team") or {}).get("abbreviation"),
                "hs": int(side["home"].get("score") or 0), "as": int(side["away"].get("score") or 0),
                "state": ((c.get("status") or {}).get("type") or {}).get("state"),
                "date": e.get("date")}
        res["weeks"]["%02d" % wk] = {"players": players, "games": games}
        print("week", wk, len(players), "players", len(games), "games",
              sum(1 for g in games.values() if g["state"] == "post"), "final")
    with open(out, "w") as fh:
        json.dump(res, fh, separators=(",", ":"), sort_keys=True)


if __name__ == "__main__":
    a = sys.argv
    main(a[1], *(int(x) for x in a[2:4]))
