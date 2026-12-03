"""Guards for the MLB season review (2026-12-03). The owner: "reopen the MLB tab BUT ONLY for data. I want to see
how close the deep simulator was with the actual season ... But don't let the simulations continue for mlb."

The review is one committed file (research/data/mlb_2026_review.json, built by research/mlb_season_review.py from
the nightly snapshots on the data branch and MLB's final standings), read by mlb_review.py, served by
GET /api/mlb/review and drawn by static/mlbreview.js. Two things can go wrong and each has checks here: a figure
that is not what its label says, and a "read-only" page that starts a simulation.

    MR1  the file is committed, small (< 300 KB), and says what its sample is (30 clubs, one season, from July 31)
    MR2  the writer still stores what the review reads the columns as: percent for the four chances, mean final wins
         (deep_history.snapshot) -- a guard on the DEFINITION, not only on the number
    MR3  the finals are a real season: 12 playoff clubs, one division winner a division, one pennant a league, one
         champion, wins == losses league-wide, and every postseason series consistent with them
    MR4  every night's rows are a full simulation: 30 clubs, chances in 0-100 summing to 1,200 / 600 / 200 / 100
    MR5  every summary figure recomputed here, independently, from the file's own rows: wins MAE / RMSE / bias for
         the simulator and both baselines, Brier, log loss, both probability baselines, the pooled figures, the
         headline, the calibration buckets, the checkpoints and the champion's track
    MR6  nights that played postseason games as regular-season ones ("mixed") or came after the season ("after") are
         in no summary figure, and the phase is what the rows say it is
    MR7  nothing simulates: mlb_review.py imports only json / os / errlog, and neither it, the route nor the page's
         script names a simulator, a slate / parlay / futures route, a build or a queue; the script makes ONE request
    MR8  the route serves the file with the pause note and the other readable records, and leaves the cached file alone
    MR9  the page escapes what it prints (a club named with markup is shown as text), prints moments in Mountain
         time, and never prints "-0.0"

    python3 tests/guards_auto_mlb_review.py      # exits 1 on any failed check
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_JSON = os.path.join(_ROOT, "research", "data", "mlb_2026_review.json")
_MK = (("playoffs", 3, 12), ("div", 4, 6), ("pennant", 5, 2), ("ws", 6, 1))
# Anything that would mean "this page can start MLB work". Matched against the source with comments and
# docstrings stripped, so the files may SAY what they do not do.
_FORBID = ("deep_season", "deep_sim", "deep_data", "season_sim", "mlb_sim", "deep_cache", "boardshare", "presets",
           "pc_worker", "simulate", "run_child", "subprocess", "threading", "urllib", "requests", "_get(",
           "/api/baseball/today", "/api/baseball/parlay", "/api/baseball/sgp", "/api/baseball/mixed",
           "/api/baseball/season", "futures/deep", "/api/baseball/futures\"", "/api/simulate", "method: \"POST\"",
           "methods=[\"POST\"]")


def _strip_py(src):
    src = re.sub(r'"""[\s\S]*?"""', '""', src)
    return "\n".join(ln.split("#", 1)[0] if not re.search(r"""["'].*#""", ln) else ln for ln in src.splitlines())


def _strip_js(src):
    return "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("//"))


def _near(a, b, tol):
    return a is not None and b is not None and abs(a - b) <= tol


def _score(rows, teams, n):
    """This file's own arithmetic, written apart from the research script's on purpose."""
    out = {"wins": {}, "probs": {}}
    errs = {"sim": [], "pace": [], "coin": []}
    for tid in rows:
        w, lo, mean = rows[tid][0], rows[tid][1], rows[tid][2]
        act, gp = teams[tid]["final_w"], w + lo
        errs["sim"].append(mean - act)
        errs["pace"].append(w + (162 - gp) * w / gp - act)
        errs["coin"].append(w + (162 - gp) / 2.0 - act)
    for k, v in errs.items():
        out["wins"][k] = {"mae": sum(map(abs, v)) / 30, "rmse": math.sqrt(sum(x * x for x in v) / 30), "bias": sum(v) / 30}
    pct = lambda t: rows[t][0] / float(rows[t][0] + rows[t][1])                        # noqa: E731
    order = lambda ids: sorted(ids, key=lambda t: (-pct(t), -rows[t][0], int(t)))      # noqa: E731
    lead, post = set(), set()
    for lg in {t["league"] for t in teams.values()}:
        ids = [t for t in rows if teams[t]["league"] == lg]
        mine = {order([t for t in ids if teams[t]["division"] == dv])[0] for dv in {teams[t]["division"] for t in ids}}
        lead |= mine
        post |= mine | set(order([t for t in ids if t not in mine])[:3])
    for m, col, k in _MK:
        base, eps = k / 30.0, 0.5 / n
        br = ll = bb = bl = sb = 0.0
        for tid in rows:
            p, y = rows[tid][col] / 100.0, 1.0 if teams[tid][m] else 0.0
            pc = min(1 - eps, max(eps, p))
            br += (p - y) ** 2
            ll -= math.log(pc) if y else math.log(1 - pc)
            bb += (base - y) ** 2
            bl -= math.log(base) if y else math.log(1 - base)
            sb += ((1.0 if tid in (post if m == "playoffs" else lead) else 0.0) - y) ** 2
        out["probs"][m] = {"brier": br / 30, "logloss": ll / 30, "base_brier": bb / 30, "base_logloss": bl / 30,
                           "base_rate": base}
        if m in ("playoffs", "div"):
            out["probs"][m]["standings_brier"] = sb / 30
    return out


def _in_bucket(p, lo, hi):
    if lo == hi:
        return p == lo
    return lo < p <= hi and not (hi == 100 and p == 100)


def run(ck):
    # ==== MR1 ==========================================================================================================
    size = os.path.getsize(_JSON) if os.path.exists(_JSON) else -1
    tracked = subprocess.run(["git", "-C", _ROOT, "ls-files", "--error-unmatch", "research/data/mlb_2026_review.json"],
                             capture_output=True).returncode == 0
    d = json.load(open(_JSON)) if size > 0 else {}
    s, teams, snaps = d.get("sample") or {}, d.get("teams") or {}, d.get("snapshots") or []
    notes = " ".join(d.get("notes") or [])
    ck("MR1 the review file is committed, under 300 KB, and states its sample: 30 clubs, one season, snapshots from "
       "July 31 only (so not the preseason projection), no market comparison, nothing simulated to build it",
       tracked and 0 < size < 300_000 and s.get("clubs") == 30 and s.get("seasons") == 1
       and s.get("first") == "2026-07-31" and "cannot judge the preseason" in notes and "not" in notes
       and "independent" in notes and d.get("kalshi", {}).get("available") is False
       and d.get("source", {}).get("simulated_here") is False
       and d.get("cols") == ["wins", "losses", "mean_wins", "playoffs", "div", "pennant", "ws"],
       f"tracked={tracked} size={size} sample={s}")

    # ==== MR2 ==========================================================================================================
    dh = open(os.path.join(_ROOT, "deep_history.py")).read()
    snap_src = dh[dh.index("def snapshot("):dh.index("# ----", dh.index("def snapshot("))]
    ck("MR2 the writer still stores the columns as the review reads them: each chance is 100 x count / n (percent), "
       "mean_wins is wins_sum / n, wins and losses are the standings the run started from",
       all(f'"{k}": round(100.0 * agg["{a}"].get(tid, 0) / n, 2)' in snap_src
           for k, a in (("ws", "ws"), ("pennant", "pennant"), ("playoffs", "playoffs"), ("div", "division")))
       and '"mean_wins": round(agg["wins_sum"].get(tid, 0) / n, 1)' in snap_src
       and '"wins": m.get("wins"), "losses": m.get("losses")' in snap_src
       and "percent" in json.dumps(d.get("units") or {}), snap_src[:200])

    # ==== MR3 ==========================================================================================================
    tv = list(teams.values())
    divs = {}
    for t in tv:
        divs.setdefault(t["division"], []).append(t)
    ser = d.get("postseason") or []
    in_ser = {x for z in ser for x in (z["winner"], z["loser"])}
    champ = [k for k, t in teams.items() if t["ws"]]
    ok_ser = (sorted(z["round"] for z in ser) == sorted("FFFFDDDDLLW")
              and in_ser == {k for k, t in teams.items() if t["playoffs"]}
              and {z["winner"] for z in ser if z["round"] == "L"} == {k for k, t in teams.items() if t["pennant"]}
              and [z["winner"] for z in ser if z["round"] == "W"] == champ
              and all(int(z["games"].split("-")[0]) > int(z["games"].split("-")[1]) for z in ser))
    ck("MR3 the finals are a whole season: 30 clubs, 12 in the playoffs, exactly one division winner a division (the "
       "club with its most wins), one pennant a league, one champion who also won a pennant, league-wide wins == "
       "losses, and the eleven postseason series name the same clubs",
       len(tv) == 30 and sum(t["playoffs"] for t in tv) == 12 and len(divs) == 6
       and all(sum(t["div"] for t in g) == 1 and max(g, key=lambda t: t["final_w"])["div"] for g in divs.values())
       and sorted(t["league"] for t in tv if t["pennant"]) == [103, 104] and len(champ) == 1
       and teams[champ[0]]["pennant"] and sum(t["final_w"] for t in tv) == sum(t["final_l"] for t in tv)
       and all(t["playoffs"] for t in tv if t["div"] or t["pennant"]) and ok_ser,
       f"playoffs={sum(t['playoffs'] for t in tv)} champ={champ} series={len(ser)} ok_ser={ok_ser}")

    # ==== MR4 ==========================================================================================================
    bad = []
    for sn in snaps:
        r = sn["rows"]
        sums = [sum(v[c] for v in r.values()) for _, c, _ in _MK]
        if (set(r) != set(teams) or any(not 0 <= v[c] <= 100 for v in r.values() for c in (3, 4, 5, 6))
                or any(abs(sm - 100 * k) > 0.5 for sm, (_, _, k) in zip(sums, _MK))
                or any(v[2] < v[0] - 0.05 for v in r.values()) or sn["n"] != 4000):
            bad.append((sn["date"], sums))
    ck("MR4 every night holds a whole run: the same 30 clubs, 4,000 seasons, chances in 0-100 that add up to 12 "
       "playoff clubs, 6 division winners, 2 pennants and 1 title, and no club projected under the wins it had",
       len(snaps) >= 60 and not bad, f"nights={len(snaps)} bad={bad[:3]}")

    # ==== MR5 ==========================================================================================================
    miss = []
    mine = {}
    for sn in snaps:
        mine[sn["date"]] = m = _score(sn["rows"], teams, sn["n"])
        for k in ("sim", "pace", "coin"):
            for f in ("mae", "rmse", "bias"):
                if not _near(sn["metrics"]["wins"][k][f], m["wins"][k][f], 6e-4):
                    miss.append((sn["date"], k, f))
        for mk, _, _ in _MK:
            for f, v in m["probs"][mk].items():
                if not _near(sn["metrics"]["probs"][mk].get(f), v, 6e-6):
                    miss.append((sn["date"], mk, f))
            if set(sn["metrics"]["probs"][mk]) != set(m["probs"][mk]):
                miss.append((sn["date"], mk, "keys"))
    ck("MR5a every night's wins MAE / RMSE / bias (simulator, win pace, .500) and every chance's Brier, log loss and "
       "baselines equal this file's own recomputation from the night's rows", not miss, str(miss[:5]))

    live = [sn for sn in snaps if sn["phase"] == "in_season"]
    h, pooled = d.get("headline") or {}, d.get("probs_pooled") or {}
    by = {sn["date"]: sn for sn in snaps}

    def head_ok(k, date):
        c = h.get(k) or {}
        w = mine[date]["wins"]
        gp = sum(v[0] + v[1] for v in by[date]["rows"].values()) / 30.0
        return (c.get("date") == date and _near(c.get("sim_mae"), w["sim"]["mae"], 6e-4)
                and _near(c.get("pace_mae"), w["pace"]["mae"], 6e-4) and _near(c.get("coin_mae"), w["coin"]["mae"], 6e-4)
                and _near(c.get("sim_rmse"), w["sim"]["rmse"], 6e-4) and _near(c.get("games_played_avg"), gp, 0.051))
    sep1 = next(sn["date"] for sn in live if sn["date"] >= "2026-09-01")
    pool_ok = all(
        _near(pooled[mk][f], sum(mine[sn["date"]]["probs"][mk][f] for sn in live) / len(live), 6e-6)
        for mk, _, _ in _MK for f in mine[live[0]["date"]]["probs"][mk]) and all(
        pooled[mk]["nights_beating_base_brier"] == sum(
            1 for sn in live if sn["metrics"]["probs"][mk]["brier"] < sn["metrics"]["probs"][mk]["base_brier"])
        for mk, _, _ in _MK)
    ck("MR5b the headline is the first, the first-on-or-after-Sep-1 and the last regular-season night's own figures; "
       "the nights-closer-than counts and the pooled chance scores are the regular-season nights', nothing else's",
       head_ok("first", live[0]["date"]) and head_ok("sep1", sep1) and head_ok("last", live[-1]["date"])
       and h.get("nights") == len(live) == s.get("nights_in_season")
       and h.get("nights_sim_beats_pace") == sum(1 for sn in live if sn["metrics"]["wins"]["sim"]["mae"]
                                                 < sn["metrics"]["wins"]["pace"]["mae"])
       and h.get("nights_sim_beats_coin") == sum(1 for sn in live if sn["metrics"]["wins"]["sim"]["mae"]
                                                 < sn["metrics"]["wins"]["coin"]["mae"]) and pool_ok,
       f"headline={h} pool_ok={pool_ok}")

    cal_bad = []
    for b in (d.get("calibration") or {}).get("buckets") or []:
        ps = [(v[3], teams[t]["playoffs"], t) for sn in live for t, v in sn["rows"].items() if _in_bucket(v[3], b["lo"], b["hi"])]
        if (b["n"] != len(ps) or b["clubs"] != len({x[2] for x in ps})
                or (ps and (not _near(b["mean_pct"], sum(x[0] for x in ps) / len(ps), 0.006)
                            or not _near(b["hit_pct"], 100.0 * sum(x[1] for x in ps) / len(ps), 0.006)))):
            cal_bad.append(b)
    n_cal = sum(b["n"] for b in d["calibration"]["buckets"])
    tr = (d.get("champion") or {}).get("track") or []
    tr_ok = len(tr) == len(snaps) and all(
        x["ws"] == by[x["date"]]["rows"][champ[0]][6] and x["phase"] == by[x["date"]]["phase"]
        and x["favourite_ws"] == max(v[6] for v in by[x["date"]]["rows"].values())
        and x["rank"] == 1 + sum(1 for t, v in by[x["date"]]["rows"].items()
                                 if (-v[6], int(t)) < (-x["ws"], int(champ[0]))) for x in tr)
    cps = d.get("checkpoints") or []
    ck("MR5c the calibration buckets partition every club-night of the regular-season nights (counts, clubs, average "
       "figure, hit rate recomputed); the champion's track is his own column and rank each night; the checkpoints "
       "are regular-season nights, first and last included, at least a week apart until the last",
       not cal_bad and n_cal == 30 * len(live) and tr_ok and d["champion"]["id"] == champ[0]
       and cps and cps[0] == live[0]["date"] and cps[-1] == live[-1]["date"]
       and all(c in {sn["date"] for sn in live} for c in cps) and cps == sorted(set(cps))
       and all(b > a for a, b in zip(cps, cps[1:])), f"cal_bad={cal_bad[:2]} n_cal={n_cal} tr_ok={tr_ok} cps={cps}")

    # ==== MR6 ==========================================================================================================
    final_gp = sum(t["final_w"] + t["final_l"] for t in tv)
    ph_bad = []
    for sn in snaps:
        gp = sum(v[0] + v[1] for v in sn["rows"].values())
        gap = int(round(sn["n_games_left"] - (30 * 162 - gp) / 2.0))
        want = "after" if gp >= final_gp else ("mixed" if gap > 0 else "in_season")
        if sn["phase"] != want or sn["games_gap"] != gap:
            ph_bad.append((sn["date"], sn["phase"], want, gap))
    after = [sn for sn in snaps if sn["phase"] == "after"]
    ck("MR6 a night is scored only while regular-season games were left and the run played no postseason game: the "
       "phase is what the rows say (games played against the final total, games the run played against the games "
       "really left); the nights after the season project MORE wins than there were, which is why they are out; the "
       "short nights are listed",
       not ph_bad and after and s.get("nights_after") == [sn["date"] for sn in after]
       and s.get("nights_mixed") == [sn["date"] for sn in snaps if sn["phase"] == "mixed"]
       and all(sn["sum_mean_wins"] > sum(t["final_w"] for t in tv) + 0.5 for sn in after)
       and s.get("last_in_season") == live[-1]["date"] < min(s["nights_mixed"] + s["nights_after"])
       and s.get("nights_short") == {sn["date"]: -sn["games_gap"] for sn in live if sn["games_gap"] < 0},
       f"ph_bad={ph_bad[:3]} after={len(after)}")

    # ==== MR7 ==========================================================================================================
    py = open(os.path.join(_ROOT, "mlb_review.py")).read()
    js = open(os.path.join(_ROOT, "static", "mlbreview.js")).read()
    app_src = open(os.path.join(_ROOT, "app.py")).read()
    i = app_src.index('@app.route("/api/mlb/review")')
    route = app_src[i:app_src.index("@app.route(", i + 10)]
    imports = sorted(re.findall(r"^\s*(?:import|from)\s+([\w.]+)", _strip_py(py), flags=re.M))
    # The one futures/deep path that may be NAMED (never called here) is the GET that reads the nightly log.
    hist = "/api/baseball/futures/deep/history"
    hits = [(name, f) for name, src in (("mlb_review.py", _strip_py(py).replace(hist, "")),
                                         ("route", _strip_py(route)), ("mlbreview.js", _strip_js(js)))
            for f in _FORBID if f in src]
    # The route may read the pause switch and its message; any other use of the baseball module is a call into it.
    base_uses = set(re.findall(r"baseball\.(\w+)", _strip_py(route)))
    fetches = re.findall(r"fetch\(([^)]*)\)", _strip_js(js))
    ck("MR7 nothing here can start MLB work: mlb_review.py imports only errlog, json and os; the route's only use of "
       "the baseball module is the pause switch and its message, and it answers GET only; neither file nor the "
       "page's script names a simulator, a builder, a slate / parlay / futures route, a child process or a network "
       "client; the script makes exactly one request, to /api/mlb/review",
       imports == ["errlog", "json", "os"] and not hits and base_uses == {"MLB_SIMS_PAUSED", "MLB_SIMS_PAUSED_MSG"}
       and "methods" not in route and fetches == ['"/api/mlb/review"'] and "XMLHttpRequest" not in js
       and "WebSocket" not in js and "setInterval" not in js,
       f"imports={imports} hits={hits} base={base_uses} fetches={fetches}")

    # ==== MR8 ==========================================================================================================
    import app as A
    import baseball
    import mlb_review as M
    before = json.dumps(M.load(), sort_keys=True)
    was = baseball.MLB_SIMS_PAUSED
    try:
        baseball.MLB_SIMS_PAUSED = True
        c = A.app.test_client()
        r = c.get("/api/mlb/review")
        got = r.get_json() or {}
        post = c.post("/api/mlb/review")
    finally:
        baseball.MLB_SIMS_PAUSED = was
    core = {k: v for k, v in got.items() if k not in ("paused", "paused_note", "also_readable")}
    ck("MR8 GET /api/mlb/review serves the committed file whole, with the pause as the simulators' own switch reads "
       "and its message, and the other readable MLB records (none of them a builder); a POST is refused; serving "
       "it leaves the cached review as it was and the pause where it stood",
       r.status_code == 200 and core == d and got.get("paused") is True
       and got.get("paused_note") == baseball.MLB_SIMS_PAUSED_MSG and post.status_code == 405
       and [x[0] for x in got.get("also_readable") or []] == [x[0] for x in M.READABLE]
       and not any(f in x[0] for x in M.READABLE for f in ("today", "parlay", "presets", "season", "futures\"", "mixed"))
       and "paused" not in M.load() and json.dumps(M.load(), sort_keys=True) == before
       and baseball.MLB_SIMS_PAUSED is was,
       f"status={r.status_code} post={post.status_code} keys={sorted(got)[:6]}")

    # ==== MR9 ==========================================================================================================
    out = ""
    if shutil.which("node"):
        code = ("const fs=require('fs');global.window={};eval(fs.readFileSync(%r,'utf8'));"
                "const d=JSON.parse(fs.readFileSync(%r,'utf8'));d.paused=true;d.paused_note='P <i>x</i>';"
                "d.teams['158'].name='Brew<b>ers</b>';d.notes.push('<script>1</script>');"
                "const el={};window.renderMlbReview.draw(el,d);const e2={};window.renderMlbReview.draw(e2,{error:'<u>no</u>'});"
                "console.log(el.innerHTML+'|SPLIT|'+e2.innerHTML);"
                % (os.path.join(_ROOT, "static", "mlbreview.js"), _JSON))
        try:
            out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError) as e:
            out = f"node: {e}"
    page, _, err = out.partition("|SPLIT|")
    text = re.sub(r"<[^>]+>", " ", page)
    hl = d["headline"]
    ck("MR9 the page draws the file's own figures and escapes what it prints: a club name, a note and the pause note "
       "carrying markup are shown as text; the headline prints the three checkpoint misses and the pace baseline "
       "beside each; all 30 clubs are listed; moments are Mountain time; no '-0.0'; an error payload is escaped too",
       bool(page) and "Brew&lt;b&gt;ers&lt;/b&gt;" in page and "<b>ers</b>" not in page
       and "&lt;script&gt;" in page and "<script" not in page and "P &lt;i&gt;x&lt;/i&gt;" in page
       and all(f"{hl[k]['sim_mae']:.1f} wins" in text and f"off {hl[k]['pace_mae']:.1f}" in text
               for k in ("first", "sep1", "last"))
       and all((t["name"] if k != "158" else "Brew") in text for k, t in teams.items())
       and " MT" in text and "America/Denver" in js and not re.search(r"-0\.0+(?!\d)", text) and "NaN" not in text
       and "undefined" not in text and "&lt;u&gt;no&lt;/u&gt;" in err and "window.renderMlbReview = " in js
       and "No market comparison" in text and "says nothing about the preseason" in text.replace("  ", " "),
       (out[:300] if out else "node not found"))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
