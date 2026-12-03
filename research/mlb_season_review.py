"""How close was the MLB deep season simulator to the real 2026 season? (2026-12-03)

The owner: "reopen the MLB tab BUT ONLY for data. I want to see how close the deep simulator was with the
actual season." This script SIMULATES NOTHING. It reads two finished records and compares them:

  * the nightly deep-run snapshots banked on the data branch (`origin/sim-history:history/mlb/<date>.json`,
    written by `deep_history.snapshot`): per team, `wins` / `losses` are the standings the run started from,
    `mean_wins` is the mean FINAL regular-season win total over the run's `n` seasons (wins_sum / n, one
    decimal), and `div` / `playoffs` / `pennant` / `ws` are PERCENT (100 x count / n, two decimals);
    `n_games_left` is the number of unplayed games the run played out;
  * MLB's public statsapi for the final standings and the postseason series.

What a reader must know before quoting a figure from the output:

  * The snapshots start 2026-07-31. This cannot judge a preseason or first-half projection: by July 31 the
    average club had played ~109 of 162 games, so most of every final win total was already banked.
  * `season_sim._remaining_games` (the schedule the deep run plays out) takes every not-yet-Final game through
    October 5 WHATEVER ITS TYPE. From 2026-09-26 the scheduled Wild Card games were therefore played as if they
    were regular-season games (n_games_left exceeds the regular-season games really left), and from 09-28, with
    the regular season over, "mean_wins" is final wins plus simulated postseason games. Those nights are kept in
    the file, marked `phase` "mixed" / "after", and are in NO summary figure. The run also never read a
    postseason result: on 10-05 it still gave the Red Sox a pennant chance five days after they were out.
  * One season, thirty clubs, and the same thirty clubs every night: 55 nights are not 55 independent tests.

Baselines (stated because a model error means nothing alone):
  * wins, "pace": wins + games left x the club's own winning percentage so far (the naive extrapolation);
  * wins, "coin": wins + games left x 0.5 (every club plays .500 from here: the regression-to-the-mean
    baseline, usually the harder one to beat late in a season);
  * probabilities, "base": the format's own rate for every club (12, 6, 2, 1 of 30) -- known before a game is
    played, so it is a fair floor, and an easy one by August;
  * playoffs and division, "standings": 100% to the clubs holding the spots in that night's standings, 0% to
    the rest (winning percentage, ties by wins, then team id). Brier only: its log loss is infinite on a miss.

Log loss clips each probability to [0.5 / n, 1 - 0.5 / n]: a 0-of-4,000 count is not a proven zero.

    python3 research/mlb_season_review.py            # snapshots from git, finals from statsapi (one fetch each)
    python3 research/mlb_season_review.py --offline  # finals reused from the committed JSON
"""
import datetime
import json
import math
import os
import subprocess
import sys
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT = os.path.join(ROOT, "research", "data", "mlb_2026_review.json")
SEASON = 2026
BRANCH = "origin/sim-history"
DIR = "history/mlb"
COLS = ["wins", "losses", "mean_wins", "playoffs", "div", "pennant", "ws"]
MARKETS = ["playoffs", "div", "pennant", "ws"]
GAMES = 162
# Upper edges of the calibration buckets, in percent. 0 and 100 stand alone: "never" and "always" over 4,000
# seasons are the claims worth checking by themselves.
BUCKETS = [(0, 0), (0, 5), (5, 25), (25, 50), (50, 75), (75, 95), (95, 100), (100, 100)]
_UA = "Mozilla/5.0 (compatible; research-script)"   # generic: no project, no contact
_STATS = "https://statsapi.mlb.com/api/v1"
_ROUNDS = {"F": "Wild Card", "D": "Division Series", "L": "League Championship", "W": "World Series"}
_ORDER = ["F", "D", "L", "W"]


# ----------------------------------------------------------------- inputs ---

def _git(*args):
    return subprocess.run(["git", "-C", ROOT] + list(args), capture_output=True, text=True, check=True).stdout


def read_snapshots():
    """Every banked nightly record, oldest first (bundle.json is the same days in one file)."""
    names = [n for n in _git("ls-tree", "--name-only", BRANCH, DIR + "/").split()
             if n.endswith(".json") and not n.endswith("bundle.json")]
    return [json.loads(_git("show", f"{BRANCH}:{n}")) for n in sorted(names)]


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_finals():
    """Final standings and the postseason, from statsapi (two requests)."""
    st = _get(f"{_STATS}/standings?leagueId=103,104&season={SEASON}&standingsTypes=regularSeason")
    ps = _get(f"{_STATS}/schedule/postseason/series?season={SEASON}&sportId=1")
    teams = {}
    for rec in st["records"]:
        for t in rec["teamRecords"]:
            # divisionRank, not `divisionChamp`: statsapi flags the 2026 Phillies divisionChamp=true at
            # division rank 2, six games behind Atlanta.
            teams[str(t["team"]["id"])] = {
                "full": t["team"].get("name"), "league": rec["league"]["id"], "division": rec["division"]["id"],
                "final_w": t["wins"], "final_l": t["losses"], "div": str(t.get("divisionRank")) == "1",
                "playoffs": False, "pennant": False, "ws": False, "exit": "missed the playoffs"}
    series = []
    for s in ps.get("series", []):
        done = [g for g in s.get("games", []) if (g.get("status") or {}).get("abstractGameState") == "Final"]
        if not done:
            continue
        typ = done[0].get("gameType")
        if typ not in _ROUNDS:
            continue
        won = {}
        for g in done:
            for side in ("home", "away"):
                tid = str(g["teams"][side]["team"]["id"])
                won[tid] = won.get(tid, 0) + (1 if g["teams"][side].get("isWinner") else 0)
        (wa, wn), (lb, ln) = sorted(won.items(), key=lambda kv: -kv[1])
        series.append({"round": typ, "round_name": _ROUNDS[typ], "winner": wa, "loser": lb,
                       "games": f"{wn}-{ln}", "ended": max(g["officialDate"] for g in done)})
    series.sort(key=lambda s: (_ORDER.index(s["round"]), s["ended"]))
    for s in series:
        for tid in (s["winner"], s["loser"]):
            teams[tid]["playoffs"] = True
        teams[s["loser"]]["exit"] = f"lost the {s['round_name']}"
        if s["round"] == "L":
            teams[s["winner"]]["pennant"] = True
        if s["round"] == "W":
            teams[s["winner"]]["ws"] = True
            teams[s["winner"]]["exit"] = "won the World Series"
    return teams, series


# ---------------------------------------------------------------- scoring ---

def games_gap(snap, teams):
    """Games the run played minus the regular-season games really left that night. Every club was scheduled
    for 162 (the one game never played -- Yankees at Orioles, both finished at 161 -- was still on the
    schedule), so the games left are (30 x 162 - games played) / 2. Positive: postseason games played as
    regular ones. Negative: games missing -- one Final on the schedule but not yet in the standings the run
    read is counted on neither side (eleven August nights, 1 to 5 games, so the projected wins of all thirty
    clubs add up to 2,425-2,429 instead of 2,430)."""
    gp = sum(r[0] + r[1] for r in snap["rows"].values())
    return int(round((snap.get("n_games_left") or 0) - (len(teams) * GAMES - gp) / 2.0))


def phase(snap, teams):
    """in_season: a regular-season night whose run played no postseason game (it may be a few games short).
    mixed: regular-season games left AND postseason games played as regular ones (module docstring).
    after: the regular season was over when the run started."""
    gp = sum(r[0] + r[1] for r in snap["rows"].values())
    if gp >= sum(t["final_w"] + t["final_l"] for t in teams.values()):
        return "after"
    return "mixed" if games_gap(snap, teams) > 0 else "in_season"


def _standings_baseline(rows, teams):
    """Who holds each spot in that night's standings: (playoff ids, division-leader ids)."""
    def key(tid):
        w, lo = rows[tid][0], rows[tid][1]
        return (-(w / (w + lo) if w + lo else 0.0), -w, int(tid))
    leaders, playoff = set(), set()
    for lg in sorted({t["league"] for t in teams.values()}):
        ids = [t for t in rows if teams[t]["league"] == lg]
        lead = []
        for dv in sorted({teams[t]["division"] for t in ids}):
            lead.append(sorted([t for t in ids if teams[t]["division"] == dv], key=key)[0])
        leaders.update(lead)
        playoff.update(lead)
        playoff.update(sorted([t for t in ids if t not in lead], key=key)[:3])
    return playoff, leaders


def _err(vals):
    n = len(vals)
    return {"mae": round(sum(abs(v) for v in vals) / n, 3),
            "rmse": round(math.sqrt(sum(v * v for v in vals) / n), 3),
            "bias": round(sum(vals) / n, 3)}


def score(snap, teams):
    """One night's summary, from its rows alone. Errors are projection minus actual, in wins."""
    rows, n = snap["rows"], snap.get("n") or 1
    eps = 0.5 / n
    sim, pace, coin = [], [], []
    for tid, r in rows.items():
        w, lo, mean = r[0], r[1], r[2]
        gp, actual = w + lo, teams[tid]["final_w"]
        left = GAMES - gp
        sim.append(mean - actual)
        pace.append(w + left * (w / gp if gp else 0.5) - actual)
        coin.append(w + left * 0.5 - actual)
    out = {"wins": {"sim": _err(sim), "pace": _err(pace), "coin": _err(coin)}, "probs": {}}
    stand = dict(zip(("playoffs", "div"), _standings_baseline(rows, teams)))
    k = len(rows)
    for m in MARKETS:
        col = COLS.index(m)
        ys = {tid: 1.0 if teams[tid][m] else 0.0 for tid in rows}
        base = sum(ys.values()) / k
        br = ll = bb = bl = sb = 0.0
        for tid, r in rows.items():
            p, y = r[col] / 100.0, ys[tid]
            pc = min(1.0 - eps, max(eps, p))
            br += (p - y) ** 2
            ll -= math.log(pc if y else 1.0 - pc)
            bb += (base - y) ** 2
            bl -= math.log(base if y else 1.0 - base)
            if m in stand:
                sb += ((1.0 if tid in stand[m] else 0.0) - y) ** 2
        d = {"brier": round(br / k, 5), "logloss": round(ll / k, 5),
             "base_rate": round(base, 5), "base_brier": round(bb / k, 5), "base_logloss": round(bl / k, 5)}
        if m in stand:
            d["standings_brier"] = round(sb / k, 5)
        out["probs"][m] = d
    return out


def calibration(snaps, teams, market="playoffs"):
    """Pooled over the in-season nights: per bucket, how many team-nights, the mean figure and how often it
    happened. The same thirty clubs every night -- read the counts as team-NIGHTS, not as independent trials."""
    col = COLS.index(market)
    out = []
    for lo, hi in BUCKETS:
        ps, hits = [], 0
        for s in snaps:
            for tid, r in s["rows"].items():
                p = r[col]
                inb = (p == lo) if lo == hi else (lo < p <= hi and p != 100) if hi == 100 else (lo < p <= hi)
                if inb:
                    ps.append(p)
                    hits += 1 if teams[tid][market] else 0
        teams_in = len({tid for s in snaps for tid, r in s["rows"].items()
                        if ((r[col] == lo) if lo == hi else (lo < r[col] <= hi and r[col] != 100) if hi == 100
                            else (lo < r[col] <= hi))})
        out.append({"lo": lo, "hi": hi, "n": len(ps), "clubs": teams_in,
                    "mean_pct": round(sum(ps) / len(ps), 2) if ps else None,
                    "hit_pct": round(100.0 * hits / len(ps), 2) if ps else None})
    return out


def checkpoints(dates):
    """The first in-season night, then the first night on or after each seventh day, then the last."""
    if not dates:
        return []
    out, d0 = [dates[0]], datetime.date.fromisoformat(dates[0])
    step = 7
    for d in dates[1:]:
        if (datetime.date.fromisoformat(d) - d0).days >= step:
            out.append(d)
            step += 7
    if dates[-1] not in out:
        out.append(dates[-1])
    return out


def build(raw, teams, series):
    names = {}
    snaps = []
    for rec in raw:
        rows = {}
        for tid, t in rec["teams"].items():
            names[str(tid)] = t.get("name")
            rows[str(tid)] = [t.get(c) for c in COLS]
        snaps.append({"date": rec["date"], "generated_at": int(rec.get("generated_at") or 0), "n": rec.get("n"),
                      "n_games_left": rec.get("n_games_left"), "rows": rows})
    for tid, t in teams.items():
        t["name"] = names.get(tid) or t.get("full")
    for s in snaps:
        s["phase"] = phase(s, teams)
        s["games_gap"] = games_gap(s, teams)
        s["metrics"] = score(s, teams)
        # A run's projected wins must add up to the games there are: a sanity figure a reader can check.
        s["sum_mean_wins"] = round(sum(r[2] for r in s["rows"].values()), 1)
    live = [s for s in snaps if s["phase"] == "in_season"]
    cps = checkpoints([s["date"] for s in live])
    by = {s["date"]: s for s in snaps}

    def head(d):
        w = by[d]["metrics"]["wins"]
        gp = sum(r[0] + r[1] for r in by[d]["rows"].values())
        return {"date": d, "games_played_avg": round(gp / len(teams), 1),
                "sim_mae": w["sim"]["mae"], "pace_mae": w["pace"]["mae"], "coin_mae": w["coin"]["mae"],
                "sim_rmse": w["sim"]["rmse"], "sim_bias": w["sim"]["bias"]}

    def nearest(target):
        ds = [s["date"] for s in live if s["date"] >= target]
        return ds[0] if ds else None

    champ = next((tid for tid, t in teams.items() if t["ws"]), None)
    track = []
    for s in snaps:
        ws = COLS.index("ws")
        order = sorted(s["rows"], key=lambda t: (-s["rows"][t][ws], int(t)))
        track.append({"date": s["date"], "phase": s["phase"],
                      "ws": s["rows"][champ][ws] if champ else None,
                      "rank": order.index(champ) + 1 if champ else None,
                      "favourite": order[0], "favourite_ws": s["rows"][order[0]][ws]})
    n_live = len(live)
    beats = {k: sum(1 for s in live if s["metrics"]["wins"]["sim"]["mae"] < s["metrics"]["wins"][k]["mae"])
             for k in ("pace", "coin")}
    pooled = {}
    for m in MARKETS:
        ps = [s["metrics"]["probs"][m] for s in live]
        pooled[m] = {k: round(sum(p[k] for p in ps) / n_live, 5) for k in ps[0]}
        pooled[m]["nights_beating_base_brier"] = sum(1 for p in ps if p["brier"] < p["base_brier"])
        if "standings_brier" in ps[0]:
            pooled[m]["nights_beating_standings_brier"] = sum(1 for p in ps if p["brier"] < p["standings_brier"])
    return {
        "season": SEASON,
        "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {"snapshots": f"{BRANCH}:{DIR}/<date>.json (deep_history.snapshot)",
                   "finals": "statsapi.mlb.com standings (regularSeason) and schedule/postseason/series, season 2026",
                   "simulated_here": False},
        "cols": COLS,
        "units": {"mean_wins": "mean final regular-season wins over the run's n seasons",
                  "playoffs/div/pennant/ws": "percent of the run's n seasons",
                  "error": "projection minus actual, in wins", "logloss_clip": "0.5 / n"},
        "teams": teams,
        "postseason": series,
        "snapshots": snaps,
        "checkpoints": cps,
        "sample": {"clubs": len(teams), "seasons": 1, "nights": len(snaps), "nights_in_season": n_live,
                   "first": snaps[0]["date"], "last_in_season": live[-1]["date"], "last": snaps[-1]["date"],
                   "nights_short": {s["date"]: -s["games_gap"] for s in live if s["games_gap"] < 0},
                   "nights_mixed": [s["date"] for s in snaps if s["phase"] == "mixed"],
                   "nights_after": [s["date"] for s in snaps if s["phase"] == "after"]},
        "headline": {"first": head(live[0]["date"]), "sep1": head(nearest(f"{SEASON}-09-01")),
                     "last": head(live[-1]["date"]),
                     "nights_sim_beats_pace": beats["pace"], "nights_sim_beats_coin": beats["coin"],
                     "nights": n_live},
        "probs_pooled": pooled,
        "calibration": {"market": "playoffs", "buckets": calibration(live, teams),
                        "note": "team-nights pooled over the in-season nights; the same 30 clubs every night"},
        "champion": {"id": champ, "name": teams[champ]["name"] if champ else None, "track": track},
        "kalshi": {"available": False,
                   "why": "No Kalshi futures price was ever stored beside these runs: the snapshots carry the "
                          "simulator's figures only, and the prediction log has no MLB futures bucket (its MLB "
                          "buckets are game and prop markets). So this review cannot say whether the simulator "
                          "beat the market."},
        "notes": [
            "The snapshots start July 31: this cannot judge the preseason or first-half projection.",
            "One season and thirty clubs. Every night scores the same thirty clubs, so the nights are not "
            "independent tests and no figure here carries a meaningful error bar.",
            "From Sep 26 the runs played scheduled Wild Card games as regular-season games, and from Sep 28 the "
            "regular season was over; those nights are shown but are in no summary figure.",
            "The runs never read a postseason result, so the title odds after Sep 28 are not a live forecast.",
            "On eleven August nights the run was 1 to 5 games short (a game already final on the schedule but not "
            "yet in the standings it read was counted on neither side); those nights are kept and listed.",
            "Yankees and Orioles finished at 161 games (one game never played); every run assumed 162.",
        ],
    }


def main(argv):
    raw = read_snapshots()
    if "--offline" in argv:
        old = json.load(open(OUT))
        teams, series = old["teams"], old["postseason"]
    else:
        teams, series = fetch_finals()
    out = build(raw, teams, series)
    with open(OUT, "w") as f:
        json.dump(out, f, separators=(",", ":"), sort_keys=True)
        f.write("\n")
    h = out["headline"]
    print(f"{OUT}: {os.path.getsize(OUT):,} bytes, {out['sample']['nights_in_season']} in-season nights")
    for k in ("first", "sep1", "last"):
        print(k, h[k])
    print("beats pace", h["nights_sim_beats_pace"], "coin", h["nights_sim_beats_coin"], "of", h["nights"])
    for m, p in out["probs_pooled"].items():
        print(m, p)
    for b in out["calibration"]["buckets"]:
        print(b)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
