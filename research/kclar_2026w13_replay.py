"""KC @ LAR: replay the DFS tournament engine's deal for this one game, the board's own code path
(nfl_dfs_engine.simulate_game on weekly_games' entry, week_context's shape), and read each receiver's
receiving yards and receptions at the thresholds Kalshi lists, beside Kalshi's books read in the same run.

Not the board's own worlds: the pool cache keeps DraftKings points per world, never the components, and the
board is unseeded. Same engine, same code, today's inputs (Sleeper, the deep profiles rebuilt from the local
play-by-play store, the drive model's level), fresh dice.

    VIGIL_NO_BG=1 python3 research/kclar_2026w13_replay.py N WORKERS OUT.json   (run 1: 60000 3; run 2 the same)
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("VIGIL_NO_BG", "1")

import numpy as np  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
WORKERS = int(sys.argv[2]) if len(sys.argv) > 2 else 3
OUT = sys.argv[3] if len(sys.argv) > 3 else "kclar_replay.json"
SEASON, WEEK = 2026, 13
EVENT = "26DEC03KCLAR"


def _get(u):
    for wait in (3, 6, 12, 24, None):
        try:
            return json.loads(urllib.request.urlopen(u, timeout=20).read())
        except urllib.error.HTTPError as e:
            if e.code != 429 or wait is None:
                raise
            time.sleep(wait)


def kalshi_ladders():
    import kalshi_mlb
    lad, game, ts = {}, {}, int(time.time())
    for s, stat in (("KXNFLRECYDS", "rcy"), ("KXNFLREC", "rc"), ("KXNFLRSHYDS", "ry"), ("KXNFLGAME", None)):
        cur = None
        while True:
            u = (f"https://api.elections.kalshi.com/trade-api/v2/markets?event_ticker={s}-{EVENT}&limit=1000"
                 + (f"&cursor={cur}" if cur else ""))
            d = _get(u)
            for m in d.get("markets", []):
                q = kalshi_mlb._q(m, "yes") or {}
                sub = m.get("yes_sub_title") or ""
                if stat is None:
                    game[sub] = q
                    continue
                mm = re.match(r"(.*): (\d+)\+", sub)
                if mm:
                    lad.setdefault((stat, mm.group(1)), []).append(
                        (int(mm.group(2)), q.get("bid"), q.get("ask"), q.get("mid")))
            cur = d.get("cursor")
            if not cur:
                break
            time.sleep(1.0)
        time.sleep(1.0)
    return lad, game, ts


def main():
    import nfl_data
    import nfl_deep_sim as E
    import nfl_dfs_engine
    import nfl_dfs_sim
    import nfl_game_sim
    t0 = time.time()
    games = nfl_dfs_sim.weekly_games(SEASON, WEEK)
    gid, g = next((k, v) for k, v in games.items() if set(v.get("teams") or []) == {"KC", "LAR"})
    T = E.tables()
    profiles = nfl_game_sim._deep_profiles(SEASON, WEEK) or {}
    src = dict(nfl_game_sim._deep_prof_cache)
    drive = {}
    for h, a in nfl_data.week_games(str(SEASON), WEEK) or []:
        if {h["abbr"], a["abbr"]} != {"KC", "LAR"}:
            continue
        sim = nfl_game_sim.simulate_game(h, a, n=2400,
                                         seed=zlib.crc32(f"{SEASON}|{WEEK}|{h['abbr']}|{a['abbr']}".encode()))
        drive[nfl_dfs_engine._sleeper_abbr(h["abbr"])] = float(sim["exp_home"])
        drive[nfl_dfs_engine._sleeper_abbr(a["abbr"])] = float(sim["exp_away"])
    ctx = {"T": T, "profiles": profiles, "drive": drive, "weight": nfl_dfs_engine.DEEP_WEIGHT, "workers": WORKERS,
           "keep_boxes": True}
    t1 = time.time()
    sim = nfl_dfs_engine.simulate_game(g, N, np.random.default_rng(), ctx)
    t2 = time.time()
    np.savez_compressed(OUT.replace(".json", "_comps.npz"),
                        **{f"{players_i['name']}|{k}": np.asarray(v) for i, players_i in enumerate(g["players"])
                           for k, v in (sim["components"].get(i) or {}).items()
                           if k in ("rec_yd", "rec", "rec_tgt", "rush_yd", "rush_att", "pass_att", "pass_cmp",
                                    "pass_yd", "pass_td", "int")},
                        **{f"box:{t}|{k}": np.asarray(v) for t, bx in (sim.get("boxes") or {}).items()
                           for k, v in bx.items() if k in ("pts", "pass_att", "comp", "pass_yds", "td_pass", "sacks")},
                        **{f"{r['name']}|dk": np.asarray(r["arr"]) for r in sim["players"]})
    print(f"simulated {N} worlds in {t2 - t1:.1f} s; components saved", flush=True)
    lad, game, kts = kalshi_ladders()
    players = g["players"]
    comps = sim["components"]
    idx = {p["name"]: i for i, p in enumerate(players)}
    dk = {r["name"]: r for r in sim["players"]}
    out = {"n": N, "game_id": gid, "built_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t2)),
           "kalshi_read_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(kts)),
           "profiles_src": {k: src.get(k) for k in ("src", "src_ts", "t")},
           "drive": drive, "anchor": {k: v for k, v in sim["anchor"].items() if k != "box"},
           "box": sim["anchor"].get("box"), "seconds": {"inputs": round(t1 - t0, 1), "sim": round(t2 - t1, 1)},
           "kalshi_game": game, "players": {}}
    want = ("Xavier Smith", "CJ Daniels", "Tutu Atwell", "Konata Mumpfield", "Tyler Higbee", "Colby Parkinson",
            "Kenneth Walker III", "Emmett Johnson", "Blake Corum", "Kyren Williams")
    for name in want:
        i = idx.get(name)
        if i is None:
            continue
        c = comps.get(i) or {}
        rec = {"proj_pts_board_input": players[i].get("proj_pts"),
               "dk_mean": dk.get(name, {}).get("sim_mean"), "dk_median": dk.get(name, {}).get("median"),
               "line_means": {k: round(float(players[i]["means"].get(k) or 0), 2)
                              for k in ("rec_tgt", "rec", "rec_yd", "rush_att", "rush_yd")}}
        for key, stat in (("rec_yd", "rcy"), ("rec", "rc"), ("rush_yd", "ry")):
            arr = c.get(key)
            if arr is None:
                continue
            arr = np.asarray(arr)
            row = {"mean": round(float(arr.mean()), 2), "median": float(np.median(arr)),
                   "p_zero": round(float((arr <= 0).mean()), 4)}
            ks = []
            for L, b, a, mid in sorted(lad.get((stat, name), [])):
                ks.append({"at_least": L, "vigil": round(float((arr >= L).mean()), 4),
                           "kalshi_bid": b, "kalshi_ask": a, "kalshi_mid": mid})
            row["thresholds"] = ks
            rec[key] = row
        out["players"][name] = rec
    with open(OUT, "w") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps({k: out[k] for k in ("n", "built_utc", "kalshi_read_utc", "profiles_src", "drive", "box",
                                          "seconds")}, indent=1))


if __name__ == "__main__":
    main()
