"""Guards for the NFL Battle Royale draft board (2026-12-02; nfl_br.py, static/nflbr.js, the DFS tab;
research/reports/dk_battle_royale_build.md). The owner types every pick of his pod; Vigil answers from the week's
JOINT simulated worlds in the browser and never reads or drives DraftKings' draft room.

  BR1  the best six (QB, RB, WR, WR, TE, FLEX) exact against a brute force over every slot assignment -- Python's
       best_six and the page's brBestSixVec / brChosenAt alike, partial rosters and negative scores included
  BR2  the two-team rule: a seventh man must bring a second NFL team (the owner's pick, the stated rule's picks and
       the recommendation alike); a one-team seven reads VOID
  BR3  no defense, no kicker: the table holds QB / RB / WR / TE only, and the page never offers anything else
  BR4  the recommendation uses only players still on the board and in the ticked games; its simulated rest of the
       draft never takes a man twice
  BR5  the table's definition: summaries over EVERY source world (numpy's quantiles), the shipped worlds the first
       N_BROWSER of each man in the same order (joint), int16 x 50 exact on the engine's 0.02 lattice, depth a
       team, the weaker source said so, the worlds cache read game by game (only uncovered games simulated)
  BR6  never contacts DraftKings: no dk / dk_relay / draftkings url in nfl_br.py or the route, every fetch in
       nflbr.js to /api/nfl/br/, a table built with every socket refused, the route reads only
  BR7  the PC: off from vigil-pc.cfg ("nfl_br": false), never in the Saturday window, within 4 h 15 min of any NFL
       slate's start, with the lobby unreadable or while the cycle builds a board; a payload or {"skipped"}
  BR8  who rebuilds: the PC replaces a legacy table, the server never replaces an engine table under 36 h
  BR9  the stated rule is what it says: when every other seat drafts by it, the first recommendation's simulated
       final roster is the roster you end with
  BR10 the post-draft read: the roster's best-six distribution equals Python's over the same worlds, six men count
       in every world of a full roster, and the page says there is no win probability
  BR12 the draft's grade: every seat's best six on the same joint worlds, pod finish shares, the costliest pick
  BR13 the contest's games: a kicked-off game unticked by default, the list open until the first pick, a cleared draft
       forgets the games chosen for it
  BR11b an entry naming a game it does not hold covers nothing; a damaged entry removed; one filed mid-build is newer
  BR11 each game from the NEWEST current-code engine entry of the PC's worlds cache that holds it (the owner,
       2026-12-06: "build off of a deep sim if its there"); a rebuild when newer worlds land
  BR7b inside a slate window the table still refreshes from the cache alone (no simulation)

    python3 tests/guards_auto_nfl_br.py      # exits 1 on any failed check
"""
import itertools
import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_SPOTS = [("QB",), ("RB",), ("WR",), ("WR",), ("TE",), ("RB", "WR", "TE")]


def brute(roster):
    """(slots filled, total) over every injective assignment of the roster's men to the six slots (a slot may stay
    empty): the most slots filled, then the highest sum -- DraftKings fills every starting spot it can."""
    best = None
    n = len(roster)
    for choice in itertools.product(*[[None] + [j for j in range(n) if roster[j][0] in s] for s in _SPOTS]):
        used = [c for c in choice if c is not None]
        if len(set(used)) != len(used):
            continue
        key = (len(used), sum(roster[c][1] for c in used))
        if best is None or key > best:
            best = key
    return best


def brute_six(roster):
    return brute(roster)[1]


def _rand_roster(rng):
    n = rng.randint(0, 7)
    return [(rng.choice(("QB", "RB", "WR", "TE")), rng.choice([rng.randint(-150, 2400), rng.randint(0, 3), 0]))
            for _ in range(n)]


def _syn_pool(n_worlds, rng, compact=False, teams=("AAA", "BBB", "CCC", "DDD")):
    """A synthetic week: per team 3 QBs, 5 RBs, 8 WRs, 4 TEs, a DST and a K; each team's men share a game factor so
    the worlds are joint; DraftKings points on the 0.02 lattice (as the engine's integer events give)."""
    import numpy as np
    pool = {}
    g = {t: [rng.gauss(0, 1) for _ in range(n_worlds)] for t in teams}
    opp = {teams[i]: teams[i ^ 1] for i in range(len(teams))}
    for t in teams:
        for pos, k, base in (("QB", 3, 18), ("RB", 5, 11), ("WR", 8, 10), ("TE", 4, 7), ("DST", 1, 7), ("K", 1, 8)):
            for j in range(k):
                lvl = base * (1.0 - 0.18 * j)
                arr = [round(max(-4.0, lvl + 6 * (0.6 * g[t][i] + 0.8 * rng.gauss(0, 1))) * 50) / 50
                       for i in range(n_worlds)]
                if j == k - 1 and pos in ("RB", "WR"):
                    arr = [0.02 * rng.randint(0, 10) for _ in range(n_worlds)]      # a deep man under MIN_MEAN
                name = f"{t} {pos}{j + 1}"
                pool[name] = {"pos": pos, "team": t, "opp": opp[t], "proj": lvl,
                              "arr": (np.asarray(arr, dtype=np.float32) if compact else arr)}
    return pool


def _node(harness, data):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(data, fh)
        dpath = fh.name
    try:
        r = subprocess.run(["node", "-e", harness, os.path.join(_ROOT, "static", "nflbr.js"), dpath],
                           capture_output=True, text=True, timeout=120)
    finally:
        os.remove(dpath)
    if r.returncode != 0:
        return None, r.stderr[-800:]
    return json.loads(r.stdout), ""


_JS = r"""
const B = require(process.argv[1]);
const D = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
const out = {};
// BR1: each roster as one world
out.six = D.rosters.map((R) => {
  const P = R.map((x) => ({ pos: x[0], team: "T", w: Int16Array.of(x[1]) }));
  const v = B.brBestSixVec(P, 1)[0];
  const ch = B.brChosenAt(P, 0);
  return [v, ch.reduce((s, j) => s + P[j].w[0], 0), ch.length];
});
// the table's players, decoded
const pool = D.table.players.map((p) => Object.assign({}, p, { w: B.brDecode(p.w) })).sort((a, b) => b.mean - a.mean);
const byName = new Map(pool.map((p) => [p.name, p]));
out.decoded = D.table.players.slice(0, 3).map((p) => Array.from(B.brDecode(p.w).slice(0, 5)));
// BR2: the two-team rule
const one = pool.filter((p) => p.team === "AAA");
const six = [one.find((p) => p.pos === "QB"), ...one.filter((p) => p.pos === "RB").slice(0, 2),
  ...one.filter((p) => p.pos === "WR").slice(0, 2), one.find((p) => p.pos === "TE")];
const seven = six.concat([one.filter((p) => p.pos === "WR")[2]]);
out.canAddSame = B.brCanAdd(six, one.filter((p) => p.pos === "WR")[2]);
out.canAddOther = B.brCanAdd(six, pool.find((p) => p.team === "BBB" && p.pos === "WR"));
out.ruleTeam = (B.brRulePick(pool.filter((p) => !six.includes(p)), six) || {}).team;
out.sevenValid = B.brRosterSummary(seven, D.table.n_worlds, D.table.scale).valid;
// my seat (2 of 4) holds the six AAA men; the others hold anyone; my seventh pick is next
{
  const pod = 4, seat = 2, picks = [];
  const others = pool.filter((p) => p.team !== "AAA");
  let oi = 0, mi = 0;
  for (let k = 0; k < pod * 6; k++) picks.push(B.brSeat(k, pod) === seat ? six[mi++] : others[oi++]);
  const r = B.brRecommend({ pool, picks, pod, seat, n: D.table.n_worlds, scale: D.table.scale, objective: "p90" });
  out.seventh = r.cands.map((c) => c.team);
  out.seventhK = r.kMine;
}
// BR3: a kicker in the pool is never fit, never recommended
out.kFits = B.brCanAdd([], { pos: "K", team: "AAA" }) || B.brCanAdd([], { pos: "DST", team: "AAA" });
{
  const withK = pool.concat([{ name: "AAA K1", pos: "K", team: "AAA", mean: 99, w: pool[0].w }]).sort((a, b) => b.mean - a.mean);
  const r = B.brRecommend({ pool: withK, picks: [], pod: 4, seat: 1, n: D.table.n_worlds, scale: D.table.scale, objective: "mean" });
  out.kOffered = r.cands.some((c) => c.pos === "K");
}
// BR4: only remaining players, in the ticked games; the rollout never takes a man twice
{
  const pod = 6, seat = 4, games = ["AAA-BBB"];
  const contest = pool.filter((p) => games.includes(p.game));
  const rng = (() => { let s = 7; return () => (s = (s * 16807) % 2147483647) / 2147483647; })();
  out.br4 = [];
  for (let trial = 0; trial < 6; trial++) {
    const picks = [];
    const nPicks = 3 + trial * 4;
    const avail = contest.slice();
    while (picks.length < nPicks) {
      const s = B.brSeat(picks.length, pod);
      const rosters = {};
      for (let q = 1; q <= pod; q++) rosters[q] = [];
      picks.forEach((p, j) => rosters[B.brSeat(j, pod)].push(p));
      const fit = avail.filter((p) => B.brCanAdd(rosters[s], p));
      const p = fit[Math.floor(rng() * Math.min(fit.length, 8))];
      if (!p) break;
      picks.push(p); avail.splice(avail.indexOf(p), 1);
    }
    const r = B.brRecommend({ pool: contest, picks, pod, seat, n: D.table.n_worlds, scale: D.table.scale, objective: "p90" });
    const taken = new Set(picks.map((p) => p.name));
    const mine = picks.filter((_p, j) => B.brSeat(j, pod) === seat).map((p) => p.name);
    out.br4.push({
      n: r.cands.length, done: !!r.done,
      allRemaining: r.cands.every((c) => !taken.has(c.name) && contest.some((p) => p.name === c.name)),
      aheadRemaining: r.ahead.every((a) => !taken.has(a.name)),
      rollout: r.cands.every((c) => c.finalRoster.filter((x) => !mine.includes(x)).every((x) => !taken.has(x))
        && new Set(c.finalRoster).size === c.finalRoster.length),
      inGames: r.cands.every((c) => c.game === "AAA-BBB"),
    });
  }
}
// BR9: follow the top recommendation; the others draft by the stated rule. What the board assumed the others
// would take before your next turn is what they took, and the man it said would be the best left at the top
// pick's position when your turn came back is the best left then.
{
  const pod = 5, seat = 2, picks = [];
  const n = D.table.n_worlds, scale = D.table.scale;
  let predicted = null, since = [], pending = null;
  const checks = [];
  for (let k = 0; k < pod * 7; k++) {
    const s = B.brSeat(k, pod);
    if (s === seat) {
      const taken = new Set(picks.map((p) => p.name));
      if (predicted) checks.push({ k, aheadPred: predicted, aheadReal: since.slice(),
        nextPred: pending.nextBest ? pending.nextBest.name : null,
        nextReal: (pool.find((p) => !taken.has(p.name) && p.pos === pending.pos) || {}).name || null });
      const r = B.brRecommend({ pool, picks, pod, seat, n, scale, objective: "p90" });
      pending = r.cands[0];
      picks.push(byName.get(pending.name));
      const r2 = B.brRecommend({ pool, picks, pod, seat, n, scale, objective: "p90" });
      predicted = r2.done ? null : r2.ahead.map((a) => a.name);
      since = [];
    } else {
      const rosters = {};
      for (let q = 1; q <= pod; q++) rosters[q] = [];
      picks.forEach((p, j) => rosters[B.brSeat(j, pod)].push(p));
      const taken = new Set(picks.map((p) => p.name));
      const p = B.brRulePick(pool.filter((x) => !taken.has(x.name)), rosters[s]);
      picks.push(p);
      since.push(p.name);
    }
  }
  const mine = picks.filter((_p, j) => B.brSeat(j, pod) === seat);
  out.br9 = { checks, ended: mine.map((p) => p.name) };
  const S = B.brRosterSummary(mine, D.table.n_worlds, D.table.scale);
  out.br10 = { stats: S.stats, inSixSum: S.inSix.reduce((a, b) => a + b, 0), valid: S.valid, fits: S.fits,
    vec: Array.from(B.brBestSixVec(mine, D.table.n_worlds)) };
  // BR12: the whole pod's draft graded
  out.br12 = { picks: picks.map((p) => p.name), grade: B.brGrade({ picks, pod, n, scale, pool }),
    sub: B.BR_SUB, top: B.BR_GRADE_TOP };
  // two seats holding only unlisted men (0 in every world) tie in every world: the shares must split, not double
  const U = (nm, t) => ({ name: nm, pos: "WR", team: t, mean: 0, w: null, unlisted: true });
  out.br12tie = B.brGrade({ picks: [pool[0], U("U1", "XXX"), U("U2", "YYY")], pod: 3, n, scale, pool }).seats;
}
out.defGames = B.brDefaultGames([{ game: "A-B", kickoff: "2026-12-06T18:00Z" }, { game: "C-D", kickoff: "2026-12-07T01:20Z" },
  { game: "E-F", kickoff: null }, { game: "C-D", kickoff: "2026-12-07T01:20Z" }], Date.parse("2026-12-06T20:00Z"));
out.seats = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map((k) => B.brSeat(k, 4));
console.log(JSON.stringify(out));
"""


def run(ck):
    import numpy as np
    import boardshare
    import nfl_br as BR
    import nfl_dfs_sim as S
    import nfl_game_sim as G

    rng = random.Random(20261202)
    # ---- BR1 the best six, Python ----------------------------------------------------------------------------
    rosters = [_rand_roster(rng) for _ in range(2500)]
    rosters += [[("QB", -40), ("RB", -10)], [("WR", 5), ("WR", 5), ("WR", 5), ("WR", 5)], [("TE", 3), ("TE", -2)], []]
    bad_py = [(R, BR.best_six(R), brute_six(R)) for R in rosters if BR.best_six(R) != brute_six(R)]
    shape =(BR.roster_fits(["QB", "RB", "WR", "WR", "TE", "RB", "QB"]) and BR.roster_fits(["WR"] * 4 + ["QB"])
             and not BR.roster_fits(["QB", "QB", "QB"]) and not BR.roster_fits(["TE"] * 4)
             and not BR.roster_fits(["QB", "RB", "WR", "WR", "TE", "RB", "K"]) and not BR.roster_fits(["DST"]))

    # ---- the synthetic week, through build_table -------------------------------------------------------------
    tmp = tempfile.mkdtemp(prefix="nflbr-guard-")
    saved = (S.player_pool, S.weekly_games, S._season, G.current_week, boardshare._DIR,
             os.environ.get("VIGIL_POOL_CACHE_DIR"))
    calls = []
    n_src = 3000
    eng_pool = _syn_pool(n_src, random.Random(5), compact=True)
    leg_pool = _syn_pool(n_src, random.Random(5), compact=False)
    leg_pool["AAA WR1"]["arr"] = [x + 0.0071 for x in leg_pool["AAA WR1"]["arr"]]   # continuous: off the lattice

    def fake_pool(week, n=3000, preseason=False, season=None, teams=None, model="legacy", seed=None, xside=0.0,
                  discrete=False, workers=1, compact=False, pin=None, on_pin=None):
        calls.append((model, n, season, week, tuple(teams) if teams else None))
        return eng_pool if model == "engine" else leg_pool

    games = {"g1": {"teams": ["AAA", "BBB"], "label": "AAA-BBB", "kickoff": "2026-12-06T18:00Z"},
             "g2": {"teams": ["CCC", "DDD"], "label": "CCC-DDD", "kickoff": "2026-12-06T21:25Z"}}
    S.player_pool, S.weekly_games = fake_pool, (lambda season, week: games)
    S._season, G.current_week = (lambda: 2026), (lambda preseason=False, day=None: 14)
    boardshare._DIR = os.path.join(tmp, "boards")
    os.environ["VIGIL_POOL_CACHE_DIR"] = ""
    # BR6's runtime half: every socket refused while the tables are built
    saved_sock = (socket.socket.connect, socket.create_connection)
    contacted = []

    def _refuse(*a, **k):
        contacted.append(a[1:] if len(a) > 1 else a)
        raise OSError("guard: no network while the Battle Royale table is built")
    socket.socket.connect, socket.create_connection = _refuse, _refuse
    import dk
    saved_dkget = dk._get
    dk._get = lambda *a, **k: (_ for _ in ()).throw(AssertionError("guard: DraftKings read"))
    try:
        t_eng = BR.build_table(source="engine")
        t_leg = BR.build_table(source="legacy")
        t_def = BR.build_table(allow_simulate=False)                # the server's path: legacy only
    finally:
        socket.socket.connect, socket.create_connection = saved_sock
        dk._get = saved_dkget
    try:
        # ---- BR5 the table's definition ---------------------------------------------------------------------
        def _np_sum(arr):
            a = np.asarray(arr, dtype=np.float64)
            q = np.quantile(a, [0.5, 0.9, 0.95])
            return [round(float(a.mean()), 2), round(float(q[0]), 2), round(float(q[1]), 2), round(float(q[2]), 2),
                    round(float(a.std(ddof=1)), 2)]
        summ_ok = all([r["mean"], r["median"], r["p90"], r["p95"], r["sd"]] == _np_sum(eng_pool[r["name"]]["arr"])
                      for r in t_eng["players"])
        summ_leg = all([r["mean"], r["median"], r["p90"], r["p95"], r["sd"]] == _np_sum(leg_pool[r["name"]]["arr"])
                       for r in t_leg["players"])
        dec = {r["name"]: BR.unpack(r["w"]) for r in t_eng["players"]}
        exact = all(dec[nm] == [int(round(float(x) * 50)) for x in eng_pool[nm]["arr"][:BR.N_BROWSER]]
                    and all(abs(v / 50 - float(x)) < 1e-4 for v, x in zip(dec[nm], eng_pool[nm]["arr"]))
                    for nm in dec)
        leg_dec = {r["name"]: BR.unpack(r["w"]) for r in t_leg["players"]}
        leg_round = max(abs(v / 50 - x) for v, x in zip(leg_dec["AAA WR1"], leg_pool["AAA WR1"]["arr"])) <= 0.01 + 1e-9
        per_team = {}
        for r in t_eng["players"]:
            per_team[(r["team"], r["pos"])] = per_team.get((r["team"], r["pos"]), 0) + 1
        depth_ok = all(v <= BR.PER_TEAM[k[1]] for k, v in per_team.items()) and all(
            r["mean"] >= BR.MIN_MEAN for r in t_eng["players"]) and "AAA WR8" not in dec
        joint = len({len(v) for v in dec.values()}) == 1 and t_eng["n_worlds"] == BR.N_BROWSER \
            and t_eng["n_worlds_summary"] == n_src
        labels = (t_eng["source"] == "engine" and t_leg["source"] == "legacy" and "WEAKER SOURCE" in t_leg["source_note"]
                  and t_def["source"] == "legacy" and all(c[0] != "engine" for c in calls[2:])
                  and t_eng["players"][0]["game"] in ("AAA-BBB", "CCC-DDD") and t_eng["players"][0]["kickoff"])
        # the worlds cache, GAME BY GAME (2026-12-06; guard BR11 below): a showdown's entry holds its game
        import pool_cache
        cdir = os.path.join(tmp, "cache")
        os.environ["VIGIL_POOL_CACHE_DIR"] = cdir
        call_sd = {"season": "2026", "week": 14, "n": n_src, "preseason": False, "teams": ["AAA", "BBB"],
                   "model": "engine", "seed": None, "xside": 0.0, "discrete": False}
        sd_pool = {k: v for k, v in eng_pool.items() if v["team"] in ("AAA", "BBB")}
        pool_cache.save(pool_cache.key(call_sd, "sd"), sd_pool, call_sd)
        calls.clear()
        t_part = BR.build_table(source="engine", allow_simulate=False, cache_only=True)
        # the PC's own call names no source: a cache-only build must never fall back to the weaker legacy table
        t_part2 = BR.build_table(allow_simulate=False, cache_only=True)
        part_none = t_part["status"] == "none" and "cache" in t_part["why"] and not calls \
            and t_part2["status"] == "none" and not BR.cache_complete("2026", 14)
        t_mix = BR.build_table(source="engine")
        mix_calls = list(calls)
        call_wk = dict(call_sd, teams=[])
        pool_cache.save(pool_cache.key(call_wk, "wk"), eng_pool, call_wk)
        calls.clear()
        t_cache = BR.build_table(source="engine")
        cache_ok = (part_none and t_mix["status"] == "ok"
                    and [c[4] for c in mix_calls] == [("CCC", "DDD")]               # only the uncovered game simulated
                    and [x["kind"] for x in t_mix["sources"]] == ["cache", "simulated"]
                    and {r["name"]: r["w"] for r in t_mix["players"]} == {r["name"]: r["w"] for r in t_eng["players"]}
                    and not calls and "cache" in t_cache["source_note"] and BR.cache_complete("2026", 14)
                    and {r["name"]: r["w"] for r in t_cache["players"]} == {r["name"]: r["w"] for r in t_eng["players"]}
                    and all([r["mean"], r["median"], r["p90"], r["p95"], r["sd"]] == _np_sum(eng_pool[r["name"]]["arr"])
                            for r in t_cache["players"]))
        os.environ["VIGIL_POOL_CACHE_DIR"] = ""
        ck("BR5 the table: every man's mean / median / p90 / p95 / SD are numpy's over ALL the source's worlds (3,000 "
           "here), the shipped worlds are each man's first 2,000 in the same order (joint), int16 of 50 x points exact on "
           "the engine's 0.02 lattice (a continuous legacy draw rounds within 0.01), depth capped a team and position "
           "with men under 0.5 dropped, the legacy table labelled the WEAKER SOURCE and the server's path never asks "
           "for the engine; the PC's worlds cache serves each game from an entry that holds it (a showdown's for its "
           "game, a whole week's), simulating only the games none holds, and a cache-only build with a game uncovered "
           "publishes nothing",
           summ_ok and summ_leg and exact and leg_round and depth_ok and joint and labels and cache_ok,
           str([summ_ok, summ_leg, exact, leg_round, depth_ok, joint, labels, cache_ok, part_none, mix_calls[:3]]))

        # ---- BR3 no DST, no K -----------------------------------------------------------------------------------
        no_dk = all(r["pos"] in ("QB", "RB", "WR", "TE") for t in (t_eng, t_leg) for r in t["players"]) \
            and any(v["pos"] == "DST" for v in eng_pool.values()) and t_eng["roster"]["no_dst_k"] \
            and t_eng["roster"]["slots"] == ["QB", "RB", "WR", "WR", "TE", "FLEX"] and t_eng["roster"]["rounds"] == 7 \
            and t_eng["scoring"]["pass_td"] == 4 and t_eng["scoring"]["rec"] == 1 and t_eng["scoring"]["pass_300"] == 3

        # ---- the page under node (BR1, BR2, BR3, BR4, BR9, BR10) -----------------------------------------------
        js = open(os.path.join(_ROOT, "static", "nflbr.js")).read()
        if not shutil.which("node"):
            ck("(skipped for a stated reason: node is not on this machine's path; CI's runner has it) BR1-BR4, BR9, "
               "BR10 under node", True)
            out = None
        else:
            out, err = _node(_JS, {"rosters": rosters, "table": t_eng})
            if out is None:
                ck("BR-node the page's functions run under node", False, err)
        if out is not None:
            bad_js = [(R, o) for R, o in zip(rosters, out["six"]) if (o[2], o[0]) != brute(R) or o[1] != o[0]]
            ck("BR1 the best six (QB, RB, WR, WR, TE, FLEX from RB/WR/TE; the rest bench) is exact against a brute force "
               "over every slot assignment on 2,504 rosters of 0-7 men with negative and tied scores -- Python's "
               "best_six, the page's brBestSixVec, and the starters brChosenAt names summing to it; roster shapes "
               "(two QBs fit with the bench, three never; a kicker or a defense never)",
               not bad_py and not bad_js and shape, str([bad_py[:2], bad_js[:2], shape]))
            ck("BR2 the two-team rule: a seventh man from the same team as the first six is refused (brCanAdd), one from "
               "another team taken; the stated rule's seventh pick and every recommendation for a one-team six come from "
               "another team; a seven from one team reads VOID; Python's lineup_valid agrees",
               out["canAddSame"] is False and out["canAddOther"] is True and out["ruleTeam"] not in (None, "AAA")
               and out["seventh"] and all(t != "AAA" for t in out["seventh"]) and out["sevenValid"] is False
               and BR.lineup_valid(["AAA", "AAA", "BBB"]) and not BR.lineup_valid(["AAA"] * 7)
               and not BR.lineup_valid(["AAA", None]),
               str([out["canAddSame"], out["canAddOther"], out["ruleTeam"], out["seventh"], out["sevenValid"]]))
            ck("BR3 no defense, no kicker: the table holds QB / RB / WR / TE only though the source pool carries every "
               "team's DST and K, the roster is QB, RB, WR, WR, TE, FLEX + a bench over seven rounds, the scoring is "
               "DraftKings Classic offense; the page never fits or recommends a K or DST even when one is fed in",
               no_dk and out["kFits"] is False and out["kOffered"] is False, str([no_dk, out["kFits"], out["kOffered"]]))
            b4 = out["br4"]
            ck("BR4 the recommendation uses only players still on the board and in the ticked games (six drafts at 3-23 "
               "picks typed, a 6-seat pod): every candidate undrafted and in the contest's games, the others' assumed "
               "picks before your turn undrafted, and the simulated rest of the draft never takes a drafted man or one "
               "man twice",
               len(b4) == 6 and all(x["n"] > 0 and x["allRemaining"] and x["aheadRemaining"] and x["rollout"]
                                    and x["inGames"] for x in b4), str(b4))
            b9 = out["br9"]
            chk = b9["checks"]
            ck("BR9 the stated rule is the one simulated: with every other seat drafting by 'the best player left by "
               "mean who fits', the picks the board assumed they would make before each of your turns are the picks "
               "they made (6 turns of a 5-seat pod, both snake turns included), and the man it named as the best left "
               "at the top pick's position when your turn came back is the best left then; the snake reverses each "
               "round",
               len(chk) == 6 and all(c["aheadPred"] == c["aheadReal"] and c["nextPred"] == c["nextReal"] for c in chk)
               and any(c["aheadReal"] for c in chk) and out["seats"] == [1, 2, 3, 4, 4, 3, 2, 1, 1, 2, 3, 4],
               str(chk)[:900])
            vec = out["br10"]["vec"]
            names = b9["ended"]
            wd = {nm: dec[nm] for nm in names}
            pos = {r["name"]: r["pos"] for r in t_eng["players"]}
            py_vec = [BR.best_six([(pos[nm], wd[nm][i]) for nm in names]) for i in range(t_eng["n_worlds"])]
            srt = sorted(py_vec)
            n = len(srt)

            def q(p):
                h = (n - 1) * p
                lo = int(h)
                hi = min(n - 1, lo + 1)
                return (srt[lo] + (h - lo) * (srt[hi] - srt[lo])) / 50
            st = out["br10"]["stats"]
            same = (vec == py_vec and abs(st["mean"] - sum(py_vec) / n / 50) < 1e-9
                    and all(abs(st[k] - q(p)) < 1e-9 for k, p in (("median", 0.5), ("p90", 0.9), ("p95", 0.95))))
            ck("BR10 after the draft: the roster's best-six distribution (mean, median, p90, p95) equals Python's "
               "best_six over the same joint worlds, exactly six men count in every world of the full seven, and the "
               "page says there is no win probability (no field model) and that every figure is modeled",
               same and abs(out["br10"]["inSixSum"] - 6.0) < 1e-9 and out["br10"]["valid"] and out["br10"]["fits"]
               and "No win probability" in js and "<b>modeled</b>" in js and "not a model of your opponents" in js,
               str([same, out["br10"]["inSixSum"], st]))

            # ---- BR12 the draft's grade, held to Python ------------------------------------------------------
            g12 = out["br12"]["grade"]
            pod12, nw = 5, t_eng["n_worlds"]
            byname = {r["name"]: r for r in t_eng["players"]}
            order = sorted(t_eng["players"], key=lambda r: -r["mean"])             # the harness's pool (a stable sort)
            pk = out["br12"]["picks"]

            def seat_of(k):
                r, i = divmod(k, pod12)
                return i + 1 if r % 2 == 0 else pod12 - i
            R12 = {s: [nm for k, nm in enumerate(pk) if seat_of(k) == s] for s in range(1, pod12 + 1)}
            V = {s: [BR.best_six([(pos[nm], dec[nm][i]) for nm in R12[s]]) for i in range(nw)] for s in R12}
            first = {s: 0.0 for s in R12}
            last = {s: 0.0 for s in R12}
            fin = {s: 0.0 for s in R12}
            for i in range(nw):
                for s in R12:
                    v = V[s][i]
                    above = sum(1 for t in R12 if t != s and V[t][i] > v)
                    below = sum(1 for t in R12 if t != s and V[t][i] < v)
                    tied = pod12 - 1 - above - below
                    fin[s] += 1 + above + tied / 2
                    first[s] += 0 if above else 1 / (tied + 1)
                    last[s] += 0 if below else 1 / (tied + 1)
            sub = min(out["br12"]["sub"], nw)

            def can_add(roster, nm):
                ps = [pos[x] for x in roster] + [pos[nm]]
                if len(roster) >= 7 or not BR.roster_fits(ps):
                    return False
                return len(roster) != 6 or BR.lineup_valid([byname[x]["team"] for x in roster] + [byname[nm]["team"]])

            def mean6(roster):
                return sum(BR.best_six([(pos[x], dec[x][i]) for x in roster]) for i in range(sub)) / sub / 50
            costly, built, taken = {}, {s: [] for s in R12}, set()
            for k, nm in enumerate(pk):
                s = seat_of(k)
                mine = built[s]
                base = mean6(mine)
                best, bg, seen = None, -1e18, 0
                for r in order:
                    if r["name"] in taken or not can_add(mine, r["name"]):
                        continue
                    v = mean6(mine + [r["name"]]) - base
                    if v > bg:
                        bg, best = v, r["name"]
                    seen += 1
                    if seen >= out["br12"]["top"]:
                        break
                if best is not None:
                    gap = bg - (mean6(mine + [nm]) - base)
                    if gap > 0.05 and (s not in costly or gap > costly[s][3]):
                        costly[s] = (k + 1, nm, best, gap)
                taken.add(nm)
                mine.append(nm)
            g_ok = len(g12["seats"]) == pod12 and all(
                abs(x["stats"]["mean"] - sum(V[x["seat"]]) / nw / 50) < 1e-9
                and abs(x["first"] - first[x["seat"]] / nw) < 1e-9 and abs(x["last"] - last[x["seat"]] / nw) < 1e-9
                and abs(x["finish"] - fin[x["seat"]] / nw) < 1e-9 and x["names"] == R12[x["seat"]]
                and ((x["reach"] is None and x["seat"] not in costly) or (
                    x["reach"] is not None and x["seat"] in costly
                    and (x["reach"]["pick"], x["reach"]["name"], x["reach"]["best"]) == costly[x["seat"]][:3]
                    and abs(x["reach"]["gap"] - costly[x["seat"]][3]) < 1e-9))
                for x in g12["seats"])
            tie = out["br12tie"]
            unl_ok = (tie[1]["reach"] is None and tie[2]["reach"] is None and tie[1]["unlisted"] == 1
                      and tie[0]["unlisted"] == 0 and "unlisted, scored 0: understated" in js
                      and "if (best && p.w)" in js)
            sums = unl_ok and (abs(sum(x["first"] for x in tie) - 1) < 1e-9 and abs(sum(x["last"] for x in tie) - 1) < 1e-9
                    and abs(sum(x["finish"] for x in tie) - 6) < 1e-9 and tie[1]["first"] == tie[2]["first"]
                    and tie[1]["last"] == tie[2]["last"] and tie[0]["first"] > 0.5
                    and abs(sum(x["first"] for x in g12["seats"]) - 1) < 1e-9
                    and abs(sum(x["last"] for x in g12["seats"]) - 1) < 1e-9
                    and abs(sum(x["finish"] for x in g12["seats"]) - pod12 * (pod12 + 1) / 2) < 1e-9)
            ck("BR12 the draft's grade (the owner, 2026-12-06: 'a quick grader -- who picked best'): every seat's "
               "best six over the SAME joint worlds equals Python's best_six, its share of simulated weeks first and "
               "last in the pod and its average finish are counted world by world with ties split (the shares sum to "
               "1, the finishes to the pod's), and each seat's costliest pick is the one that added least to its own "
               "average best six against the best choice still left that fitted (of the 40 best by mean, over the "
               "board's 500 worlds) -- never the player's mean alone, which named a quarterback for teams that had one; "
               "the page says it is modeled and that DraftKings pays on the whole tournament",
               g_ok and sums and any(x["reach"] for x in g12["seats"]) and out["br12"]["sub"] == 500
               and "brGrade(" in js and "<b>Modeled</b>" in js and "not the pod" in js,
               str([g_ok, sums, [(x["seat"], x["reach"]) for x in g12["seats"]][:3], costly]))
            ck("BR13 the contest's games: with no choice saved a game already kicked off starts unticked (a contest "
               "still drafting cannot hold it) and a game with no kickoff stays ticked; the list opens itself until the "
               "first pick and tells the owner to untick the games his contest does not include (2026-12-06: he did not "
               "find it, and the board recommended a night game's receiver at his first two picks)",
               out["defGames"] == ["C-D", "E-F"] and "_brContestPool() {\n  const games = _br.st.games || _brDefaultGames();" in js
               and '${st.picks.length ? "" : " open"}' in js and "untick every game your contest does not include" in js
               and "_br.st.picks = []; _br.st.games = null;" in js,
               str(out["defGames"]))

        # ---- BR6 never contacts DraftKings ----------------------------------------------------------------------
        src = open(os.path.join(_ROOT, "nfl_br.py")).read()
        app_src = open(os.path.join(_ROOT, "app.py")).read()
        route = app_src[app_src.index('@app.route("/api/nfl/br/table")'):]
        route = route[:route.index("\n@app.route", 10)]
        fetches = re.findall(r"fetch\(\s*([^,)]+)", js)
        code_js = re.sub(r"//[^\n]*", "", js)
        imp = re.compile(r"^\s*(import|from)\s+(dk|dk_relay)(\s|,|\.|$)|__import__\(\s*[\"'](dk|dk_relay)[\"']", re.M)
        no_dk_src = (not imp.search(src) and not imp.search(route)
                     and "draftkings.com" not in src.lower() and "draftkings.com" not in route.lower()
                     and fetches and all(f.strip().startswith('"/api/nfl/br/') for f in fetches)
                     and not re.search(r"https?://", code_js) and "XMLHttpRequest" not in js
                     and "WebSocket" not in js)
        import app as A
        c = A.app.test_client()
        saved_tok = A._SIM_TOKEN
        A._SIM_TOKEN = "guard-token"
        saved_build = BR.build_table
        BR.build_table = lambda *a, **k: (_ for _ in ()).throw(AssertionError("guard: the route built"))
        try:
            r_none = c.get("/api/nfl/br/table", headers={"X-Sim-Token": "guard-token"}).get_json()
            boardshare.put(BR.table_name("2026", 14), t_eng)
            r_ok = c.get("/api/nfl/br/table", headers={"X-Sim-Token": "guard-token"}).get_json()
            r_wk = c.get("/api/nfl/br/table?week=13", headers={"X-Sim-Token": "guard-token"}).get_json()
        finally:
            BR.build_table = saved_build
            A._SIM_TOKEN = saved_tok
        ck("BR6 never contacts DraftKings: nfl_br.py and the route import neither dk nor dk_relay and name no "
           "DraftKings url; every fetch in nflbr.js goes to /api/nfl/br/ (no other url, socket or stream); the tables "
           "above were built with every socket and dk._get refused; the route only reads the stored table (a build "
           "there raises): none stored says so, the stored one comes back whole, another week reads its own",
           no_dk_src and not contacted and r_none.get("status") == "none" and "PC" in r_none.get("why", "")
           and r_ok.get("status") == "ok" and len(r_ok["players"]) == len(t_eng["players"])
           and r_ok["players"][0]["w"] == t_eng["players"][0]["w"] and r_wk.get("status") == "none",
           str([no_dk_src, contacted[:2], fetches, r_none.get("why"), r_ok.get("status")]))

        # ---- BR8 who rebuilds -------------------------------------------------------------------------------
        name = BR.table_name("2026", 14)
        p = os.path.join(boardshare._DIR, name + ".pkl")

        def aged(tab, hours):
            boardshare.put(name, tab)
            t = time.time() - hours * 3600
            os.utime(p, (t, t))
        aged(t_eng, 2)
        a1 = (BR.due(), BR.due(want_engine=True), BR.server_due())
        aged(t_eng, 10)
        a2 = (BR.due(want_engine=True), BR.server_due())
        aged(t_eng, 40)
        a3 = BR.server_due()
        aged(t_leg, 2)
        a4 = (BR.due(want_engine=True), BR.server_due())
        aged(t_leg, 7)
        a5 = BR.server_due()
        failed_leg = dict(t_leg, engine_tried=True)
        aged(failed_leg, 0.5)
        a7 = (BR.due(want_engine=True), BR.server_due())
        aged(failed_leg, 1.5)
        a8 = BR.due(want_engine=True)
        os.remove(p)
        a6 = (BR.due(), BR.server_due())
        ck("BR8 who rebuilds: a fresh engine table is current everywhere; past 6 h the PC rebuilds it while the server "
           "keeps it to 36 h (the PC holds its rebuild through a game day's slate windows, and a legacy table is no "
           "replacement), then rebuilds; a legacy table is replaced by the PC at once and by the server past 6 h; "
           "none at all is due everywhere; the table is kept a week by the boards sweep",
           a1 == (None, None, None) and a2 == (("2026", 14), None) and a3 == ("2026", 14)
           and a4 == (("2026", 14), None) and a5 == ("2026", 14) and a6 == (("2026", 14), ("2026", 14))
           and "nflbr_" in boardshare._KEEP_LONG, str([a1, a2, a3, a4, a5, a6]))
        ck("BR8b a legacy table the PC built after its ENGINE attempt failed (engine_tried) is not rebuilt for ENGINE_RETRY_S (1 h): every boards pass would otherwise start the whole-week engine child again, all day; past the hour the PC tries again; a legacy table built without trying (the server's) is still replaced at once",
           BR.ENGINE_RETRY_S == 3600 and a7 == (None, None) and a8 == ("2026", 14) and a4[0] == ("2026", 14)
           and t_leg.get("engine_tried") is False, str([a7, a8, a4, t_leg.get("engine_tried")]))

        # ---- BR11 the table game by game from the worlds cache ------------------------------------------------
        cdir = os.path.join(tmp, "cache11")
        os.environ["VIGIL_POOL_CACHE_DIR"] = cdir
        base = {"season": "2026", "week": 14, "n": n_src, "preseason": False, "teams": [], "model": "engine",
                "seed": None, "xside": 0.0, "discrete": False}

        def shifted(d, teams=None):
            return {k: dict(v, arr=np.asarray(v["arr"], dtype=np.float64) + d) for k, v in eng_pool.items()
                    if teams is None or v["team"] in teams}

        def filed(call, tag, pool, created, code_sig=None):
            k = pool_cache.key(call, tag)
            pool_cache.save(k, pool, call)
            mp = os.path.join(cdir, k, "manifest.json")
            with open(mp) as fh:
                meta = json.load(fh)
            meta["created"] = created
            if code_sig is not None:
                meta["code_sig"] = code_sig
            with open(mp, "w") as fh:
                json.dump(meta, fh)
        filed(base, "W", shifted(0.02), 1000.0)                                   # the whole week, older
        filed(dict(base, teams=["AAA", "BBB"]), "S2", shifted(0.04, ("AAA", "BBB")), 2000.0)   # AAA-BBB, newer
        filed(base, "X", shifted(0.06), 3000.0, code_sig="an older simulator")    # another engine: never read
        filed(dict(base, xside=0.3), "Y", shifted(0.08), 4000.0)                  # a csim knob: never read
        filed(dict(base, week=13), "Z", shifted(0.10), 5000.0)                    # another week: never read
        calls.clear()
        t11 = BR.build_table(source="engine", allow_simulate=False)

        def want(d, nm):
            a = np.asarray(np.asarray(eng_pool[nm]["arr"], dtype=np.float64) + d, dtype=np.float32)
            return _np_sum(a)
        per_game = all([r["mean"], r["median"], r["p90"], r["p95"], r["sd"]]
                       == want(0.04 if r["team"] in ("AAA", "BBB") else 0.02, r["name"]) for r in t11["players"])
        srcs = [(x["kind"], x["created"], x["games"]) for x in t11.get("sources") or []]
        due_none = None
        boardshare.put(name, dict(t11, built_ts=time.time()))
        due_none = BR.due(want_engine=True)
        filed(dict(base, teams=["CCC", "DDD"]), "late", shifted(0.12, ("CCC", "DDD")), time.time() + 60)
        due_new = (BR.due(want_engine=True), BR.due(), BR.server_due())
        shutil.rmtree(cdir, ignore_errors=True)
        filed(dict(base, teams=["AAA", "BBB"]), "S3", shifted(0.04, ("AAA", "BBB")), time.time() + 120)
        import pro_sim
        saved_season = pro_sim.in_season
        pro_sim.in_season = lambda sport: True
        try:
            pc_skip = BR.pc_build(cache_only=True)
        finally:
            pro_sim.in_season = saved_season
        # Fable's review: an entry that names a game without holding its players covers nothing; a damaged entry is
        # removed and its games count as uncovered (a cache-only build then publishes nothing); an entry filed while
        # the table was building is newer than the table
        shutil.rmtree(cdir, ignore_errors=True)
        filed(dict(base, teams=["AAA", "BBB", "CCC", "DDD"]), "short", shifted(0.04, ("AAA", "BBB")), 100.0)
        short_cov = BR.cache_complete("2026", 14)
        filed(base, "dmg", shifted(0.02), 200.0)
        dpath = os.path.join(cdir, pool_cache.key(base, "dmg"))
        with open(os.path.join(dpath, "arrays.npy"), "r+b") as fh:
            fh.seek(-8, 2)
            fh.write(b"\x00\x01\x02\x03\x04\x05\x06\x07")
        t_dmg = BR.build_table(source="engine", allow_simulate=False, cache_only=True)
        dmg_ok = t_dmg["status"] == "none" and not os.path.isdir(dpath) and short_cov is False
        shutil.rmtree(cdir, ignore_errors=True)
        t_s = time.time() + 1000
        filed(base, "mid", shifted(0.02), t_s + 50)
        boardshare.put(name, dict(t11, started_ts=t_s, built_ts=t_s + 100))
        mid_due = BR.due(want_engine=True)
        os.environ["VIGIL_POOL_CACHE_DIR"] = ""
        ck("BR11b (Fable's review) an entry naming a game whose players it does not hold covers nothing; a damaged "
           "entry is removed (as pool_cache.load removes one) and its games count as uncovered, so a cache-only build "
           "publishes nothing and the next pass does not hash it again; an entry filed while the table was building "
           "(after its start, before its stamp) makes it due",
           dmg_ok and mid_due == ("2026", 14), str([short_cov, t_dmg.get("status"), os.path.isdir(dpath), mid_due]))
        ck("BR11 the table reads each game from the NEWEST entry of the PC's worlds cache that holds it (the owner, "
           "2026-12-06: build off the deep simulation when it is there) -- a newer AAA-BBB entry over an older whole "
           "week's, the whole week's for CCC-DDD, every summary over that entry's own worlds -- never an entry filed by "
           "other simulator code, with a csim knob or for another week, newest by the manifest's `created` (a load "
           "moves the mtime); the PC rebuilds when worlds newer than the table land (the server's test never looks), "
           "and a cache-only build with a game uncovered is skipped before any child starts",
           t11["status"] == "ok" and per_game and not calls
           and srcs == [("cache", 2000.0, ["AAA-BBB"]), ("cache", 1000.0, ["CCC-DDD"])]
           and t11["n_worlds_summary"] == n_src and due_none is None
           and due_new == (("2026", 14), None, None)
           and pc_skip.get("skipped", "").startswith("inside a slate window"),
           str([t11.get("status"), per_game, calls[:2], srcs, due_none, due_new, pc_skip]))

        # ---- BR7 the PC's gate -----------------------------------------------------------------------------------
        import pc_worker as PW
        import datetime
        import clock
        saved_cfg = PW._cfg_value
        cfg = {}
        PW._cfg_value = lambda key: cfg.get(key)
        try:
            wed = datetime.datetime(2026, 12, 2, 10, 0, tzinfo=clock.MT).timestamp()       # a Wednesday morning
            sat = datetime.datetime(2026, 12, 5, 19, 0, tzinfo=clock.MT).timestamp()       # Saturday 7 pm MT
            sat_close = datetime.datetime(2026, 12, 5, 17, 50, tzinfo=clock.MT).timestamp()
            g_clear = PW._br_gate(now=wed, next_start_s=30 * 3600, task="")
            g_sat = PW._br_gate(now=sat, next_start_s=30 * 3600, task="")
            g_sat2 = PW._br_gate(now=sat_close, next_start_s=30 * 3600, task="")
            g_near = PW._br_gate(now=wed, next_start_s=4 * 3600, task="")
            g_far = PW._br_gate(now=wed, next_start_s=4 * 3600 + 16 * 60, task="")
            g_busy = PW._br_gate(now=wed, next_start_s=30 * 3600, task="classic board 1234 (11 games) - requested")
            g_sd = PW._br_gate(now=wed, next_start_s=30 * 3600, task="showdown board 99 DAL @ GB")
            saved_next = PW._next_nfl_start_s
            try:
                PW._next_nfl_start_s = lambda: None                      # no NFL slate listed
                g_none = PW._br_gate(now=wed, task="deep nfl_deep")
                PW._next_nfl_start_s = lambda: (_ for _ in ()).throw(RuntimeError("lobby down"))
                g_lobby = PW._br_gate(now=wed, task="")
            finally:
                PW._next_nfl_start_s = saved_next
            # the cache-only build inside a window: only the switch and the cycle's own board builds hold it
            c_win = PW._br_gate(now=sat, next_start_s=3600, task="", cache_only=True)
            c_busy = PW._br_gate(now=sat, next_start_s=3600, task="classic board 1234 (11 games)", cache_only=True)
            got_args = []
            saved_pcb, saved_next2, saved_busy = BR.pc_build, PW._next_nfl_start_s, PW._br_busy
            try:
                BR.pc_build = lambda cache_only=False: got_args.append(cache_only) or {"status": "ok"}
                PW._next_nfl_start_s = lambda: 3600.0                    # a slate starts within the hour
                PW._br_busy = lambda task=None: None
                b_win = PW._br_build()
                PW._br_busy = lambda task=None: "the cycle is building (classic board 1)"
                b_busy = PW._br_build()
            finally:
                BR.pc_build, PW._next_nfl_start_s, PW._br_busy = saved_pcb, saved_next2, saved_busy
            cfg["nfl_br"] = False
            g_off = PW._br_gate(now=wed, next_start_s=30 * 3600, task="")
            c_off = PW._br_gate(now=sat, next_start_s=3600, task="", cache_only=True)
            b_off = PW._br_build()
            cfg["nfl_br"] = True
            g_on = PW._br_gate(now=wed, next_start_s=30 * 3600, task="")
        finally:
            PW._cfg_value = saved_cfg
        ck("BR7b inside a slate window the PC still refreshes the table from the worlds cache alone (no simulation: "
           "seconds), so the post-inactives pre-lock rebuild reaches the draft board -- until 2026-12-06 it froze 4 h "
           "15 min before the first lock; the cycle building a board or the vigil-pc.cfg switch still hold even that",
           c_win is None and c_busy and got_args == [True] and b_win.get("held") and "slate" in b_win["held"]
           and b_busy.get("skipped") and c_off and "vigil-pc.cfg" in c_off,
           str([c_win, c_busy, got_args, b_win, b_busy, c_off]))
        pcw = open(os.path.join(_ROOT, "pc_worker.py")).read()
        ck("BR7 the PC builds the table only outside every slate build window: off with \"nfl_br\": false in "
           "vigil-pc.cfg (the builder answers {'skipped'}, never None), never in or running into the Saturday-night "
           "main-slate window, never within 4 h 15 min of any NFL slate's start (the showdown pre-lock refreshes start "
           "4 h out), never with the lobby unreadable, never while the cycle notes a classic or showdown board; clear "
           "otherwise (no slate listed is clear); the boards pass adds it through the gate",
           g_clear is None and g_sat and g_sat2 and g_near and g_far is None and g_busy and g_sd and g_none is None
           and g_lobby and "unreadable" in g_lobby and g_off and "vigil-pc.cfg" in g_off
           and b_off == {"skipped": g_off} and g_on is None and '_add("nfl-br", _br_build)' in pcw,
           str([g_clear, g_sat, g_sat2, g_near, g_far, g_busy, g_sd, g_none, g_lobby, g_off, b_off]))

        # ---- the page: mounted, escaped, no inline handlers -------------------------------------------------
        html = open(os.path.join(_ROOT, "templates", "index.html")).read()
        appjs = open(os.path.join(_ROOT, "static", "app.js")).read()
        # a BARE field interpolated into markup; the status line (_br.msg) is plain text escaped where it is drawn
        markup = "\n".join(ln for ln in js.split("\n") if "_br.msg =" not in ln)
        raw = re.findall(r"\$\{\s*[A-Za-z_][\w.]*\.(?:name|team|game|pos|why|source_note|scoring_note|kickoff|opp|"
                         r"msg)\s*\}", markup)
        raw += [] if "brEsc(_br.msg)" in js else ["_br.msg drawn unescaped"]
        ck("BR-UI the board is mounted on the DFS tab (its own card, NFL only, loading nothing until opened), every "
           "table- or owner-supplied string in nflbr.js goes through brEsc, no inline handlers, and the owner's draft "
           "is kept only in his browser (localStorage, wrapped)",
           '<div id="nflBrBox"></div>' in html and '/static/nflbr.js?v={{ v }}' in html
           and 'nflBrMount()' in appjs and not raw and "onclick=" not in js and "oninput=" not in js
           and 'if (sp !== "nfl")' in js and "localStorage.setItem" in js and "catch (e)" in js,
           str(raw[:5]))
    finally:
        (S.player_pool, S.weekly_games, S._season, G.current_week, boardshare._DIR, pc) = saved
        if pc is None:
            os.environ.pop("VIGIL_POOL_CACHE_DIR", None)
        else:
            os.environ["VIGIL_POOL_CACHE_DIR"] = pc
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
