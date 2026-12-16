"""Monte Carlo simulators + the DFS toolkit every DFS builder shares.

  price_sim / temp_sim / game_sim      the original GBM price, temperature and
                                       runs simulators ("run it and see the
                                       range of outcomes")
  parse_dk_csv                         the DraftKings salary file (also exactly
                                       what dk.py emits from the live lobby)
  dfs_optimize / dfs_showdown / dfs_sim / dfs_build
                                       lineup search, showdown, lineup sim and
                                       the portfolio + contest sim (ownership,
                                       leverage, duplication)
  apply_grid / apply_ufc               sport hooks that reshape a pool before
                                       the search

Read-only: nothing here touches stored data.
"""

import csv
import io
import math
import random
import statistics

import errlog


def _pois(lam):
    """Knuth Poisson sampler (fine for the small means in a baseball game).

    Normal approx above lam=30 keeps it correct if ever handed a large mean; the
    old min(lam, 30) cap silently sampled ~Poisson(30) there. Baseball run counts
    never approach 30, so this branch doesn't change any current output."""
    if lam > 30:
        return max(0, int(round(random.gauss(lam, math.sqrt(lam)))))
    L = math.exp(-lam)
    k, p = 0, 1.0
    while True:
        k += 1
        p *= random.random()
        if p <= L:
            return k - 1


def game_sim(er_home, er_away, n=20000):
    """Simulate a baseball game many times from each side's expected runs."""
    hw = aw = tie = blow = shut = 0
    totals = []
    scores = {}
    for _ in range(n):
        h, a = _pois(er_home), _pois(er_away)
        totals.append(h + a)
        if h > a: hw += 1
        elif a > h: aw += 1
        else: tie += 1
        if abs(h - a) >= 5: blow += 1
        if h == 0 or a == 0: shut += 1
        scores[(a, h)] = scores.get((a, h), 0) + 1
    totals.sort()
    def pct(p): return totals[min(n - 1, int(p * n))]
    top = sorted(scores.items(), key=lambda kv: -kv[1])[:5]
    return {
        "home_win_pct": round((hw + tie * 0.52) / n * 100, 1),
        "away_win_pct": round((aw + tie * 0.48) / n * 100, 1),
        "median_total": pct(0.5), "p10_total": pct(0.1), "p90_total": pct(0.9),
        "blowout_pct": round(blow / n * 100, 1), "shutout_pct": round(shut / n * 100, 1),
        "top_scores": [{"away": k[0], "home": k[1], "pct": round(v / n * 100, 1)} for k, v in top],
        "n": n,
    }


def temp_sim(mean, sigma, n=20000, threshold=None, direction=None):
    """Simulate the daily high from the weather model's mean +/- sigma."""
    draws = sorted(random.gauss(mean, sigma) for _ in range(n))
    def pct(p): return round(draws[min(n - 1, int(p * n))], 1)
    res = {"median": pct(0.5), "p10": pct(0.1), "p90": pct(0.9),
           "low": pct(0.02), "high": pct(0.98), "n": n}
    if threshold is not None:
        if direction == "below":
            res["prob_threshold"] = round(sum(1 for x in draws if x <= threshold) / n * 100, 1)
        else:
            res["prob_threshold"] = round(sum(1 for x in draws if x >= threshold) / n * 100, 1)
    return res


# ---- DFS (DraftKings) lineup optimizer + simulator ------------------------
def parse_dk_csv(text):
    """Parse a DraftKings DKSalaries.csv -> [{name, salary, proj, pos}].

    Works with OR without the header row. DraftKings' standard export layout is:
        Position, Name+ID, Name, ID, Roster Position, Salary, Game Info,
        TeamAbbrev, AvgPointsPerGame
    so if no header is present we read those columns positionally.
    """
    text = (text or "").strip()
    if not text:
        return []
    # DK exports with a UTF-8 BOM, which lands INSIDE the first header name:
    # DictReader then keys the first column as "﻿Position" and every
    # r.get("Position") returns None. Classic slates survived it by accident --
    # the code falls back to "Roster Position", which in classic carries the same
    # QB/RB/WR/TE/DST values -- but a showdown export's Roster Position is
    # CPT/FLEX, so every player came back with position "CPT" and the pool
    # emptied. Strip it once here rather than in each reader.
    if text[:1] == "﻿":
        text = text[1:]
    lines = [ln for ln in text.splitlines() if ln.strip()]
    first = lines[0].lower()
    out = []
    if "salary" in first and "name" in first:        # header present
        for r in csv.DictReader(io.StringIO("\n".join(lines))):
            name = (r.get("Name") or r.get("name") or "").strip()
            try:
                salary = float((r.get("Salary") or r.get("salary") or 0))
            except ValueError:
                continue
            # A debut/returning player has no DK average — the cell is "-" or
            # blank. That's not a reason to drop him from the pool (our own sim
            # projects him); treat an unparseable average as 0.
            try:
                proj = float(r.get("AvgPointsPerGame") or r.get("Projection")
                             or r.get("proj") or r.get("AvgPoints") or 0)
            except ValueError:
                proj = 0.0
            if name and salary > 0:
                out.append({"name": name, "salary": salary, "proj": proj,
                            "pos": (r.get("Position") or r.get("Roster Position") or "").strip(),
                            "roster_pos": (r.get("Roster Position") or "").strip().upper(),
                            "game": (r.get("Game Info") or r.get("GameInfo") or "").strip(),
                            "team": (r.get("TeamAbbrev") or r.get("Team") or "").strip(),
                            # DK's own availability flag. Carried so a builder can
                            # refuse to roster a player who is already ruled out --
                            # tonight's showdown export lists one OUT and two IR.
                            "status": (r.get("Status") or "").strip().upper(),
                            # DraftKings' own stable player id. Names collide
                            # across teams and change spelling between exports
                            # ("Travis Etienne" / "Travis Etienne Jr."); the id
                            # does neither, so identity and the pool signature
                            # can rest on it where it exists.
                            "dk_id": (r.get("ID") or r.get("Id") or r.get("id") or "").strip()})
        if out:
            return out

    # No usable header -> parse positionally with the standard DK layout.
    for parts in csv.reader(io.StringIO("\n".join(lines))):
        if len(parts) < 6:
            continue
        name = (parts[2] if len(parts) > 2 and parts[2].strip() else parts[1]).strip()
        pos = parts[0].strip()
        # Salary: column 5 in the standard layout, else the first big integer.
        salary = None
        try:
            salary = float(parts[5].replace(",", ""))
        except (ValueError, IndexError):
            pass
        if not salary or salary <= 0:
            for p in parts:
                try:
                    v = float(p.replace(",", ""))
                except ValueError:
                    continue
                if v >= 1000:
                    salary = v
                    break
        # Projection: column 8 (AvgPointsPerGame), else the last small numeric.
        proj = None
        try:
            proj = float(parts[8])
        except (ValueError, IndexError):
            for p in reversed(parts):
                try:
                    v = float(p)
                except ValueError:
                    continue
                if v != salary:          # skip the salary field
                    proj = v
                    break
        game = parts[6].strip() if len(parts) > 6 else ""
        # Roster Position (col 4) carries CPT / D / CNSTR for captain-mode slates.
        rpos = parts[4].strip().upper() if len(parts) > 4 else ""
        # Status (col 9). This path used not to read it AT ALL -- not as empty,
        # but as an absent key -- so a caller asking "is this player OUT?" got
        # None and read it as "fine". Paste a DK export without its header row
        # and every IR and OUT player silently became rosterable: a lineup came
        # back recommending a receiver who was on injured reserve. The key is now
        # always present, so "no status column" is distinguishable from "status
        # column says the player is active".
        status = parts[9].strip().upper() if len(parts) > 9 else ""
        if name and salary and salary > 0:
            out.append({"name": name, "salary": salary, "proj": proj or 0.0,
                        "pos": pos, "roster_pos": rpos, "game": game,
                        "team": parts[7].strip() if len(parts) > 7 else "",
                        "status": status})
    return out


def apply_grid(players, sport, date=None, grid_text=None):
    """For racing DFS, fetch the qualifying grid and adjust each driver's
    projection for an atypically good/bad starting spot via place differential.

    DK racing scoring is +1 per position gained, -1 per position lost. A driver's
    season FPPR already bakes in their *typical* place differential, so we only
    correct for THIS race's start being better/worse than the car deserves
    (deserved spot proxied by salary rank). A pole-sitter in a mid car has almost
    no upside and big downside -> his projection drops; a fast car buried deep
    gets a boost. Returns a status dict; leaves projections untouched on failure.

    `grid_text`: a hand-pasted starting grid. The feed only carries the last
    INGESTED race's qualifying, which lags a round (and is quali order, not the
    penalty-adjusted starting grid), so a pasted grid overrides it -- this is the
    authoritative starting order for the race you're actually building.
    """
    import racing
    race_name = next((p.get("game") for p in players if p.get("game")), None)
    manual = racing.parse_grid_text(grid_text, sport) if grid_text else None
    # The grid may not exist yet (qualifying hasn't run). That must NOT disable
    # the race simulator — pre-qualifying we still project every driver from
    # thousands of simulated races (finish points + dominators + wrecks/DNFs),
    # just without the place-differential term, and note it honestly.
    grid = manual or racing.get_grid(sport, race_name=race_name, date=date)
    # The feed hands back whichever race in ANY series has a grid — on a Cup
    # weekend where only the Trucks race has qualified, a Cup slate "matches"
    # a handful of crossover drivers and everyone else gets treated as
    # withdrawn (losing their sim projections). A grid that doesn't cover
    # most of the slate is the wrong race: ignore it and let the race
    # simulator carry the projections, same as pre-qualifying.
    if grid and not manual:
        hits = sum(1 for p in players
                   if racing.lookup(grid, p["name"]) is not None)
        if hits < max(3, len(players) * 0.5):
            grid = None
    n = len(players)
    field = grid["field"] if grid else n
    # Deserved finishing spot. Primary source = our race SIMULATOR's expected
    # finish for this driver (it simulates qualifying + the race with car pace,
    # track-type form, DNFs and wet chaos). wait=True: a cold cache computes the
    # sim synchronously rather than silently building from raw CSV numbers.
    _sim_raw_profile(sport, wait=True)
    sim_prof = _sim_profile(sport)              # {normalized_name: {...}} or {}
    order = sorted(range(n), key=lambda i: players[i]["salary"], reverse=True)
    deserved = [0.0] * n
    for rank, i in enumerate(order):
        deserved[i] = min(field, max(1.0, (rank + 0.5) / n * field))
    form = {}
    try:
        if sport == "nascar" and grid:
            form = racing.get_nascar_form((date or "")[:4] or None,
                                          date or "", series=grid.get("series_id") or 1) or {}
        elif sport == "f1":
            form = racing.get_f1_form() or {}
    except Exception:
        form = {}
    # Real qualifying done: RE-SIMULATE the race thousands of times WITH THE
    # ACTUAL GRID. F1 races START FROM that grid — expected finish is
    # conditioned on where each driver actually starts (F1 leans hard on the
    # grid; conditioning beats any linear PD adjustment). NASCAR keeps its
    # grid-independent finish model but scores place differential exactly, per
    # simulated race, inside the DK samples — the wreck that costs finish
    # points costs PD in the same sample, so ceilings and floors carry the
    # start spot instead of a constant pasted onto every draw. Falls back to
    # the marginal profile (+ constant PD) on failure.
    cond_prof, cond_meta = {}, {}
    if sport in ("f1", "nascar") and grid:
        try:
            import racing_sim
            # Fixed seed so rerunning the DFS on the SAME grid reproduces the same
            # projections (and lineups) instead of drifting on fresh Monte Carlo
            # noise each build; output still changes when the grid or form does.
            cond = racing_sim.next_race_sim(sport, n=1500, fixed_grid=grid["grid"], seed=1_000_003)
            if cond and cond.get("grid_conditioned"):
                for nm2, s2 in (cond.get("drivers") or {}).items():
                    key = _norm_name(nm2)
                    cond_prof[key] = s2
                    if key.split():
                        cond_prof.setdefault(key.split()[-1], s2)
                cond_meta = {k: cond.get(k) for k in
                             ("laps", "dominator_pool", "grid_conditioned", "n_sims")}
        except Exception:
            cond_prof = {}

    lam = 0.55                                  # partial mean-reversion of the grid
    matched, unmatched, form_hits, sim_hits = 0, [], 0, 0
    dk_hits = 0
    for i, p in enumerate(players):
        start = racing.lookup(grid, p["name"]) if grid else None
        if grid and start is None:
            unmatched.append(p["name"])         # in the CSV but not the grid: withdrew
            continue
        if start is not None:
            matched += 1
        # Grid-conditioned DK projection (PD already inside the samples).
        if cond_prof:
            nm = _norm_name(p["name"])
            s2 = cond_prof.get(nm) or (cond_prof.get(nm.split()[-1]) if nm.split() else None)
            if s2 and s2.get("dk_mean") is not None:
                p["base_proj"] = p["proj"]
                p["start"] = start
                csv_anchor = p["proj"] if p["proj"] > 1 else s2["dk_mean"]
                p["proj"] = max(0.0, 0.75 * s2["dk_mean"] + 0.25 * csv_anchor)
                p["ceil_proj"] = round(max(p["proj"], s2["dk_q90"]), 1)
                p["exp_finish"] = round(s2["avg_finish"], 1)
                p["pd_adj"] = round(start - s2["avg_finish"], 1)   # display; PD is in-sim
                if s2.get("dk_arr"):
                    p["arr"] = s2["dk_arr"]     # joint samples: PD already inside
                sim_hits += 1; dk_hits += 1
                continue
        s = sim_prof.get(_norm_name(p["name"]))
        p["base_proj"] = p["proj"]
        p["start"] = start
        # Full sim DK components: the projection is built FROM SCRATCH the way
        # DraftKings scores the sport — expected finish points + dominator points
        # + place differential off the real starting spot (0 until qualifying
        # runs). The CSV's season FPPG stays as a 25% sanity anchor, and the
        # per-race joint samples ride along so lineups are scored on the SAME
        # simulated races (crashes, DNFs and all), not independent bell curves.
        if s and s.get("dk_mean") is not None:
            pd = (start - s["avg_finish"]) if start is not None else 0.0
            ours = s["dk_mean"] + pd
            csv_anchor = p["proj"] if p["proj"] > 1 else ours
            p["proj"] = max(0.0, 0.75 * ours + 0.25 * csv_anchor)
            p["ceil_proj"] = round(max(p["proj"], s["dk_q90"] + pd), 1)
            p["exp_finish"] = round(s["avg_finish"], 1)
            p["pd_adj"] = round(pd, 1)
            if s.get("dk_arr"):
                p["arr"] = [x + pd for x in s["dk_arr"]]
            sim_hits += 1; dk_hits += 1
            continue
        if start is None:
            continue                            # no grid AND no sim: leave the CSV proj
        # Fallback (a driver the sim doesn't know): season-FPPG + partial
        # place-differential correction vs the deserved spot.
        if s is not None:
            deserved[i] = min(field, max(1.0, s["avg_finish"]))
            sim_hits += 1
        else:
            fv = racing._match_prob(form, None, p["name"]) if form else None
            if fv is not None:                  # blend salary-deserved with form
                deserved[i] = min(field, max(1.0, 0.5 * deserved[i] + 0.5 * fv))
                form_hits += 1
        # delta < 0: starting better than deserved -> expected to lose spots.
        delta = start - deserved[i]
        adj = max(-15.0, min(15.0, lam * delta))
        p["exp_finish"] = round(deserved[i], 1)
        p["pd_adj"] = round(adj, 1)
        p["proj"] = max(0.0, p["proj"] + adj)
        # Per-driver GPP ceiling from the sim's finish distribution (so GPP tilts to
        # high-variance drivers rather than mirroring cash). cv=0.5 fallback for
        # drivers the sim doesn't cover.
        p["ceil_proj"] = round(_driver_ceiling(p["proj"], s, 0.5), 1)
    # F1 constructors: DK scores the team off both cars, so project each CNSTR
    # row from OUR two driver projections for THIS race. The absolute scale is
    # anchored to the CSV's own constructor averages (DK knows its table; we
    # know the race-specific ordering and spread), so no scoring table is
    # invented — we supply the shape, DK supplies the scale.
    if sport == "f1":
        by_team = {}
        for p in players:
            if p.get("roster_pos") == "D" and p.get("team"):
                by_team.setdefault(p["team"], []).append(p)
        cons = [p for p in players if p.get("roster_pos") == "CNSTR" and p.get("team")]
        pairs = [(c, by_team.get(c["team"])) for c in cons]
        vals = [(c["proj"], sum(x["proj"] for x in tp)) for c, tp in pairs
                if tp and c["proj"] > 1]
        if vals:
            csv_mean = sum(v for v, _ in vals) / len(vals)
            ours_mean = sum(s for _, s in vals) / len(vals) or 1.0
            k = max(0.2, min(1.5, csv_mean / ours_mean))
        else:
            k = 0.45
        for c, tp in pairs:
            if not tp:
                continue
            c["base_proj"] = c["proj"]
            ours = k * sum(x["proj"] for x in tp)
            anchor = c["base_proj"] if c["base_proj"] > 1 else ours
            c["proj"] = round(0.7 * ours + 0.3 * anchor, 1)
            c["ceil_proj"] = round(max(c["proj"], k * sum(x.get("ceil_proj") or x["proj"]
                                                          for x in tp)), 1)

    meta = _sim_meta(sport)
    if cond_meta:
        meta.update(cond_meta)
    prof_race = _sim_raw_profile(sport).get("race")
    return {"available": bool(grid), "manual": bool(manual),
            "reason": None if grid else
            ("no qualifying grid yet - projections come from the race simulator "
             "(place differential applies after qualifying)" if dk_hits else
             "no qualifying grid posted yet (check back after qualifying)"),
            "race": ("Pasted grid" if manual else grid["race"]) if grid else prof_race,
            "series": grid["series"] if grid else None,
            "field": field, "matched": matched, "unmatched": unmatched[:25],
            "form_used": form_hits > 0, "sim_used": sim_hits > 0, "sim_drivers": sim_hits,
            "dk_scored": dk_hits, "track_type": meta.get("track_type"),
            "laps": meta.get("laps"), "dominator_pool": meta.get("dominator_pool"),
            "grid_conditioned": bool(cond_meta.get("grid_conditioned"))}


# Generational suffixes are not part of a name for matching: DraftKings lists
# "Michael Aswell Jr." where ESPN's card says "Michael Aswell", so the exact
# match failed and the last-name fallback read "jr" -- he was projected off the
# CSV with no simulated array (research/reports/ufc_331_receipt.md section 1).
# Every key and every lookup in this module goes through this one function, so
# both sides of each comparison lose the suffix together (NASCAR's "Dale
# Earnhardt Jr." now falls back on "earnhardt", not "jr").
_NAME_SUFFIX = {"jr", "sr", "ii", "iii", "iv"}


def _norm_name(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    toks = "".join(c for c in s.lower() if c.isalnum() or c == " ").split()
    while len(toks) > 1 and toks[-1] in _NAME_SUFFIX:
        toks.pop()
    return " ".join(toks)


def _sim_raw_profile(sport, wait=False):
    """The race simulator's raw next-race profile dict (or {}).

    next_race_profile is non-blocking (background warm), which used to mean a
    cold start silently built lineups from raw CSV numbers with no sim at all.
    With `wait=True` we compute a bounded synchronous profile instead — the DFS
    build takes longer once, then the cache serves everyone."""
    if sport not in ("f1", "nascar"):
        return {}
    try:
        import racing_sim
        prof = racing_sim.next_race_profile(sport)
        if not prof and wait:
            import time as _t
            import racing as _r
            prof = racing_sim.next_race_sim(sport, n=800)
            if prof:
                _r._form_cache[("next_race", sport)] = (_t.time(), prof)
        return prof or {}
    except Exception:
        return {}


def _sim_meta(sport):
    """Race-level meta from the sim profile: track_type / laps / dominator_pool."""
    prof = _sim_raw_profile(sport)
    return {k: prof.get(k) for k in ("track_type", "laps", "dominator_pool")}


def _sim_profile(sport):
    """{normalized_name: {avg_finish, p_win, p_top5, p_top10, p_top20, dk_mean,
    dk_q90}} from the race simulator's next-race profile, keyed by full AND last
    name for DK spellings."""
    prof = _sim_raw_profile(sport)
    if not prof.get("drivers"):
        return {}
    out = {}
    for name, s in prof["drivers"].items():
        nm = _norm_name(name)
        out[nm] = s
        out.setdefault(nm.split()[-1], s)
    return out


def _driver_ceiling(proj, s, cv):
    """A per-driver GPP ceiling. Two drivers with the same expected finish can have
    very different upside -- a midpack car that occasionally wins is a tournament
    play; a steady points-finisher is not. We read the boom-side finish from the
    sim's win/top-N probabilities and scale the projection by how much better that
    boom is than the mean, so GPP tilts toward high-variance drivers (cash doesn't)."""
    if not s:
        return proj * (1 + cv)
    if s.get("p_win", 0) >= 0.08:
        boom = 1.5
    elif s.get("p_top5", 0) >= 0.12:
        boom = 3.5
    elif s.get("p_top10", 0) >= 0.15:
        boom = 8.0
    elif s.get("p_top20", 0) >= 0.20:
        boom = 16.0
    else:
        boom = max(1.0, s.get("avg_finish", 20.0))
    avg = max(1.0, s.get("avg_finish", 20.0))
    upside = min(1.2, max(0.0, 0.6 * (avg / boom - 1)))
    return proj * (1 + upside)


def _sim_expected_finish(sport):
    """{normalized_name: avg_finish}, derived from the full sim profile."""
    out = {}
    for nm, s in _sim_profile(sport).items():
        out[nm] = s["avg_finish"]
    return out


def dfs_optimize(players, roster, cap, key="value", exclusive_group=None):
    """Max-`key` lineup of exactly `roster` players under the salary cap
    (0/1 knapsack with a cardinality constraint; salary in $100 units).

    `exclusive_group(player) -> id` marks players that can't coexist on a lineup:
    at most ONE player per group is ever chosen. For UFC that's the bout — you must
    never roster both fighters in a fight, since one is guaranteed to lose. Players
    with no group (id falsy) are each their own singleton, so they're unconstrained.

    Each DP cell carries the actual selected indices so reconstruction can never
    reuse a player (shared back-pointers can otherwise rebuild an invalid path)."""
    U = int(cap // 100)
    NEG = float("-inf")
    # Bucket players into mutually-exclusive groups (singletons when ungrouped).
    if exclusive_group is not None:
        groups = {}
        for idx in range(len(players)):
            gid = exclusive_group(players[idx])
            groups.setdefault(gid if gid else ("_solo", idx), []).append(idx)
        group_list = list(groups.values())
    else:
        group_list = [[idx] for idx in range(len(players))]

    # dp[k][s] = (best value, tuple of chosen indices) using exactly k players.
    dp = [[(NEG, None)] * (U + 1) for _ in range(roster + 1)]
    dp[0][0] = (0.0, ())
    for members in group_list:
        # Group knapsack: each member is evaluated against the state from BEFORE
        # this group (dp), writing into new_dp, so two members of the same group can
        # never both be selected. new_dp seeded with "take nobody from this group".
        new_dp = [row[:] for row in dp]
        for idx in members:
            pl = players[idx]
            # Ceil, never round: rounding $4,740 to 47 units understates the
            # real cost and can return a lineup a few dollars OVER the cap
            # (DK rejects it). Real DK salaries are even $100s, so exact there.
            su = -(-int(pl["salary"]) // 100)
            if su > U or su <= 0:
                continue
            pr = pl.get(key, pl["proj"])
            for k in range(roster - 1, -1, -1):
                row = dp[k]
                nrow = new_dp[k + 1]
                for s in range(U - su, -1, -1):
                    val, sel = row[s]
                    if val == NEG:
                        continue
                    if val + pr > nrow[s + su][0]:
                        nrow[s + su] = (val + pr, sel + (idx,))
        dp = new_dp
    best, bsel = NEG, None
    for s in range(U + 1):
        val, sel = dp[roster][s]
        if val > best:
            best, bsel = val, sel
    if bsel is None:
        return None
    return [players[i] for i in bsel]


def _set_values(players, objective, cv):
    """Set each player's optimizer value. 'projection' (cash) is the plain mean;
    'ceiling' (GPP) rewards upside; 'leverage' rewards upside the FIELD ignores.

    GPP must use each player's OWN ceiling -- a flat multiple of proj
    (proj*(1+cv)) scales every player identically, so the knapsack picks the exact
    same lineup and GPP looks no different from cash. UFC fighters and NASCAR
    drivers carry real per-player simulated ceilings (`ceil_proj`, the 90th-pct DK
    night), so a finisher with knockout power / a dominator candidate outranks a
    steady points-scorer of equal mean.

    'leverage' is the large-field GPP play: the same ceiling, discounted by
    projected ownership (~-0.7% of value per ownership point). Beating a
    100k-entry field requires being DIFFERENT and right -- a 25%-owned chalk
    ceiling play wins you a shared prize; the 5%-owned one wins you the top."""
    for p in players:
        ceil = p.get("ceil_proj") or p["proj"] * (1 + cv)
        if objective == "leverage":
            own = p.get("own") if p.get("own") is not None else 15.0
            p["value"] = ceil * (1.0 - 0.007 * own)
        elif objective == "ceiling":
            p["value"] = ceil
        elif objective == "confidence":
            # "Build me the slate we're most SURE of." Distinct from projection,
            # which happily rosters a 50/50 bout whose median outcome scores
            # well: in UFC the loser's night is mostly worthless, so certainty of
            # the WIN is what a cash-game lineup is buying.
            #
            # The projection already carries the blended win probability, so the
            # tilt here is deliberately gentle (a square root, not a second full
            # multiplication) and the rest is a trust discount: fade the picks
            # where our rating disagrees with the exchange, and the ones drawn
            # from almost no fight history. Unpriced bouts get a small haircut
            # because we have only one opinion instead of two.
            # An unpriced fighter goes through the SAME transform on our own win
            # probability, then takes a haircut for being a single opinion. It
            # must not skip the transform: a flat discount put an unpriced
            # coin-flip ABOVE a fighter the model and the market both liked,
            # because 0.90 beats sqrt(0.70) -- the two branches were not on the
            # same scale, and the objective quietly preferred ignorance.
            fw, lone = p.get("fair_win"), 1.0
            if fw is None:
                fw, lone = p.get("win_pct"), 0.90
            if fw is None:
                p["value"] = p["proj"] * 0.55      # no read at all
            else:
                m = ((max(0.0, min(100.0, fw)) / 100.0) ** 0.5) * lone
                if p.get("fades_market"):
                    m *= 0.75          # our read is the minority one
                if p.get("thin"):
                    m *= 0.85          # rated off almost nothing
                if p.get("defaulted"):
                    m *= 0.60          # we know nothing about this fighter
                p["value"] = p["proj"] * m
        else:
            p["value"] = p["proj"]


def _joint_score(rows, mults, objective, q=0.9):
    """A captain-mode lineup's score on its JOINT simulated points -- half the
    lineup's 90th percentile, half its median -- with the captain multiplier
    and (for leverage) the ownership discount applied per player. None when
    no row carries a simulated array; rows without one (constructors) count
    at their projection.

    Per-player ceilings do not add: at most one driver wins a race, so the
    sum of everyone's own 90th percentile is a total no single simulated race
    produces. Measured on Monza 2026 (the owner, on Gasly starting P1 in a
    slow car: "he'd have to stay 1st, or lose a point for each position he
    loses AND lose points for not being in 1st"): the old sum-of-ceilings
    read 340 for the Gasly-captain build against 332 for a Russell-captain
    one, while their JOINT 90th percentiles were 227 and 228 -- the same
    tail -- with the Gasly build 15 points lower on the mean and 18 lower at
    its 10th percentile. So the old score was ranking on a total no race
    produces. The median half of the blend is what prices the fade the
    captain's 1.5x multiplies as hard as the win.

    Honest about what this does NOT do: on the live Monza slate it did not
    unseat Gasly. Scored jointly, his build led the next one by 0.9 of 197
    (196.8 to 195.9), and across two draws of the same 3,000-sim race the
    order at the top changed -- Albon led one, Gasly the other, everything
    inside ~2%. The captain choice among the leaders is inside the sim's own
    noise, which the old score hid behind a number that looked decisive.
    Gasly's own read was never the bug: the sim had him finishing 10.8th on
    average with a 10th percentile of -22 points, and his 51-point ceiling
    (a win at Monza is 40 + laps led + classified, with zero place
    differential available from pole) is real and costs 8,400 against
    Russell's 62 at 18,000. Cash (max projection) captains Hamilton."""
    arrs = []
    for p, m in zip(rows, mults):
        w = m
        if objective == "leverage":
            own = p.get("own") if p.get("own") is not None else 15.0
            w *= (1.0 - 0.007 * own)
        arrs.append((p.get("arr"), w, float(p.get("proj") or 0.0)))
    lens = [len(a) for a, _w, _pj in arrs if a]
    if not lens:
        return None
    L = min(lens)
    tot = [0.0] * L
    for a, w, pj in arrs:
        if a:
            for i in range(L):
                tot[i] += w * a[i]
        else:
            c = w * pj
            for i in range(L):
                tot[i] += c
    tot.sort()
    return 0.5 * tot[int(q * (L - 1))] + 0.5 * tot[(L - 1) // 2]


def dfs_showdown(players, cap, objective, cv, flex_count=5, exclusive_group=None):
    """Captain (1.5x salary + 1.5x points) + flex lineup. Tries each player as
    captain and knapsacks the rest. `exclusive_group` forbids co-rostering players
    in the same group (e.g. both fighters of a UFC bout) -- including the captain."""
    seen = {}
    for p in players:  # dedupe by name (showdown CSVs list CPT + FLEX); keep base salary
        if p["name"] not in seen or p["salary"] < seen[p["name"]]["salary"]:
            seen[p["name"]] = p
    pool = list(seen.values())
    _set_values(pool, objective, cv)
    joint = objective in ("ceiling", "leverage") and any(p.get("arr") for p in pool)
    best = None
    for i, capt in enumerate(pool):
        cap_sal = capt["salary"] * 1.5
        rem = cap - cap_sal
        if rem < 0:
            continue
        rest = pool[:i] + pool[i + 1:]
        if exclusive_group is not None:        # drop the captain's group-mates from the flex
            cg = exclusive_group(capt)
            if cg:
                rest = [p for p in rest if exclusive_group(p) != cg]
        flex = dfs_optimize(rest, flex_count, int(rem), exclusive_group=exclusive_group)
        if not flex:
            continue
        score = capt["value"] * 1.5 + sum(p["value"] for p in flex)
        if joint:
            js = _joint_score([capt] + flex, [1.5] + [1.0] * len(flex), objective)
            score = js if js is not None else score
        if best is None or score > best[0]:
            best = (score, capt, flex)
    if not best:
        return None
    _, capt, flex = best
    cap_row = {"name": capt["name"], "salary": capt["salary"] * 1.5,
               "proj": capt["proj"] * 1.5, "captain": True}
    return [cap_row] + [{**p, "captain": False} for p in flex]


def _f1_showdown(players, cap, objective, cv):
    """DraftKings F1 Captain Mode: exactly 1 captain (a DRIVER at 1.5x cost & 1.5x
    points), 4 more drivers, and 1 constructor, under the cap. The CSV lists each
    driver twice -- a CPT row (already 1.5x salary) and a D row -- plus CNSTR rows;
    the generic knapsack ignored all that and just grabbed the six highest-value
    slots (which were constructors). This builds the real roster shape."""
    cpt = [p for p in players if p.get("roster_pos") == "CPT"]
    drv = [p for p in players if p.get("roster_pos") == "D"]
    con = [p for p in players if p.get("roster_pos") == "CNSTR"]
    if not cpt or len(drv) < 4 or not con:
        return None
    _set_values(players, objective, cv)
    # GPP objectives score the captain and constructor on the lineup's joint
    # distribution (_joint_score); the four flex drivers are still knapsacked
    # on their own values under what the pair leaves of the cap.
    joint = objective in ("ceiling", "leverage") and any(d.get("arr") for d in drv)
    best = None
    for c in cpt:
        if c["salary"] > cap:
            continue
        cval = c["value"] * 1.5                       # captain scores 1.5x
        pool = [d for d in drv if d["name"] != c["name"]]
        for k in con:
            rem = cap - c["salary"] - k["salary"]
            if rem < 0:
                continue
            # DK F1: a single team can contribute at most 2 roster spots, and you
            # can't pair both of a team's drivers WITH that team's constructor
            # (that's 3). So when we take constructor k, the driver pool may hold at
            # most one driver from k's team once the captain is counted.
            kteam = k.get("team")
            kpool = pool
            if kteam:
                allow = 0 if c.get("team") == kteam else 1
                kt = sorted((d for d in pool if d.get("team") == kteam),
                            key=lambda d: -d["value"])
                if len(kt) > allow:
                    drop = {id(d) for d in kt[allow:]}
                    kpool = [d for d in pool if id(d) not in drop]
            four = dfs_optimize(kpool, 4, int(rem))   # best 4 drivers under what's left
            if not four:
                continue
            score = cval + k["value"] + sum(d["value"] for d in four)
            if joint:
                js = _joint_score([c] + four + [k], [1.5] + [1.0] * (len(four) + 1), objective)
                score = js if js is not None else score
            if best is None or score > best[0]:
                best = (score, c, k, four)
    if not best:
        return None
    _, c, k, four = best
    cap_row = {**c, "captain": True, "proj": c["proj"] * 1.5}
    return [cap_row] + [{**d, "captain": False} for d in four] + [{**k, "captain": False}]


def dfs_sim(lineup, n=20000, cv=0.55):
    """Monte Carlo a lineup's total DK points.

    When players carry `arr` (per-sim DK samples from the race/fight simulator,
    index-aligned so entry i is the SAME simulated race/card), the lineup is
    scored by replaying those JOINT outcomes: only one driver wins any given
    race, the big one wrecks several of your cars at once, and exactly one
    fighter per bout banks the win bonus. Six players can no longer all hit
    their 90th percentile in the same world — the old independent-gaussian draw
    let them, which inflated every ceiling and win%. Players without samples
    (e.g. a driver the sim doesn't know) keep an independent gaussian."""
    arrs = [(p.get("arr"), p) for p in lineup]
    have = [a for a, _ in arrs if a]
    totals = []
    if have:
        L = min(len(a) for a in have)
        iters = min(n, max(L, 1) * 4)             # resample the joint worlds
        for _ in range(iters):
            i = random.randrange(L)
            t = 0.0
            for a, p in arrs:
                if a:
                    t += a[i % len(a)]
                else:
                    t += max(0.0, random.gauss(p["proj"], p["proj"] * cv))
            totals.append(t)
    else:
        for _ in range(n):
            t = 0.0
            for _a, p in arrs:
                t += max(0.0, random.gauss(p["proj"], p["proj"] * cv))
            totals.append(t)
    totals.sort()
    m = len(totals)
    def pct(q): return round(totals[min(m - 1, int(q * m))], 1)
    return {"floor": pct(0.1), "median": pct(0.5), "ceiling": pct(0.9),
            "max": round(totals[-1], 1), "n": m,
            "correlated": bool(have)}


# ---- Projected ownership + portfolio + large-field contest sim (generic) ----
def _estimate_ownership(players, roster, sport=None):
    """Rough projected FIELD ownership (% of lineups that roster a player) from
    points-per-$1k value: chalk (high value) gets rostered a lot. Softmax over
    value, scaled so total ownership ~ roster*100 (each lineup holds `roster`
    players). Sport-aware: the NASCAR field chases obvious place-differential
    plays (fast car buried deep), the UFC field over-rosters favorites — the
    exact behaviors leverage lineups fade. Not an external feed, but a sound
    model of what the field will do."""
    for p in players:
        p["_val"] = (p.get("proj") or 0.0) / max(1.0, p["salary"] / 1000.0)
        if sport in ("nascar", "f1"):
            pd = p.get("pd_adj") or 0.0
            if pd > 3:                      # visible PD play -> the field piles in
                p["_val"] *= 1.0 + min(0.35, 0.03 * pd)
        elif sport == "ufc":
            wp = p.get("win_pct")
            if wp is not None:              # favorites get over-rostered
                p["_val"] *= 0.70 + 0.006 * wp
    mx = max((p["_val"] for p in players), default=1.0) or 1.0
    raw = {p["name"]: math.exp(2.4 * (p["_val"] / mx - 1.0)) for p in players}
    tot = sum(raw.values()) or 1.0
    for p in players:
        p["own"] = round(max(0.3, min(75.0, 100.0 * roster * raw[p["name"]] / tot)), 1)


def _field_lineup(players, roster, cap, rng, exclusive_group=None, tries=12):
    """One ownership-weighted valid field lineup (list of player dicts) or None."""
    w = [max(0.1, p.get("own", 1.0)) for p in players]
    idxs = list(range(len(players)))
    for _ in range(tries):
        chosen, groups, sal, avail = [], set(), 0.0, list(idxs)
        while len(chosen) < roster and avail:
            i = rng.choices(avail, weights=[w[j] for j in avail])[0]
            avail.remove(i)
            p = players[i]
            g = exclusive_group(p) if exclusive_group else None
            if sal + p["salary"] <= cap and (not g or g not in groups):
                chosen.append(p); sal += p["salary"]
                if g:
                    groups.add(g)
        if len(chosen) == roster:
            return chosen
    return None


def _leverage_lineup(players, roster, cap, cv, exclusive_group, rng=None):
    """The large-field GPP build: generate a spread of near-ceiling lineups
    (value-jittered knapsack restarts), then pick the one with the best
    ceiling x ownership-leverage tradeoff AT THE LINEUP LEVEL. A per-player
    value discount often just re-picks the chalk (the chalk IS the ceiling);
    choosing between whole builds is how you actually end up different-and-right
    in a 100k field. Falls back to the straight ceiling lineup if nothing
    lower-owned comes close. `rng` (a random.Random) makes the jittered restarts
    reproducible; None is the module's own generator, as the button has always used."""
    cands = _portfolio(players, roster, cap, "ceiling", cv,
                       n_lineups=20, max_exposure=100.0, min_uniq=1,
                       exclusive_group=exclusive_group, rng=rng)
    if not cands:
        return None

    def score(ln):
        ceil = sum(p.get("ceil_proj") or p["proj"] * (1 + cv) for p in ln)
        avg_own = sum(p.get("own", 15.0) or 15.0 for p in ln) / max(1, len(ln))
        return ceil * (1.0 - 0.009 * avg_own)
    return max(cands, key=score)


def _portfolio(players, roster, cap, objective, cv, n_lineups, max_exposure,
               min_uniq, exclusive_group, rng=None):
    """Build up to `n_lineups` diverse lineups: value-perturbed knapsack restarts,
    an exposure cap (no player in more than max_exposure% of lineups) and a
    uniqueness floor (each lineup differs from the others by >= min_uniq)."""
    _set_values(players, objective, cv)
    base = {p["name"]: p["value"] for p in players}
    max_count = max(1, int(round(max_exposure / 100.0 * n_lineups)))
    chosen, exposure = [], {}
    for attempt in range(n_lineups * 25):
        if len(chosen) >= n_lineups:
            break
        pool = [p for p in players if exposure.get(p["name"], 0) < max_count]
        for p in pool:                       # perturb values to force diversity
            jitter = 1.0 if attempt == 0 else (0.80 + 0.40 * (rng or random).random())
            p["value"] = base[p["name"]] * jitter
        lu = dfs_optimize(pool, roster, cap, exclusive_group=exclusive_group)
        if not lu:
            break
        key = frozenset(p["name"] for p in lu)
        if any(len(key & frozenset(p["name"] for p in c)) > roster - min_uniq for c in chosen):
            continue
        chosen.append(lu)
        for p in lu:
            exposure[p["name"]] = exposure.get(p["name"], 0) + 1
    for p in players:                        # restore clean values
        p["value"] = base[p["name"]]
    return chosen


def _field_hash(field):
    """A fingerprint of the sampled opponent field (lists of names), so the
    seed's effect on a run is checkable: same seed, same field."""
    import hashlib
    return hashlib.sha1("|".join(sorted(",".join(sorted(f)) for f in field))
                        .encode()).hexdigest()[:12]


def _dk_payout_table(tiers, contest_size=None):
    """(payout(rank), places_paid, first, pool) from DraftKings' own payout
    table (dk.contest_detail's `payouts`: [{from, to, prize}]), or None when
    the table is missing or malformed. A copy of nfl_dfs.payout_table, line
    for line (guard UP1 holds the two equal): the UFC / racing builder imports
    only this module, and importing nfl_dfs costs a web worker ~9 MB (measured
    2026-12-16). The UFC builder priced every GPP off mlb_dfs._gpp_curve --
    20% of the field paid on a fitted power law -- even when the tab had sent
    DraftKings' own table for the contest picked (handoff 9.1: the card's
    paid count and its ROI were the curve's, never the contest's)."""
    import bisect
    rows = []
    for t in tiers or []:
        try:
            lo, hi, pr = int(t["from"]), int(t["to"]), float(t["prize"])
        except (KeyError, TypeError, ValueError):
            return None
        if lo < 1 or hi < lo or pr < 0:
            return None
        if pr > 0:
            rows.append((lo, hi, pr))
    if not rows:
        return None
    rows.sort()
    for (a_lo, a_hi, _a), (b_lo, _b_hi, _b) in zip(rows, rows[1:]):
        if b_lo <= a_hi:
            return None                       # overlapping tiers: not a table we can trust
    places = rows[-1][1]
    if contest_size and places > int(contest_size):
        return None
    starts = [r[0] for r in rows]

    def payout(r):
        i = bisect.bisect_right(starts, int(r)) - 1
        if i < 0:
            return 0.0
        lo, hi, pr = rows[i]
        return pr if lo <= int(r) <= hi else 0.0
    pool = sum((hi - lo + 1) * pr for lo, hi, pr in rows)
    return payout, places, payout(1), pool


# The same readability rule as nfl_dfs.resolution (its _READ_MIN and
# _ROI_UNREAD_MAX, both round floors set before any measurement): a finishing
# line is READ off the sampled field only when at least 10 sampled lineups sit
# above it; past that it is the fitted normal curve's thin tail. ROI is readable
# when no more than 10% of the prize money is paid above the deepest line read.
_READ_MIN = 10
_ROI_UNREAD_MAX = 0.10


def _resolution(sample, C, places, payout, pool):
    """What a `sample`-lineup field can say about a C-entry contest (the
    figures of nfl_dfs.resolution, with this builder's own note): {sample,
    entries, per_sample, best_rank_read, win, top1, cash, roi,
    prize_above_share, note}. Each flag is True when that figure is read off
    the field rather than off the normal curve's tail."""
    sample = max(1, int(sample or 0))
    C = max(2, int(C))
    r_read = _READ_MIN * C / float(sample)
    k = min(int(places), int(math.ceil(r_read)) - 1)
    above = sum(payout(r) for r in range(1, k + 1)) if k >= 1 else 0.0
    share = above / pool if pool else 0.0
    out = {"sample": sample, "entries": C, "per_sample": round(C / float(sample), 1),
           "best_rank_read": max(1, int(math.ceil(r_read))),
           "win": r_read <= 1.0, "top1": r_read <= 0.01 * C, "cash": r_read <= places,
           "roi": share <= _ROI_UNREAD_MAX, "prize_above_share": round(share, 3)}
    if not out["roi"] or not out["win"]:
        out["note"] = (f"{sample:,} sampled lineups against {C:,} entries: one sampled lineup stands for "
                       f"{C / float(sample):,.0f} real ones, so the field is read down to rank "
                       f"{out['best_rank_read']:,} and no higher. "
                       + ("First place cannot be read off it" if not out["win"] else "")
                       + (f"{' and ' if not out['win'] else ''}{100 * share:.0f}% of the prize money is paid "
                          f"above that line, so the ROI cannot either" if not out["roi"] else "")
                       + ".")
    return out


# Every UFC / racing contest figure is a model output: the UFC DFS projection
# correlates 0.277 with the real points (the book's win chance alone 0.450,
# research/reports/ufc_deep_dive.md) and no contest sim here has been checked
# against a real contest's results. Stamped on every answer (handoff 9.1).
CONTEST_VALIDATION = ("not validated: the field, the score fit and the projections are modelled and no "
                      "figure here has been checked against a real contest's results")


def _contest_sim(your_lineups, players, roster, cap, cv, contest="gpp", entry_fee=1.0,
                 contest_size=None, prize_pool=None, first_prize=None,
                 exclusive_group=None, n_iter=400, field_n=500, seed=None,
                 ref_total=None, field_dk_rules=False, payouts=None):
    """Win% / cash% / ROI for lineups in a contest of ANY size. Ownership-weighted
    sample field + analytic extrapolation to the real entry count with a top-heavy
    payout curve -- the same approach as the MLB contest sim, generalized to
    projection-based sports (players scored independently, no stacks). `seed`
    draws a different opponent field (the sample-noise measurement,
    dfs_backtest.run_sample); the default is the fixed field every build uses."""
    import statistics
    import mlb_dfs
    rng = random.Random(1234 if seed is None else seed)
    # A real GPP field isn't dart throwers: most entrants optimize against the
    # same public projections, so field lineups cluster near the optimum. Keep
    # only sampled lineups projecting >= ~84% of the slate's projection optimum
    # -- without this floor the model "beats" 14,000 random rosters and prints
    # fantasy ROI. `ref_total` is that optimum under DraftKings' rules: the floor
    # used to be 84% of YOUR best build, so a different lineup drew a different
    # field and two lineups were compared against different opponents (an
    # outside review, 2026-12-03). With `field_dk_rules` the field is drawn under
    # DraftKings' rules too: a house rule (UFC's one fighter a bout) binds OUR
    # entries, never the public's -- UFC 331's real field could roster Van AND
    # Pantoja. A caller without the optimum keeps the old floor.
    ref = ref_total if ref_total else max(sum(p["proj"] for p in ln) for ln in your_lineups)
    floor_q = 0.84 * ref
    fgroup = None if field_dk_rules else exclusive_group
    field, attempts = [], 0
    while len(field) < field_n and attempts < field_n * 40:
        attempts += 1
        fl = _field_lineup(players, roster, cap, rng, fgroup)
        if fl and sum(p["proj"] for p in fl) >= floor_q:
            field.append([p["name"] for p in fl])
    if len(field) < 20:                      # thin pool -> relax the sharpness floor
        for _ in range(field_n * 5):
            fl = _field_lineup(players, roster, cap, rng, fgroup)
            if fl:
                field.append([p["name"] for p in fl])
            if len(field) >= field_n:
                break
    if len(field) < 20:
        return None
    by = {p["name"]: p for p in players}
    C = max(2, int(contest_size or (len(field) + 1)))
    # DraftKings' own table for the contest the tab picked, when it came with
    # the build (a double-up's table is flat: every paid place the same prize,
    # priced through the tiers like any other); else the modelled rules
    tab = _dk_payout_table(payouts, C) if payouts else None
    if tab:
        payout, places, first, pool = tab
        du = None
        contest_kind = "table"
    else:
        pool = float(prize_pool) if prize_pool else entry_fee * C * 0.85
        if contest == "double_up":
            places = max(1, int(round(0.45 * C)))
            du = pool / places
            payout, first = (lambda r: du if r <= places else 0.0), du
        else:
            du = None
            first = float(first_prize) if first_prize else 0.20 * pool
            payout, places = mlb_dfs._gpp_curve(C, pool, first, entry_fee)
        contest_kind = contest
    grid = mlb_dfs._rank_grid(places)
    ncdf, npdf = mlb_dfs._ncdf, mlb_dfs._npdf
    your = [[p["name"] for p in ln] for ln in your_lineups]
    stats = [{"win": 0.0, "cash": 0.0, "ret": 0.0} for _ in your]
    # Shared joint-sample length (players with per-sim arrays from the race/fight
    # simulator). Each contest iteration picks ONE simulated world and scores
    # your lineups AND the whole field in it — the same crashes, the same winner.
    arr_lens = [len(p["arr"]) for p in by.values() if p.get("arr")]
    L = min(arr_lens) if arr_lens else 0
    for _ in range(n_iter):
        i = rng.randrange(L) if L else 0
        sc = {}
        for nm, p in by.items():
            a = p.get("arr")
            if a:
                sc[nm] = a[i % len(a)]
            else:
                sc[nm] = max(0.0, rng.gauss(p["proj"], (p["proj"] or 1.0) * cv))
        fs = [sum(sc.get(nm, 0.0) for nm in fl) for fl in field]
        mu = statistics.fmean(fs)
        sd = statistics.pstdev(fs) or 1.0
        for li, names in enumerate(your):
            ys = sum(sc.get(nm, 0.0) for nm in names)
            q = max(1e-12, min(1.0, 1.0 - ncdf((ys - mu) / sd)))
            st = stats[li]
            st["win"] += math.exp((C - 1) * math.log(1.0 - q)) if q < 1.0 else 0.0
            mr = 1.0 + (C - 1) * q
            sr = math.sqrt(max(1e-9, (C - 1) * q * (1.0 - q)))
            st["cash"] += ncdf((places - mr) / sr)
            if contest_kind == "double_up":
                st["ret"] += du * ncdf((places - mr) / sr)
            else:
                ev = first * (math.exp((C - 1) * math.log(1.0 - q)) if q < 1.0 else 0.0)
                for r, wd in grid:
                    ev += payout(r) * npdf((r - mr) / sr) / sr * wd
                st["ret"] += ev
    out = []
    for st in stats:
        ret = st["ret"] / n_iter
        out.append({"win_pct": round(100 * st["win"] / n_iter, 4),
                    "cash_pct": round(100 * st["cash"] / n_iter, 1),
                    "roi_pct": round(100 * (ret - entry_fee) / entry_fee, 1),
                    "avg_return": round(ret, 2)})
    best = max(range(len(out)), key=lambda i: out[i]["roi_pct"]) if out else None
    return {"entries": C, "iterations": n_iter, "sample_size": len(field),
            "field_hash": _field_hash(field),
            "contest": contest, "entry_fee": entry_fee, "prize_pool": round(pool),
            "first_prize": round(first), "places_paid": places,
            "payouts_from": "draftkings" if tab else "model",
            "resolved": _resolution(len(field), C, places, payout, pool),
            "validation": CONTEST_VALIDATION,
            "lineups": out, "best_lineup_index": best}


# ---- UFC: three builders on one set of inputs (an outside review, 2026-12-03) ----
# The review's UFC 331 replay: the builder's one-fighter-a-bout rule (ours, not
# DraftKings') kept Van + Pantoja out of the max-projection lineup (440.1
# projected, 262.97 real by ESPN's box) where DraftKings' rules built it (459.1,
# 467.07). One card is one card -- the ownership-led lineup did better WITH the
# rule -- so nothing changes the builder: before each card's lock every version
# is frozen on the SAME salaries, projections, simulated fights and field, and
# graded off ESPN's box (dfslog) and, when the owner sends it, the standings.
UFC_CMP_FIELD_N = 400        # field lineups (DraftKings' rules, 84% of the optimum)
UFC_CMP_CANDS = 40           # jittered knapsack restarts a candidate family
UFC_CMP_CASH = 0.45          # a double-up pays about the top 45%
UFC_CMP_TOP = 0.01           # a tournament's top 1%


def _cmp_candidates(players, roster, cap, house, rng, n):
    """Distinct lineups from four families -- max projection and max ceiling,
    with and without the one-fighter-a-bout rule -- each one exact knapsack
    and n - 1 restarts on values jittered +/-20% off this seeded generator
    (_portfolio jitters off the global one, which no capture could replay)."""
    seen, out = set(), []
    for base in ("proj", "ceil_proj"):
        for grp in (house, None):
            for k in range(n):
                for p in players:
                    v = p.get(base) if p.get(base) is not None else p["proj"]
                    p["_cmp_v"] = v * (1.0 if k == 0 else 0.8 + 0.4 * rng.random())
                lu = dfs_optimize(players, roster, cap, key="_cmp_v", exclusive_group=grp)
                if lu:
                    key = frozenset(p["name"] for p in lu)
                    if key not in seen:
                        seen.add(key)
                        out.append(sorted(p["name"] for p in lu))
    for p in players:
        p.pop("_cmp_v", None)
    return out


def _cmp_worlds(players, seed):
    """({name: [points]}, {name: [points]}): two DISJOINT sets of simulated fights.

    Each bout's ORIGINAL simulations (a fighter's `_ufc_raw`, from apply_ufc) are split even / odd FIRST, and each
    half is then resampled to the bout's market win chance from its own fights only -- the board's `blend_arr` is
    resampled with replacement over all of them, so splitting it afterwards let the evaluation half reuse fights
    the selection half had seen (215 of 500 on Van-Pantoja, the outside review). Both fighters of a bout take the
    same draws; each half is shuffled per bout so unrelated bouts stay independent. A fighter with no raw arrays
    (an unmatched name) scores his projection in every fight; a pool carrying only `arr` (already unresampled)
    is split even / odd as it stands. (None, None) with fewer than 200 simulated fights."""
    rng = random.Random(seed + 7)
    raw = [p for p in players if p.get("_ufc_raw")]
    if raw:
        bouts = {}
        for p in raw:
            bouts.setdefault(p["_ufc_raw"]["bout"], []).append(p)
        n = min(len(p["_ufc_raw"]["dk"]) for p in raw)
        if n < 200:
            return None, None
        out = ({}, {})
        for _b, ps in sorted(bouts.items(), key=lambda t: str(t[0])):
            r0 = ps[0]["_ufc_raw"]
            won = r0["won"]
            for half in (0, 1):
                idx = list(range(half, n, 2))
                t = r0.get("target")
                w = [i for i in idx if won[i]]
                lo = [i for i in idx if not won[i]]
                if t is not None and w and lo:
                    k = max(0, min(len(idx), int(round(len(idx) * t / 100.0))))
                    idx = ([w[rng.randrange(len(w))] for _ in range(k)]
                           + [lo[rng.randrange(len(lo))] for _ in range(len(idx) - k)])
                    rng.shuffle(idx)
                for p in ps:
                    # on the same scale as `proj` and `arr`: dfslog.adjust scales those by the look-back's factor
                    fac = float(p.get("lookback_factor") or 1.0)
                    out[half][p["name"]] = [float(p["_ufc_raw"]["dk"][i]) * fac for i in idx]
        m = len(range(0, n, 2)), len(range(1, n, 2))
    else:
        lens = [len(p["arr"]) for p in players if p.get("arr")]
        if not lens or min(lens) < 200:
            return None, None
        n = min(lens)
        out = ({}, {})
        for p in players:
            if p.get("arr"):
                out[0][p["name"]] = [float(p["arr"][i]) for i in range(0, n, 2)]
                out[1][p["name"]] = [float(p["arr"][i]) for i in range(1, n, 2)]
        m = len(range(0, n, 2)), len(range(1, n, 2))
    for p in players:
        for half in (0, 1):
            out[half].setdefault(p["name"], [float(p.get("proj") or 0.0)] * m[half])
    return out


# dfs_build's cv for UFC ({"nascar": 0.5, "f1": 0.5, "ufc": 0.6}): the buttons' ceiling fallback, held equal by UD9
UFC_CMP_CV = 0.6


def ufc_compare(players, roster=6, cap=50000, seed=1234, field_n=None, n_cands=None):
    """The UFC classic builders side by side on ONE set of inputs.

    house_proj   the builder as it is: max projection, one fighter a bout
    dk_proj      the same under DraftKings' rules only (opponents allowed)
    joint_cash   of ~160 candidate lineups (_cmp_candidates), the one that
                 beats the field's cash line (its top 45%) in the most simulated
                 fights -- the six fighters scored TOGETHER, fight by fight
    joint_top1   the same for the field's top 1%
    btn_*        the builder's four dropdown buttons -- Cash, GPP (max ceiling),
                 GPP leverage, Most confident -- each built exactly as dfs_build
                 builds one lineup (leverage on a saved seed)

    The worlds are the board's simulated fights (each fighter's `arr`: a bout's
    two fighters share a draw, bouts are independent). The field is drawn once,
    under DraftKings' rules, floored at 84% of the projection optimum, and every
    version is scored against it. The joint picks are chosen on the EVEN worlds
    and every version is reported on the ODD ones, which no choice saw. Returns
    None without simulated fights."""
    field_n = field_n or UFC_CMP_FIELD_N
    n_cands = n_cands or UFC_CMP_CANDS
    import hashlib
    import json
    by = {p["name"]: p for p in players}
    V_sel, V_eval = _cmp_worlds(players, seed)
    if V_sel is None:
        return None
    house = (lambda p: p.get("game"))
    a = dfs_optimize(players, roster, cap, key="proj", exclusive_group=house)
    b = dfs_optimize(players, roster, cap, key="proj")
    if not a or not b:
        return None
    rng = random.Random(seed)
    floor_q = 0.84 * sum(p["proj"] for p in b)
    field, tries = [], 0
    while len(field) < field_n and tries < field_n * 40:
        tries += 1
        fl = _field_lineup(players, roster, cap, rng, None)
        if fl and sum(p["proj"] for p in fl) >= floor_q:
            field.append(sorted(p["name"] for p in fl))
    if len(field) < 50:
        return None
    def scores(V, names):
        return [sum(t) for t in zip(*(V[n] for n in names))]
    nf = len(field)
    i_cash = min(nf - 1, int((1.0 - UFC_CMP_CASH) * nf))
    i_top = min(nf - 1, int((1.0 - UFC_CMP_TOP) * nf))

    def lines(V):
        F = [scores(V, f) for f in field]
        cash, top = [], []
        for i in range(len(F[0])):
            col = sorted(f[i] for f in F)
            cash.append(col[i_cash])
            top.append(col[i_top])
        return cash, top
    cash_sel, top_sel = lines(V_sel)
    cash_ev, top_ev = lines(V_eval)

    def rate(sc, line):
        return sum(1 for a_, b_ in zip(sc, line) if a_ > b_) / len(line)
    cands = _cmp_candidates(players, roster, cap, house, random.Random(seed + 1), n_cands)
    scored = [(names, scores(V_sel, names)) for names in cands]
    proj = lambda names: sum(by[n]["proj"] for n in names)              # noqa: E731
    best_cash = max(scored, key=lambda t: (rate(t[1], cash_sel), proj(t[0])))
    best_top = max(scored, key=lambda t: (rate(t[1], top_sel), proj(t[0])))

    def report(names):
        sc = scores(V_eval, names)                        # every version on the SAME evaluation fights
        games = [by[n].get("game") for n in names]
        return {"names": sorted(names), "salary": int(sum(by[n]["salary"] for n in names)),
                "proj": round(proj(names), 1),
                "same_bout_pairs": sum(1 for g in set(games) if g and games.count(g) > 1),
                "fresh": {"cash_pct": round(100 * rate(sc, cash_ev), 1),
                          "top1_pct": round(100 * rate(sc, top_ev), 1),
                          "mean": round(sum(sc) / len(sc), 1)}}
    sig = hashlib.sha256(json.dumps(sorted((p["name"], p["salary"], round(float(p["proj"]), 2), p.get("game"))
                                           for p in players)).encode()).hexdigest()[:16]
    versions = {"house_proj": report([p["name"] for p in a]),
                "dk_proj": report([p["name"] for p in b]),
                "joint_cash": report(best_cash[0]),
                "joint_top1": report(best_top[0])}
    # The builder's own four buttons (an outside review, 2026-12-04: the comparison held only Cash of the owner's
    # four dropdown choices, so it could not say how the buttons do head to head). Each is built by the very path
    # dfs_build takes for ONE lineup -- the same cv (0.6, dfs_build's UFC figure), the same one-fighter-a-bout
    # group -- on COPIES of the same players (their values never touch the four above), and read on the same
    # evaluation fights against the same field. Leverage's jittered restarts run on their own seeded generator,
    # saved, so its lineup can be rebuilt exactly; the button itself keeps the module's generator.
    lev_seed = seed + 2
    for ver, obj in (("btn_cash", "projection"), ("btn_ceiling", "ceiling"),
                     ("btn_leverage", "leverage"), ("btn_confident", "confidence")):
        pc = [dict(p) for p in players]
        if obj == "leverage":
            lu = _leverage_lineup(pc, roster, cap, UFC_CMP_CV, house, rng=random.Random(lev_seed))
        else:
            _set_values(pc, obj, UFC_CMP_CV)
            lu = dfs_optimize(pc, roster, cap, exclusive_group=house)
        if lu:
            versions[ver] = report([p["name"] for p in lu])
    return {"versions": versions, "button_leverage_seed": lev_seed,
            "field_hash": _field_hash(field), "field_n": nf, "worlds": len(cash_sel) + len(cash_ev),
            "worlds_select": len(cash_sel), "worlds_eval": len(cash_ev), "candidates": len(cands),
            "inputs_sig": sig, "seed": seed,
            "note": "each bout's simulated fights split in two BEFORE resampling to Kalshi's win chance: the joint "
                    "picks are chosen on one half, every version is read on the other"}


def _reblend_bout(fa, fb, seed=0):
    """Move a bout's DK samples onto the Kalshi-BLENDED win probability.

    ufc_prices.attach already computes `fair_win` -- since 2026-12-03 Kalshi's
    own de-vigged price at model weight 0 (ufc_prices.MODEL_WEIGHT; before, our
    power rating blended in at the ~0.1 it had "earned"). The rating loses to
    the close, and the deep dive measured the sim's branches reweighted to the
    book's win probability ahead of the raw projection (research/reports/
    ufc_deep_dive.md B.5). Every other UFC surface used that number; DFS did
    not, so the builder was rostering fighters off a raw power rating the rest
    of the app had already decided to distrust.

    Reweighting the mean would be wrong here: DK scoring is not linear in win
    probability -- the win bonus, the finish bonus and the round bonus all live
    in the winning branch. So instead RESAMPLE the bout, drawing win-branch and
    loss-branch samples in the blended proportion. Because both fighters' arrays
    are index-aligned (entry i is the same simulated fight), applying one index
    list to both preserves the joint structure the contest sim depends on:
    exactly one fighter still cashes the win bonus in any given sample.
    """
    aw = fa.get("won_arr")                # B's outcomes are A's complement
    aa, ba = fa.get("dk_arr"), fb.get("dk_arr")
    if not (aw and aa and ba) or len(aw) != len(aa) or len(aa) != len(ba):
        return False
    target = fa.get("fair_win")
    if target is None or fa.get("kalshi_cents") is None:
        return False
    win_idx = [i for i, w in enumerate(aw) if w]
    loss_idx = [i for i, w in enumerate(aw) if not w]
    if not win_idx or not loss_idx:
        return False                      # a branch the sim never produced
    n = len(aa)
    n_win = max(0, min(n, int(round(n * (target / 100.0)))))
    rng = random.Random(seed)
    idx = ([win_idx[rng.randrange(len(win_idx))] for _ in range(n_win)]
           + [loss_idx[rng.randrange(len(loss_idx))] for _ in range(n - n_win)])
    # The list above is every win draw, then every loss draw. dfs_sim and
    # _contest_sim score a lineup by picking ONE index across every fighter on
    # the card, so an ordering shared by every bout (wins first) is read as a
    # joint world in which every A-side wins together: on independent
    # synthetic bouts the blended arrays showed a large positive cross-bout
    # correlation where the unblended arrays sat at zero (measured 2026-09-19,
    # research/reports/ufc_331_receipt.md). Shuffling the list once per bout,
    # and applying the SAME shuffled list to both fighters, keeps the
    # within-bout pairing (entry k is still one fight, exactly one side banks
    # the win) and returns unrelated bouts to independence.
    rng.shuffle(idx)
    for f, arr in ((fa, aa), (fb, ba)):
        res = [arr[i] for i in idx]
        s = sorted(res)
        q = lambda t: s[min(len(s) - 1, int(t * len(s)))]
        f["blend_proj"] = round(sum(s) / len(s), 1)
        f["blend_ceil"] = round(q(0.9), 1)
        f["blend_floor"] = round(q(0.1), 1)
        f["blend_arr"] = [round(v, 1) for v in res]
    return True


def apply_ufc(players):
    """UFC DFS: replace each fighter's CSV projection with OUR fight-simulator
    projection (win prob + method/round -> DraftKings points), BLENDED with the
    live Kalshi price. Non-blocking — the board computes in the background on a
    cold start, falling back to the CSV numbers until it's ready, then upgrading
    on the next build."""
    try:
        import ufc_sim
        board = ufc_sim.board()
    except Exception as e:
        return {"available": False, "reason": f"fight sim failed: {e}"}
    if not board:
        return {"available": False,
                "reason": "fighter sim warming up (rating every fighter from history) - using CSV projections; rerun in ~1 min"}
    # Hang live Kalshi prices, the blended fair win % and the edge off the board.
    # Best-bets, the fight board, the combo maker and the prediction logger all
    # already did this; the DFS builder was the one surface still running on the
    # unblended rating.
    priced = blended = 0
    try:
        import ufc_prices
        ufc_prices.attach(board)
        for i, bt in enumerate(board.get("bouts", [])):
            if bt["a"].get("kalshi_cents") is not None:
                priced += 1
            if _reblend_bout(bt["a"], bt["b"], seed=i):
                blended += 1
    except Exception as _e:
        errlog.note("SIM-apply_ufc", _e)
    # Full name first; a last name only when ONE fighter on the card carries it.
    # 2026-12-05's card held Mairon Santos and Gabriel Santos in different
    # bouts: with a first-come last-name key, one DraftKings spelling
    # difference gave a fighter the other man's projection and samples.
    idx, by_last, bout_of = {}, {}, {}
    for bi, bt in enumerate(board.get("bouts", [])):
        for side in ("a", "b"):
            f = bt[side]
            bout_of[id(f)] = bi
            nm = _norm_name(f["name"])
            idx[nm] = f
            if nm:
                by_last.setdefault(nm.split()[-1], []).append(f)
    by_last = {k: v[0] for k, v in by_last.items() if len(v) == 1}
    matched = 0
    for p in players:
        pn = _norm_name(p["name"])
        f = idx.get(pn) or (by_last.get(pn.split()[-1]) if pn else None)
        if f:
            # the bout's ORIGINAL simulated fights, unresampled, for ufc_compare: it splits them in two BEFORE
            # resampling to the market, so the half that chooses and the half that scores never share a fight
            # (the outside review's check: blend_arr resamples with replacement, so an even/odd split of it put
            # 215 of 500 evaluation draws on a fight the selection half had already used)
            if f.get("dk_arr") and f.get("won_arr"):
                p["_ufc_raw"] = {"bout": bout_of.get(id(f)), "dk": f["dk_arr"], "won": f["won_arr"],
                                 "target": f.get("fair_win") if f.get("kalshi_cents") is not None else None}
            p["base_proj"] = p["proj"]
            # The Kalshi-blended board when the fight is priced, the raw sim
            # when it isn't (an unlisted prelim still gets a projection).
            p["proj"] = f.get("blend_proj", f["proj"])
            p["ceil_proj"] = f.get("blend_ceil", f["ceil"])
            p["floor_proj"] = f.get("blend_floor", f.get("floor"))
            arr = f.get("blend_arr") or f.get("dk_arr")
            if arr:
                p["arr"] = arr              # joint bout samples (winner/loser aligned)
            p["win_pct"] = f["win_pct"]
            # What the blend actually did, so the slip can show its work.
            p["model_proj"] = f["proj"]
            p["kalshi_cents"] = f.get("kalshi_cents")
            p["fair_win"] = f.get("fair_win")
            p["edge"] = f.get("edge")
            p["model_weight"] = f.get("confidence")
            p["fades_market"] = f.get("fades_market")
            p["rating"] = f.get("rating")
            p["record"] = f.get("record")
            p["career_record"] = f.get("career_record")
            p["fights"] = f.get("fights")
            p["thin"] = f.get("thin")
            p["defaulted"] = f.get("defaulted")
            p["debut"] = f.get("debut")
            matched += 1
    nb = len(board.get("bouts", []))
    return {"available": True, "event": board.get("event"), "matched": matched,
            "sim_used": matched > 0, "fighters": nb * 2,
            "bouts_priced": priced, "bouts_blended": blended, "bouts": nb,
            "blend_note": (
                f"win chances follow Kalshi's price (model weight 0) on {blended} of {nb} bouts: "
                f"each bout's simulated fights are reweighted to it" if blended else
                "no Kalshi UFC market open for this card - the fight model's own win chances only")}


def _lineup_player(p):
    return {"name": p["name"], "salary": int(p["salary"]), "proj": round(p["proj"], 1),
            "captain": p.get("captain", False), "start": p.get("start"),
            "pos": p.get("roster_pos") or p.get("position"),
            "lookback_factor": p.get("lookback_factor"),
            "own": p.get("own"),
            "pd_adj": p.get("pd_adj"), "base_proj": round(p["base_proj"], 1)
            if p.get("base_proj") is not None else None,
            # The sim's expected finish, so the card can say "P1 -> exp. P10.7"
            # instead of "(-9.7 PD, was 0)": PD is places, not points, and
            # "was" was the CSV's season average, which DK's lobby feed does
            # not carry for F1 (so it read 0 for every driver).
            "exp_finish": p.get("exp_finish"),
            "ceil_proj": round(p["ceil_proj"], 1) if p.get("ceil_proj") is not None else None,
            "win_pct": p.get("win_pct"), "rating": p.get("rating"),
            "record": p.get("record"), "career_record": p.get("career_record"),
            "fights": p.get("fights"), "thin": p.get("thin"),
            "defaulted": p.get("defaulted"), "debut": p.get("debut"),
            # The blend, shown rather than hidden: what we thought, what the
            # exchange thinks, and where the projection landed between them.
            "model_proj": round(p["model_proj"], 1) if p.get("model_proj") is not None else None,
            "kalshi_cents": p.get("kalshi_cents"), "fair_win": p.get("fair_win"),
            "edge": p.get("edge"), "model_weight": p.get("model_weight"),
            "fades_market": p.get("fades_market")}


def dfs_build(text, roster=6, cap=50000, sport="ufc", mode="classic",
              objective="projection", date=None, sims=20000,
              n_lineups=1, max_exposure=60.0, min_uniq=1, contest=None,
              contest_size=None, entry_fee=1.0, prize_pool=None, first_prize=None,
              grid_text=None, field_size=None, contest_probe=None, payouts=None):
    players = parse_dk_csv(text)
    if len(players) < roster:
        return {"error": f"need at least {roster} players in the CSV (got {len(players)})"}
    # Racing: qualifying-grid place differential. UFC: our fight-sim projections.
    grid_status = None
    ufc_status = None
    if sport in ("nascar", "f1"):
        try:
            grid_status = apply_grid(players, sport, date, grid_text=grid_text)
        except Exception as e:
            grid_status = {"available": False, "reason": f"grid fetch failed: {e}"}
    elif sport == "ufc":
        try:
            ufc_status = apply_ufc(players)
        except Exception as e:
            ufc_status = {"available": False, "reason": f"fight sim failed: {e}"}
    cv = {"nascar": 0.5, "f1": 0.5, "ufc": 0.6}.get(sport, 0.55)
    # UFC: never roster both fighters of a bout (one is guaranteed to lose). The DK
    # "Game Info" column is identical for both fighters in a fight, so it's the bout key.
    exclusive = (lambda p: p.get("game")) if sport == "ufc" else None
    n_lineups = max(1, min(150, int(n_lineups)))
    # The look-back's correction in force for this sport (none until five
    # graded events say so); applied before any lineup is chosen.
    try:
        import dfslog
        dfslog.adjust(sport, players)
    except Exception as _e:
        errlog.note("DFSLB-adjust", _e, path=sport)
    captain_mode = sport in ("f1", "nascar") and any(p.get("roster_pos") == "CNSTR" for p in players)
    # Projected field ownership BEFORE building: the leverage objective and the
    # contest sim both need it.
    _estimate_ownership(players, roster, sport)

    # ---- Build lineup(s) ----
    if captain_mode:
        lu = _f1_showdown(players, cap, objective, cv)
        lineups = [lu] if lu else []
    elif mode == "showdown":
        lu = dfs_showdown(players, cap, objective, cv,
                          flex_count=max(1, roster - 1), exclusive_group=exclusive)
        lineups = [lu] if lu else []
    elif n_lineups > 1:
        lineups = _portfolio(players, roster, cap, objective, cv, n_lineups,
                             max_exposure, min_uniq, exclusive)
    elif objective == "leverage":
        # Leverage is a LINEUP-level choice among near-ceiling builds, not a
        # per-player discount (which usually just re-picks the chalk).
        lu = _leverage_lineup(players, roster, cap, cv, exclusive)
        lineups = [lu] if lu else []
    else:
        _set_values(players, objective, cv)
        lu = dfs_optimize(players, roster, cap, exclusive_group=exclusive)
        lineups = [lu] if lu else []
    if not lineups or not lineups[0]:
        return {"error": "no valid lineup fits the salary cap"}

    # ---- Contest simulation (win% / cash% / ROI at the real field size) ----
    contest_sim = None
    # The opponent-field sample: the builder's sample box when set (it never
    # reached this builder -- the racing and UFC field ran off the sims knob
    # whatever the box said, which is what the owner saw as the sample
    # "not changing"), else scaled off sims (`sims` scores YOUR lineups, this
    # builds the field you're up against).
    field_n = (min(3000, max(150, int(field_size))) if field_size
               else min(1500, max(400, sims // 30)))
    n_iter_c = min(1200, max(300, sims // 40))
    # one field per contest: its floor reads the slate's projection optimum
    # under DraftKings' rules (never the lineups being judged), and it is drawn
    # under those rules (classic builds; the captain formats keep the old floor)
    ref_total, field_dk = None, False
    if not captain_mode and mode != "showdown":
        _opt = dfs_optimize(players, roster, cap, key="proj")
        if _opt:
            ref_total, field_dk = sum(p["proj"] for p in _opt), True
    if contest in ("gpp", "double_up"):
        try:
            contest_sim = _contest_sim(lineups, players, roster, cap, cv, contest=contest,
                                       entry_fee=entry_fee, contest_size=contest_size,
                                       prize_pool=prize_pool, first_prize=first_prize,
                                       exclusive_group=exclusive,
                                       n_iter=n_iter_c, field_n=field_n,
                                       ref_total=ref_total, field_dk_rules=field_dk,
                                       payouts=payouts)
        except Exception as e:
            contest_sim = {"error": f"contest sim failed: {e}"}
    # Sample-noise probe: the same built lineup against opponent fields of the
    # asked sizes and seeds, at the asked entry counts (dfs_backtest.run_sample
    # measures how much win% / ROI swing with the sample, per sport).
    probe_rows = None
    if contest_probe and lineups:
        probe_rows = []
        for pr in contest_probe:
            try:
                cs = _contest_sim(lineups[:1], players, roster, cap, cv,
                                  contest=(contest or "gpp"), entry_fee=entry_fee,
                                  contest_size=pr.get("entries") or contest_size,
                                  exclusive_group=exclusive, n_iter=n_iter_c,
                                  field_n=min(3000, max(150, int(pr.get("sample") or 500))),
                                  seed=pr.get("seed"), ref_total=ref_total, field_dk_rules=field_dk)
                row = dict(pr, **(cs["lineups"][0] if cs and cs.get("lineups") else {"error": "no field"}))
                if cs:
                    row["field"], row["field_hash"] = cs.get("sample_size"), cs.get("field_hash")
            except Exception as e:
                row = dict(pr, error=str(e))
            probe_rows.append(row)

    per_sims = min(sims, 4000) if len(lineups) > 1 else sims
    lineups_out = [{
        "lineup": [_lineup_player(p) for p in ln],
        "total_salary": int(sum(p["salary"] for p in ln)),
        "total_proj": round(sum(p["proj"] for p in ln), 1),
        "own_sum": round(sum(p.get("own", 0) or 0 for p in ln), 1),
        "sim": dfs_sim(ln, n=per_sims, cv=cv),
    } for ln in lineups]

    # Exposure report across the portfolio.
    exp = {}
    for ln in lineups:
        for p in ln:
            exp[p["name"]] = exp.get(p["name"], 0) + 1
    exposure = sorted(({"name": nm, "lineups": c, "pct": round(100 * c / len(lineups), 1)}
                       for nm, c in exp.items()), key=lambda x: -x["lineups"])[:25]

    first_out = lineups_out[0]
    return {
        # Back-compat single-lineup fields (existing UI path).
        "lineup": first_out["lineup"], "total_salary": first_out["total_salary"],
        "total_proj": first_out["total_proj"], "sim": first_out["sim"],
        "cap": cap, "roster": roster, "pool": len(players),
        "mode": mode, "objective": objective, "grid": grid_status, "ufc": ufc_status,
        # Portfolio + contest.
        "n_lineups": len(lineups_out), "lineups": lineups_out,
        "exposure": exposure if len(lineups_out) > 1 else [],
        "contest_sim": contest_sim,
        "contest_probe": probe_rows,
    }


def _gbm_params(candles, lookback=120):
    """(mu, sigma, n): the mean and spread of the recent log returns, per candle.
    Kept here when the crypto odds engine it came from was removed (2026-10-29):
    the commodity price sim is its last user."""
    closes = [c["close"] for c in candles][-lookback:]
    rets = [math.log(cur / prev) for prev, cur in zip(closes, closes[1:]) if prev > 0 and cur > 0]
    if len(rets) < 5:
        return 0.0, 0.0, len(rets)
    return statistics.fmean(rets), statistics.pstdev(rets), len(rets)


def price_sim(spot, candles, horizon, n=20000, threshold=None, direction=None):
    """Many random GBM paths over `horizon` (in the candles' time unit).

    Returns distribution stats + a histogram. `horizon` is in days for the
    daily commodity candles (units just have to match the candles).
    """
    mu, sigma, k = _gbm_params(candles)
    if sigma <= 0 or spot <= 0:
        return {"error": "not enough recent data to simulate"}
    drift = (mu - 0.5 * sigma * sigma) * horizon
    vol = sigma * math.sqrt(horizon)
    finals = sorted(spot * math.exp(drift + vol * random.gauss(0, 1)) for _ in range(n))

    def pct(p):
        return finals[min(n - 1, int(p * n))]

    up = sum(1 for f in finals if f > spot) / n
    res = {
        "spot": round(spot, 4), "n": n, "horizon": horizon,
        "median": round(pct(0.50), 4),
        "p1": round(pct(0.01), 4), "p5": round(pct(0.05), 4),
        "p25": round(pct(0.25), 4), "p75": round(pct(0.75), 4),
        "p95": round(pct(0.95), 4), "p99": round(pct(0.99), 4),
        "best": round(finals[-1], 4), "worst": round(finals[0], 4),
        "prob_up": round(up * 100, 1),
        "median_move_pct": round((pct(0.50) / spot - 1) * 100, 2),
        "best_case_move_pct": round((pct(0.95) / spot - 1) * 100, 2),
        "worst_case_move_pct": round((pct(0.05) / spot - 1) * 100, 2),
    }
    if threshold:
        if direction == "below":
            res["prob_threshold"] = round(sum(1 for f in finals if f <= threshold) / n * 100, 1)
        else:
            res["prob_threshold"] = round(sum(1 for f in finals if f >= threshold) / n * 100, 1)
        res["threshold"] = threshold
        res["direction"] = direction or "above"

    lo, hi = pct(0.02), pct(0.98)
    bins = 24
    width = (hi - lo) / bins if hi > lo else 1
    counts = [0] * bins
    for f in finals:
        if lo <= f <= hi:
            counts[min(bins - 1, int((f - lo) / width))] += 1
    res["hist"] = {"lo": round(lo, 4), "hi": round(hi, 4), "counts": counts}
    return res
