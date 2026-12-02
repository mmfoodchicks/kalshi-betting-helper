"""Guards for the unattended GPU bench finding its real slate, and for a failed configuration backing off
(2026-12-02; research/gpu_bench.real_inputs, pc_worker._task_gpu_bench / _bench_slate_sig).

The PC's own reports (errors/pc-bench-latest.json on sim-history): the `score` configuration -- the whole
tournament scoring pass, CPU against GPU, on a CLASSIC slate -- failed on every run from its first
(2026-11-27) to 2026-12-02, every six hours: "no cached worlds hold this artifact's slate", while classic
boards for draft group 157066 were built at 180,000 worlds on 11-28 and 11-29. The bench matched the
artifact's players to the cached pool with ==. The artifact carries DraftKings' names and the pool Sleeper's:
21 of that slate's 196 players differ (a suffix, punctuated initials), so no entry could hold "every" player.
A showdown's two dozen players usually all match, which is why the other two configurations ran. The 26
identical failure reports also pushed all but four build reports out of the server's last 20.

    python3 tests/guards_auto_bench_match.py      # exits 1 on any failed check
"""
import json
import os
import shutil
import sys
import tempfile
import types

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "research"))

# (DraftKings' name on the artifact, position, team, the pool's Sleeper-side key)
_PLAYERS = [("C.J. Stroud", "QB", "HOU", "CJ Stroud"), ("Michael Penix Jr.", "QB", "ATL", "Michael Penix"),
            ("Travis Etienne Jr.", "RB", "JAX", "Travis Etienne"), ("Aaron Jones Sr.", "RB", "MIN", "Aaron Jones"),
            ("Bijan Robinson", "RB", "ATL", "Bijan Robinson"), ("Marvin Harrison Jr.", "WR", "ARI", "Marvin Harrison"),
            ("Ja'Marr Chase", "WR", "CIN", "Ja'Marr Chase"), ("Brian Thomas Jr.", "WR", "JAX", "Brian Thomas"),
            ("Nico Collins", "WR", "HOU", "Nico Collins"), ("Kyle Pitts Sr.", "TE", "ATL", "Kyle Pitts"),
            ("T.J. Hockenson", "TE", "MIN", "TJ Hockenson"), ("Patriots", "DST", "NE", "NE"),
            ("Texans", "DST", "HOU", "HOU")]


def _pool(np, rng, names, worlds, pos_of):
    """A pool as nfl_dfs_sim leaves one: every array on DraftKings' 0.02 lattice."""
    return {nm: {"pos": pos_of[nm][0], "team": pos_of[nm][1], "proj": 10.0,
                 "arr": [float(x) for x in np.rint(rng.gamma(2.0, 4.0, size=worlds) * 50.0) / 50.0]}
            for nm in names}


def _artifact(np, E, kind, dg, players, built, rng, field=400):
    ents = [{"name": dk, "pos": pos, "team": team, "salary": 5000, "proj": 10.0} for dk, pos, team, _s in players]
    idx = np.stack([rng.choice(len(ents), min(9, len(ents) - 1), replace=False) for _ in range(field)])
    con = [{"id": 1, "name": "test", "entry_fee": 20.0, "places_paid": 100, "max_entries": 500,
            "payouts": [{"from": 1, "to": 1, "prize": 1000.0}, {"from": 2, "to": 100, "prize": 40.0}]}]
    return E.save_artifact(kind, dg, False, ents, idx, None, con, 13, False, "engine", 3000,
                           {p[2] for p in players}, built)


def run(ck):
    import numpy as np
    import dfs_evaluate as E
    import gpu_bench as G
    import pc_worker as W
    import pool_cache as C
    tmp = tempfile.mkdtemp()
    prev = os.environ.get("VIGIL_POOL_CACHE_DIR")
    rng = np.random.default_rng(11)
    pos_of = {s: (pos, team) for _dk, pos, team, s in _PLAYERS}
    sd = [("Josh Allen", "QB", "BUF", "Josh Allen"), ("James Cook", "RB", "BUF", "James Cook"),
          ("Bills", "DST", "BUF", "BUF"), ("Dolphins", "DST", "MIA", "MIA"), ("Tua Tagovailoa", "QB", "MIA", "Tua Tagovailoa")]
    sd_pos = {s: (pos, team) for _dk, pos, team, s in sd}
    try:
        os.environ["VIGIL_POOL_CACHE_DIR"] = tmp
        # the classic build's own worlds (3,000), the evaluator's later final worlds for the same slate (400),
        # then six showdown pools written AFTER them: the newest four entries are never the classic slate's
        build = _pool(np, rng, [p[3] for p in _PLAYERS], 3000, pos_of)
        final = _pool(np, rng, [p[3] for p in _PLAYERS], 400, pos_of)
        call = {"season": "2026", "week": 13, "n": 3000, "model": "engine"}
        C.save("b" * 16, build, call)
        C.save("f" * 16, final, dict(call, n=400))
        for i in range(6):
            C.save(f"{i}" * 16, _pool(np, rng, [p[3] for p in sd], 500, sd_pos), {"season": "2026", "week": 13, "n": 500,
                                                                                 "model": "engine"})
        d = C.cache_dir()
        for i, k in enumerate(["b" * 16, "f" * 16] + [f"{i}" * 16 for i in range(6)]):
            os.utime(os.path.join(d, k), (1_000_000 + 100 * i, 1_000_000 + 100 * i))
        cl = _artifact(np, E, "classic", 157066, _PLAYERS, 2000, rng)
        _artifact(np, E, "showdown", 157087, sd, 3000, rng)                       # the newest artifact of any kind
        before = {os.path.basename(p): mt for p, mt, _b in C.entries()}
        newest4 = [os.path.basename(p) for p, _mt, _b in C.entries()[:4]]
        exact = [dk for dk, _p, _t, _s in _PLAYERS if dk not in build]
        args = types.SimpleNamespace(source="cache", worlds=2000, field=300, require_kind="classic", seed=7,
                                     players=150)
        try:
            X, idx, w, label = G.inputs(args, np)
            err = None
        except Exception as e:                                                    # noqa: BLE001 -- the check reports it
            X = idx = w = None
            label, err = "", f"{type(e).__name__}: {e}"
        after = {os.path.basename(p): mt for p, mt, _b in C.entries()}
        want = np.asarray([build[s]["arr"][:2000] for _dk, _p, _t, s in _PLAYERS], dtype=np.float32)
        ck("BM1 the bench finds a CLASSIC slate's real worlds: the artifact's DraftKings names are matched to the "
           "cached pool as the build matches them (10 of these 13 differ from the pool's keys -- a suffix, "
           "punctuated initials, a defense under its team -- and == found none), every cache entry is weighed and "
           "not the newest four (all showdown pools here), the build's 3,000 worlds are taken before the "
           "evaluator's 400, each row is that player's own cached worlds, and no entry's place in the pruning "
           "order moves",
           err is None and len(exact) == 10 and "b" * 16 not in newest4 and label.startswith(f"cache: {cl} (13 players, 3,000")
           and "bbbbbbbbbbbb" in label and X is not None and X.shape == (13, 2000) and X.dtype == np.float32
           and np.array_equal(X, want) and idx.shape == (300, 9) and abs(float(w.sum()) - 1.0) < 1e-9
           and G._META.get("kind") == "classic" and before == after,
           f"err={err} label={label} exact={len(exact)} newest4={newest4} moved={ {k for k in before if before[k] != after.get(k)} }")

        # more worlds asked for than any entry holds: the most there are; and a showdown run still reads its own
        args_big = types.SimpleNamespace(source="cache", worlds=160000, field=300, require_kind="classic", seed=7,
                                         players=150)
        Xb, _i, _w, lb = G.inputs(args_big, np)
        args_any = types.SimpleNamespace(source="cache", worlds=300, field=100, require_kind=None, seed=7, players=150)
        Xa, _i, _w, la = G.inputs(args_any, np)

        # the newest classic artifact's worlds are gone from the cache (pruned): the older slate that still has
        # both is the one benchmarked, and with no slate at all the bench REFUSES -- never synthetic data
        other = [("Lamar Jackson", "QB", "BAL", "Lamar Jackson"), ("Derrick Henry", "RB", "BAL", "Derrick Henry"),
                 ("Ravens", "DST", "BAL", "BAL"), ("Zay Flowers", "WR", "BAL", "Zay Flowers")]
        newer = _artifact(np, E, "classic", 157999, other, 4000, rng)
        _X, _i, _w, lf = G.inputs(args, np)
        shutil.rmtree(os.path.join(d, "b" * 16))
        shutil.rmtree(os.path.join(d, "f" * 16))
        try:
            G.inputs(args, np)
            refused = None
        except RuntimeError as e:
            refused = str(e)
        try:
            args.source = "auto"
            _X, _i, _w, lsyn = G.inputs(types.SimpleNamespace(**dict(vars(args), worlds=50, field=40, players=20)), np)
        finally:
            args.source = "cache"
        ck("BM2 asked for more worlds than are cached the bench takes what the slate has (3,000); a run for any "
           "kind reads the newest artifact (the showdown); when the newest classic artifact's worlds are no "
           "longer cached the older slate that has both is used; and with no slate holding both, --source cache "
           "REFUSES with what it looked at (how many of each artifact's players the best entry holds) -- "
           "synthetic inputs only ever under --source auto, labelled synthetic",
           Xb.shape == (13, 3000) and "3,000 cached worlds" in lb and la.startswith("cache: 157087-") and Xa.shape == (5, 300)
           and lf.startswith(f"cache: {cl} ") and refused is not None and "no real slate to benchmark" in refused
           and f"{newer}: best entry holds 0 of 4 players" in refused and f"{cl}: best entry holds 0 of 13" in refused
           and lsyn.startswith("synthetic:"), f"lb={lb} la={la} lf={lf} refused={refused} lsyn={lsyn}")

        sig_cl, sig_any, sig_none = W._bench_slate_sig("classic"), W._bench_slate_sig(None), W._bench_slate_sig("bestball")
        ck("BM3 what a failed configuration waits on is the newest evaluator artifact it could read: the newest "
           "classic one for the score configuration, the newest of any kind otherwise, \"none\" when there is none",
           sig_cl.startswith(f"{newer}@") and sig_any.startswith(f"{newer}@") and sig_none == "none",
           f"{sig_cl} {sig_any} {sig_none}")
    finally:
        if prev is None:
            os.environ.pop("VIGIL_POOL_CACHE_DIR", None)
        else:
            os.environ["VIGIL_POOL_CACHE_DIR"] = prev
        shutil.rmtree(tmp, ignore_errors=True)
    _backoff(ck)


def _backoff(ck):
    """BM4-BM5: a configuration that failed is not run -- or reported -- again until its slate changes."""
    import pc_worker as W
    sdir = tempfile.mkdtemp()
    saved = (os.environ.get("VIGIL_SIM_CACHE_DIR"), W._api, W._bench_slate_sig)
    posts, calls, sig, gpu = [], [], ["157066-1@1"], [None]
    spath = os.path.join(sdir, "gpu_bench_state.json")

    def fake_run(cmd, **kw):
        calls.append(cmd)
        if "--kernel" in cmd and gpu[0] is None:
            return types.SimpleNamespace(returncode=1, stdout="[bench] no cached worlds hold this artifact's slate\n",
                                         stderr="RuntimeError: no real slate to benchmark")
        rep = {"inputs": "cache: 157066-1 (196 players)", "agreement": {"exact": True}}
        if "--kernel" in cmd and gpu[0] == "hot":
            rep = {"inputs": "cache: 157066-1 (196 players)", "gpu": {"error": "skipped: GPU at 90.0 C"}}
        with open(cmd[cmd.index("--out") + 1], "w") as fh:
            json.dump(rep, fh)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def later(s=7 * 3600, fail_too=False):
        """The six-hour look has passed (and, with fail_too, the failed configuration's own long wait)."""
        with open(spath) as fh:
            st = json.load(fh)
        st["tried_ts"] -= s
        if fail_too:
            for f in st.get("failed", {}).values():
                f["ts"] -= W._GPU_BENCH_FAIL_RETRY_S + 60
        with open(spath, "w") as fh:
            json.dump(st, fh)
        return st

    def go():
        n = (len(calls), len(posts))
        r = W._task_gpu_bench("u", "t", run=fake_run, now_left=lambda: None)
        return r, len(calls) - n[0], len(posts) - n[1]
    try:
        os.environ["VIGIL_SIM_CACHE_DIR"] = sdir
        W._api = lambda url, tok, path, data=None, headers=None, timeout=90: posts.append(json.loads(data))
        W._bench_slate_sig = lambda kind=None: sig[0]
        first = go()                                   # evaluator and tournament done, score fails
        st1 = later()
        again = [go() for _ in range(3) if later()]    # three more six-hour looks, the same slate
        sig[0] = "157066-2@2"                          # a new classic board
        new_board = go()
        st2 = later()
        same = go()
        later(fail_too=True)                           # a week on, no new board: one more try
        weekly = go()
        sig[0], gpu[0] = "157066-3@3", "hot"           # real worlds, but the GPU pass was skipped
        later()
        hot = go()
        st3 = later()
        hot_again = go()
        sig[0], gpu[0] = "157066-4@4", "ok"
        done = go()
        with open(spath) as fh:
            st4 = json.load(fh)
        finished = go()
    finally:
        if saved[0] is None:
            os.environ.pop("VIGIL_SIM_CACHE_DIR", None)
        else:
            os.environ["VIGIL_SIM_CACHE_DIR"] = saved[0]
        W._api, W._bench_slate_sig = saved[1], saved[2]
        shutil.rmtree(sdir, ignore_errors=True)
    f1 = (st1.get("failed") or {}).get("score") or {}
    ck("BM4 the PC's five days, replayed: the score configuration fails once and is reported once; three more "
       "six-hour looks at the same slate run nothing and post nothing (they ran and posted every time); a new "
       "classic board is one new try and one report, the same board again nothing, and with no new board it is "
       "tried once more after a week",
       first == ("no real data", 3, 1) and f1.get("sig") == "157066-1@1" and f1.get("n") == 1
       and "no real slate" in str(f1.get("error")) and again == [("waiting", 0, 0)] * 3
       and new_board == ("no real data", 1, 1) and st2["failed"]["score"]["n"] == 2 and same == ("waiting", 0, 0)
       and weekly == ("no real data", 1, 1), f"{first} {f1} {again} {new_board} {same} {weekly}")
    ck("BM5 a score run on real worlds whose GPU pass did not happen (too hot, CuPy failed) is NOT the comparison: "
       "it is reported, stays owed and waits for the next board like any failure (it used to be marked done for "
       "that bench version, the GPU never validated); the comparison that does run exact is recorded for the "
       "scoring code compared, and the bench version is then finished",
       hot == ("reported", 1, 1) and "no GPU comparison" in str(st3["failed"]["score"]["error"])
       and "score_exact" not in st3 and not st3.get("done") and hot_again == ("waiting", 0, 0)
       and done == ("reported", 1, 1) and st4.get("done") and st4["score_exact"]["sig"] == W._score_sig()
       and not st4.get("failed") and finished == ("done", 0, 0)
       and posts[-2]["results"][0]["failures"] == 4 and posts[-2]["results"][0]["slate_sig"] == "157066-3@3",
       f"{hot} {st3.get('failed')} {hot_again} {done} {finished}")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
