"""The showdown opponent field: two frozen candidates and their registered test (2026-12-02).

The owner (2026-11-30, on the Sunday-night LV @ CLE field): the board's expected copies ran about 4x under the real
copies and missed both ways, Watson was a 28.6% captain on the board and 15.7% in the field, Fannin 4.7% against
11.7%. Approved: "a pre-registered test of the SHOWDOWN field model".

What was already tried, and is not repeated (research/reports/dk_mech.md section 0): a temperature fitted by
likelihood (s7_beta: the knob is not the defect), a 33-parameter entrant-level mixture (dk_mix: FAILED the owner's
five criteria), the one-night knob that matches the collision (sd_dup: descriptive). What those left standing, each
on its own data: the best-lineup share orders ownership better than the field share (sd_dup, cl_own), a linear
salary-left term passed held out and prospectively (s7_salary, sd_mnf), and the real field is about 2.4x more
concentrated than the 0.2% knob makes it. Nobody had put the three in ONE field and frozen it before a contest.

The fields, each a probability over the board's own enumerated universe (dfs_tourney.enumerate_showdown on the
served board's `players`, never edited, never re-ranked):

  F0    the served field, rebuilt exactly: softmax(beta x projected points), the most popular lineup at
        dfs_tourney.FIELD_TOP_SHARE (0.2%). "Production" in every criterion.
  S1    PRIMARY. A mixture of two fields: an optimizer CLUSTER (a hot softmax of projection and salary left --
        a few lineups, many copies) holding MIX of the entries, and everyone else, a per-player pulled field
        steered so the WHOLE field's captain and flex ownership sits at STEER x each player's best-lineup share
        (the board's opt_cpt_pct / opt_flex_pct) + (1 - STEER) x F0's own ownership.
  S2    secondary. One field: softmax of projection minus a salary-left term, its most popular lineup at
        TOP_SHARE. It is the "turn the one knob up" answer S1 has to beat.

Every constant is in FROZEN (equal to research/data/sd_field/prereg.json's; a guard holds them equal). Nothing here
reads a standings export: the real side is the committed SUMMARY (research/data/dk_fields/dk_field_<cid>.json, made
by dk_standings.summarize -- player names and counts, never an entrant). Nothing here changes a board.

    python3 -m research.sd_field dev                       # the development contests -> research/data/sd_field/dev.json
    python3 -m research.sd_field read --contest CID --board PATH    # a registered read, once (see the protocol)
    python3 -m research.sd_field verdict                   # after the eighth read -> research/data/sd_field/verdict.json
"""
import hashlib
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "research", "data", "sd_field")
FIELDS = os.path.join(ROOT, "research", "data", "dk_fields")
MECH = os.path.join(ROOT, "research", "data", "dk_mech")
PREREG = os.path.join(DATA, "prereg.json")
PROTOCOL = os.path.join(ROOT, "research", "reports", "sd_field_protocol.md")
CAP, CPT_MULT = 50000, 1.5
MIN_PRIZE_POOL = 1_000_000.0       # a test contest is a $1M+ showdown tournament (the protocol's section 1)

# The frozen candidates. Chosen on the FIT contests by the loss in research/reports/sd_field.md section 3 (cells
# walked by hand, one equal-weight loss); after the registration commit a different value is a different protocol.
FROZEN = {
    # S1, the primary: mix x the optimizer cluster + (1 - mix) x the steered remainder
    "mix": 0.7,                    # the cluster's share of entries
    "cluster_top_share": 0.01,     # the cluster's own most popular lineup, as a share of the CLUSTER
    "cluster_sal_left": 0.9,       # the cluster's log-weight lost per $1,000 left under the cap
    "rest_sal_quad": 0.6,          # the remainder's log-weight lost per ($1,000 left)^2
    "steer": 0.5,                  # the weight on the best-lineup share in the ownership target (the rest: F0's own)
    "ipf_passes": 30,              # proportional-fitting passes for the remainder's pulls (a fixed count)
    "own_floor_pct": 0.02,         # a target under this (percent) is held here: a pull of minus infinity is not a field
    # S2, the secondary: one field, the hot knob and a salary term
    "top_share": 0.006,            # its most popular lineup's share (F0: 0.002; sd_dup's one-night match 0.00468)
    "sal_left": 1.2,               # its log-weight lost per $1,000 left under the cap
    # both
    "beta_iters": 40,              # bisection steps for a beta on [0, 12]
    "top_k": 200,                  # the model's most probable lineups a real most-copied build must be among
}
PRIMARY, SECONDARY = "S1", "S2"

# Every showdown read before the registration: by sd_dup, dk_mech / dk_mix, sd_kickers, the 2026-11-30 look at
# LV @ CLE, or this module's own development. None can test anything.
DEVELOPMENT = (196786588, 196786690, 197912905, 198005475, 198130093, 198150093, 198174394, 198214967, 198215064)
FIT = (196786588, 196786690, 197912905, 198005475, 198150093)      # the constants were chosen on these
CHECK = (198130093, 198174394, 198214967, 198215064)               # ...and looked at, once chosen, on these


def _norm(s):
    return " ".join(str(s or "").split())


def sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


# ---- the universe and the fields -------------------------------------------------------------
def universe(board):
    """(players, idx): the served board's own players and every legal lineup of them, captain first -- the field's
    universe exactly as the board enumerated it (its `lineups_legal` is checked)."""
    import dfs_tourney as T
    P = board["players"]
    idx, _W, _ok = T.enumerate_showdown(P, CAP, cpt_mult=CPT_MULT)
    if idx is None or (board.get("lineups_legal") and len(idx) != int(board["lineups_legal"])):
        raise ValueError(f"the board's universe does not rebuild: {None if idx is None else len(idx)} lineups "
                         f"against its stamped {board.get('lineups_legal')}")
    return P, idx


def lineup_terms(P, idx):
    """(projected points, salary left in $1,000s) per lineup."""
    import numpy as np
    proj = np.asarray([float(p.get("proj") or 0.0) for p in P], dtype=np.float64)
    sal = np.asarray([float(p["salary"]) for p in P], dtype=np.float64)
    csal = np.asarray([float(p["cpt_salary"]) for p in P], dtype=np.float64)
    mu = proj[idx[:, 0]] * CPT_MULT + proj[idx[:, 1:]].sum(axis=1)
    left = (CAP - csal[idx[:, 0]] - sal[idx[:, 1:]].sum(axis=1)) / 1000.0
    return mu, left


def served(P, idx):
    """F0 and its beta: production's own rule (dfs_tourney.field_weights, untouched)."""
    import dfs_tourney as T
    return T.field_weights(P, idx, cpt_mult=CPT_MULT)


def ownership(P, idx, f):
    """(captain %, flex %) per player under field f (dfs_tourney.field_ownership's definition)."""
    import dfs_tourney as T
    return T.field_ownership(P, idx, f)


def _normalise(logw):
    import numpy as np
    w = np.exp(logw - logw.max())
    return w / w.sum()


def _pulled(P, idx, base, tc, tf, passes, uc=None, uf=None):
    """(field, captain pulls, flex pulls): exp(base + pulls), the pulls moved `passes` times toward the captain
    and flex ownership targets (percent). Proportional fitting: each pass adds log(target / achieved) per player
    and slot, the captain column first."""
    import numpy as np
    n = len(P)
    uc = np.zeros(n) if uc is None else uc.copy()
    uf = np.zeros(n) if uf is None else uf.copy()
    f = _normalise(base + uc[idx[:, 0]] + uf[idx[:, 1:]].sum(axis=1))
    for _ in range(int(passes)):
        oc = 100.0 * np.bincount(idx[:, 0], weights=f, minlength=n)
        uc += np.log(tc / np.maximum(oc, 1e-12))
        f = _normalise(base + uc[idx[:, 0]] + uf[idx[:, 1:]].sum(axis=1))
        of = np.zeros(n)
        for k in range(1, 6):
            of += 100.0 * np.bincount(idx[:, k], weights=f, minlength=n)
        uf += np.log(tf / np.maximum(of, 1e-12))
        f = _normalise(base + uc[idx[:, 0]] + uf[idx[:, 1:]].sum(axis=1))
    return f, uc, uf


def targets(P, idx, f0, steer, floor_pct):
    """S1's ownership targets (captain %, flex %): steer x the board's best-lineup share + (1 - steer) x F0's own
    ownership, floored, the captain column rescaled to 100 and the flex column to 500."""
    import numpy as np
    oc0, of0 = ownership(P, idx, f0)
    tc = np.asarray([steer * float(p.get("opt_cpt_pct") or 0.0) for p in P]) + (1.0 - steer) * oc0
    tf = np.asarray([steer * float(p.get("opt_flex_pct") or 0.0) for p in P]) + (1.0 - steer) * of0
    tc, tf = np.maximum(tc, floor_pct), np.maximum(tf, floor_pct)
    return tc * (100.0 / tc.sum()), tf * (500.0 / tf.sum())


def _beta_for(mu, rest, top_share, iters):
    """beta on [0, 12] by bisection so the most popular lineup of exp(beta x mu + rest) holds top_share (the top
    lineup's share rises with beta)."""
    lo, hi = 0.0, 12.0
    for _ in range(int(iters)):
        beta = 0.5 * (lo + hi)
        if float(_normalise(beta * mu + rest).max()) < top_share:
            lo = beta
        else:
            hi = beta
    return 0.5 * (lo + hi)


def candidate(P, idx, name, f0=None, k=None):
    """(f, beta) for "S1" or "S2" under the frozen constants (k overrides them only in development).

    S2 (one field): log f = beta x projection - sal_left x (salary left / $1,000), beta by bisection so the most
    popular lineup holds top_share.

    S1 (two fields mixed): f = mix x B + (1 - mix) x A.
      B, the optimizer cluster: S2's form at its own, much hotter knob (cluster_top_share, cluster_sal_left) --
         the few lineups an optimizer on a public projection emits, entered by many.
      A, everyone else: the pulled field (log f = u_cpt[captain] + sum u_flex[flex]) whose pulls are fitted, in
         ipf_passes passes from F0's own log-weights, so that the MIXTURE's captain and flex ownership sits on
         the targets (A's own targets are (target - mix x B's ownership) / (1 - mix), floored).
    Why a mixture and not one field: projection and salary are sums over a lineup's players, so ANY field of the
    form exp(beta x projection + c x salary + per-player pulls) is fixed entirely by its ownership -- steering one
    onto flatter ownership removes exactly the concentration the knob put in (measured in development: collision
    0.07-0.40x real at every knob). The real fields are flatter per player AND more concentrated per lineup than
    any such field; two components can be both."""
    import numpy as np
    if name not in ("S1", "S2"):
        raise ValueError(name)
    k = dict(FROZEN, **(k or {}))
    mu, left = lineup_terms(P, idx)
    mu = mu - mu.max()
    if name == "S2":
        beta = _beta_for(mu, -k["sal_left"] * left, k["top_share"], k["beta_iters"])
        return _normalise(beta * mu - k["sal_left"] * left), float(beta)
    if f0 is None:
        f0, _b = served(P, idx)
    w = float(k["mix"])
    beta = _beta_for(mu, -k["cluster_sal_left"] * left, k["cluster_top_share"], k["beta_iters"])
    B = _normalise(beta * mu - k["cluster_sal_left"] * left)
    tc, tf = targets(P, idx, f0, k["steer"], k["own_floor_pct"])
    bc, bf = ownership(P, idx, B)
    ac = np.maximum((tc - w * bc) / (1.0 - w), k["own_floor_pct"])
    af = np.maximum((tf - w * bf) / (1.0 - w), k["own_floor_pct"])
    # the remainder's base: F0's log-weights less a QUADRATIC salary-left term. A linear one would be absorbed
    # by the pulls (salary is a sum over players); the square is not, and is what keeps the remainder near the cap
    A, _uc, _uf = _pulled(P, idx, np.log(np.maximum(f0, 1e-300)) - k["rest_sal_quad"] * left * left,
                          ac * (100.0 / ac.sum()), af * (500.0 / af.sum()), k["ipf_passes"])
    return w * B + (1.0 - w) * A, float(beta)


# ---- the real side, from a committed summary ---------------------------------------------------
def real_side(summary, mech=None):
    """What the criteria read of the real field: entries with a lineup, the pair collision, each listed player's
    captain and flex ownership (percent), and the 20 most-copied builds as (captain, sorted flex, copies).
    `mech` is a research/data/dk_mech/<cid>.json for a contest whose summary predates `most_copied` (2026-11-26)."""
    du = summary["duplicates"]
    own = {_norm(o["name"]): (float(o.get("cpt_pct") or 0.0), float(o["pct"]) - float(o.get("cpt_pct") or 0.0))
           for o in summary["ownership"]}
    builds = []
    for b in du.get("most_copied") or []:
        lu = [_norm(x) for x in b["lineup"]]          # dk_standings.summarize: the captain first, then the flex sorted
        builds.append((lu[0], tuple(sorted(lu[1:])), int(b["copies"])))
    if not builds and mech:
        for b in (mech.get("real") or {}).get("most_copied") or []:
            lu = [_norm(x) for x in b["lineup"]]
            cpt = [x for x in lu if x.endswith(" (CPT)")]
            builds.append((cpt[0][:-6], tuple(sorted(x for x in lu if not x.endswith(" (CPT)"))), int(b["copies"])))
    return {"entries": int(summary["with_lineup"]), "collision": float(du["distinct_pair_collision"]),
            "max_copies": int(du["max_copies"]), "own": own, "builds": builds[:20],
            "salary_mean": (summary.get("shape") or {}).get("salary_mean")}


# ---- the measures -----------------------------------------------------------------------------------
def measures(P, idx, f, real, top_k=None):
    """One field against one real field. Definitions (the protocol's section 3 quotes these):

    collision_ratio   sum f^2 over the universe (the chance two independent entries hold the same lineup: the
                      board's own `field_duplication` basis) / the real field's distinct-entry pair collision.
    cpt_mae, flex_mae mean |model - real| percentage points over the UNION of the board's players and the
                      summary's listed players (its 40 most owned): a real player the universe cannot hold counts
                      with a model share of 0, a board player the summary does not list with a real share of 0.
    builds            of the real 20 most-copied builds, how many are among the model's `top_k` most probable
                      lineups (a build the universe cannot hold is a miss); and the median of expected copies
                      (entries x f) / real copies over the 20, an absent build counting as 0.
    """
    import numpy as np
    top_k = int(top_k or FROZEN["top_k"])
    N = real["entries"]
    oc, of = ownership(P, idx, f)
    names = [_norm(p["name"]) for p in P]
    mo = {nm: (float(oc[i]), float(of[i])) for i, nm in enumerate(names)}
    union = sorted(set(mo) | set(real["own"]))
    cm = sum(abs(mo.get(n, (0, 0))[0] - real["own"].get(n, (0, 0))[0]) for n in union) / len(union)
    fm = sum(abs(mo.get(n, (0, 0))[1] - real["own"].get(n, (0, 0))[1]) for n in union) / len(union)
    out = {"pair_collision": float((f ** 2).sum()), "collision_ratio": float((f ** 2).sum()) / real["collision"],
           "cpt_mae": round(cm, 4), "flex_mae": round(fm, 4), "own_players": len(union),
           "top_copies": round(N * float(f.max()), 1)}
    _mu, left = lineup_terms(P, idx)
    out["salary_mean"] = round(CAP - 1000.0 * float((f * left).sum()), 1)
    if real["builds"]:
        pos = {nm: i for i, nm in enumerate(names)}
        order = np.argsort(-f, kind="stable")
        rank = np.empty(len(f), dtype=np.int64)
        rank[order] = np.arange(1, len(f) + 1)
        key = {}
        srt = np.sort(idx[:, 1:], axis=1)
        want = {}
        for cpt, flex, copies in real["builds"]:
            if cpt in pos and all(x in pos for x in flex):
                want[(pos[cpt],) + tuple(sorted(pos[x] for x in flex))] = None
        if want:
            for c in {k[0] for k in want}:
                rows = np.where(idx[:, 0] == c)[0]
                for r in rows:
                    t = (c,) + tuple(int(x) for x in srt[r])
                    if t in want:
                        key[t] = int(r)
        hit, ratios, rows_out = 0, [], []
        for cpt, flex, copies in real["builds"]:
            t = ((pos[cpt],) + tuple(sorted(pos[x] for x in flex))) if cpt in pos and all(x in pos for x in flex) else None
            r = key.get(t) if t else None
            exp = N * float(f[r]) if r is not None else 0.0
            rk = int(rank[r]) if r is not None else None
            hit += 1 if (rk is not None and rk <= top_k) else 0
            ratios.append(exp / copies)
            rows_out.append({"captain": cpt, "flex": list(flex), "copies": copies, "expected": round(exp, 2), "rank": rk})
        ratios.sort()
        med = 0.5 * (ratios[(len(ratios) - 1) // 2] + ratios[len(ratios) // 2])
        pos_r = [x for x in ratios if x > 0]
        out["builds"] = {"n": len(ratios), "in_top_k": hit, "top_k": top_k, "median_copies_ratio": round(med, 4),
                         "geomean_copies_ratio": (round(math.exp(sum(math.log(x) for x in pos_r) / len(pos_r)), 4)
                                                  if pos_r else None),
                         "not_in_universe": sum(1 for r in rows_out if r["rank"] is None), "rows": rows_out}
    return out


def compare(board, summary, mech=None, k=None, fields=("F0", "S1", "S2")):
    """Every field's measures on one contest, from the board as served and the committed summary."""
    P, idx = universe(board)
    real = real_side(summary, mech)
    f0, beta0 = served(P, idx)
    out = {"entries": real["entries"], "real": {"pair_collision": real["collision"], "max_copies": real["max_copies"],
                                                 "salary_mean": real["salary_mean"], "builds": len(real["builds"])},
           "universe": {"players": len(P), "lineups": int(len(idx))}, "fields": {}}
    if board.get("field_model", {}).get("beta") is not None and round(beta0, 4) != round(float(board["field_model"]["beta"]), 4):
        raise ValueError(f"the served field does not rebuild: beta {beta0:.4f} against the board's {board['field_model']['beta']}")
    for name in fields:
        f, beta = (f0, beta0) if name == "F0" else candidate(P, idx, name, f0=f0, k=k)
        m = measures(P, idx, f, real, top_k=(k or {}).get("top_k"))
        m["beta"] = round(beta, 4)
        out["fields"][name] = m
    return out


# ---- the registered criteria (research/reports/sd_field_protocol.md section 4) ---------------------------
CRITERIA = {
    "collision_factor": 2.0,       # P1: model collision within this factor of real
    "builds_min": 10,              # P2: at least this many of the real 20 among the model's top_k
    "copies_ratio": [0.5, 2.0],    # P2: the median expected / real copies over the 20
    "cpt_gain": 0.12,              # P3: captain MAE at least this many points BELOW F0's
    "flex_gain": 0.25,             # P3: flex MAE at least this many points below F0's
    "contests": 8,                 # the test's size
    "need": 6,                     # a criterion passes the test when it holds on at least this many of them
}


def verdict(cmp_, name):
    """{P1, P2, P3: bool} for one field on one contest, with F0's figures beside (CRITERIA's thresholds)."""
    c = CRITERIA
    m, m0 = cmp_["fields"][name], cmp_["fields"]["F0"]
    b = m.get("builds")
    return {"P1": bool(1.0 / c["collision_factor"] <= m["collision_ratio"] <= c["collision_factor"]),
            "P2": (bool(b["in_top_k"] >= c["builds_min"]
                        and c["copies_ratio"][0] <= b["median_copies_ratio"] <= c["copies_ratio"][1]) if b else None),
            "P3": bool(m0["cpt_mae"] - m["cpt_mae"] >= c["cpt_gain"] and m0["flex_mae"] - m["flex_mae"] >= c["flex_gain"])}


def _load_dev(cid, boards_dir):
    idx = json.load(open(os.path.join(FIELDS, "index.json")))
    s = json.load(open(os.path.join(FIELDS, f"dk_field_{cid}.json")))
    dg = idx[str(cid)]["draft_group_id"]
    b = json.load(open(os.path.join(boards_dir, f"tourney-{dg}.json")))
    mp = os.path.join(MECH, f"{cid}.json")
    return b, s, (json.load(open(mp)) if os.path.exists(mp) else None)


def dev(boards_dir, log=print):
    """The development table: every DEVELOPMENT contest, F0 / S1 / S2 under the frozen constants."""
    out = {"frozen": FROZEN, "criteria": CRITERIA, "fit": list(FIT), "check": list(CHECK), "contests": {},
           "boards": "errors/tourney-<dg>.json on the data branch (sim-history), each the last build before its lock"}
    for cid in DEVELOPMENT:
        b, s, mech = _load_dev(cid, boards_dir)
        c = compare(b, s, mech)
        c["verdicts"] = {n: verdict(c, n) for n in ("F0", "S1", "S2")}
        c["name"] = (s.get("contest") or {}).get("name")
        c["board_built_ts"] = b.get("built_ts")
        c["mins_before_lock"] = b.get("mins_before_lock")
        out["contests"][str(cid)] = c
        log(f"[sdf] {cid} " + " | ".join(
            f"{n} C x{m['collision_ratio']:.2f} cpt {m['cpt_mae']:.2f} flex {m['flex_mae']:.2f} "
            f"top{FROZEN['top_k']} {(m.get('builds') or {}).get('in_top_k')}" for n, m in c["fields"].items()))
    return out


# ---- a registered read ------------------------------------------------------------------------------
def _registered():
    reg = json.load(open(PREREG))
    bad = []
    if reg["frozen"] != FROZEN or reg["criteria"] != CRITERIA:
        bad.append("the module's constants differ from the registration's")
    for rel, want in reg["pinned"].items():
        if sha256_file(os.path.join(ROOT, rel)) != want:
            bad.append(f"{rel} differs from the registration")
    return reg, bad


def read(cid, board_path, log=print):
    """One test contest, once: refuses a development contest, a second read, a tree whose pinned files differ
    from the registration, a board built at or after the contest's start, and a summary that is not final."""
    cid = int(cid)
    out_path = os.path.join(DATA, f"read_{cid}.json")
    if cid in DEVELOPMENT:
        raise SystemExit(f"{cid} is a development contest: it can test nothing")
    if os.path.exists(out_path):
        raise SystemExit(f"{out_path} exists: a contest is read once")
    reg, bad = _registered()
    if bad:
        raise SystemExit("refused: " + "; ".join(bad))
    index = json.load(open(os.path.join(FIELDS, "index.json")))
    row = index.get(str(cid)) or {}
    s = json.load(open(os.path.join(FIELDS, f"dk_field_{cid}.json")))
    board = json.load(open(board_path))
    import nfl_dfs
    starts = nfl_dfs.iso_ts((s.get("contest") or {}).get("starts") or row.get("starts"))
    if s.get("kind") != "showdown" or not row.get("final"):
        raise SystemExit("refused: the summary is not a FINAL showdown export's")
    if int(board.get("draft_group_id") or 0) != int(row.get("draft_group_id") or -1) or board.get("picked"):
        raise SystemExit("refused: not this contest's automatic board")
    if not starts or not board.get("built_ts") or int(board["built_ts"]) >= int(starts):
        raise SystemExit("refused: the board was not built before the contest's start")
    con = board.get("contest") or {}
    if int(con.get("id") or 0) != cid or float(con.get("prize_pool") or 0.0) < MIN_PRIZE_POOL:
        raise SystemExit("refused: not the $1M+ contest this board priced")
    if reg.get("registered_utc") and int(starts) <= int(nfl_dfs.iso_ts(reg["registered_utc"]) or 0):
        raise SystemExit("refused: the contest locked before the registration")
    c = compare(board, s)
    c.update({"contest_id": cid, "name": (s.get("contest") or {}).get("name"), "starts": row.get("starts"),
              "board_sha256": sha256_file(board_path), "board_built_ts": board.get("built_ts"),
              "summary_sha256": sha256_file(os.path.join(FIELDS, f"dk_field_{cid}.json")),
              "registration_block": reg["block"], "read_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "verdicts": {n: verdict(c, n) for n in ("F0", "S1", "S2")}})
    with open(out_path, "w") as fh:
        json.dump(c, fh, indent=1, sort_keys=True)
    log(f"[sdf] read {cid}: {c['verdicts']}")
    return c


def test_verdict(reads):
    """The test's verdict over its reads (CRITERIA['contests'] of them): per field and criterion, the count of
    contests it held on and whether that reaches CRITERIA['need']. "Showdown field calibrated" is all three for
    the PRIMARY; "concentration and ownership improved" is P1 and P3 (the smaller claim). Fewer reads than the
    test's size is never a verdict."""
    out = {}
    for n in ("S1", "S2"):
        cnt = {p: sum(1 for r in reads if r["verdicts"][n][p]) for p in ("P1", "P2", "P3")}
        out[n] = {"held_on": cnt, "passes": {p: v >= CRITERIA["need"] for p, v in cnt.items()}}
    full = len(reads) >= CRITERIA["contests"]
    out["complete"] = full
    out["showdown_field_calibrated"] = bool(full and all(out[PRIMARY]["passes"].values()))
    out["concentration_and_ownership_improved"] = bool(full and out[PRIMARY]["passes"]["P1"]
                                                       and out[PRIMARY]["passes"]["P3"])
    return out


def write_verdict(log=print):
    """The test's verdict, once all CRITERIA['contests'] reads exist: research/data/sd_field/verdict.json."""
    names = sorted(f for f in os.listdir(DATA) if f.startswith("read_") and f.endswith(".json"))
    reads = sorted((json.load(open(os.path.join(DATA, f))) for f in names), key=lambda r: str(r.get("starts")))
    if len(reads) < CRITERIA["contests"]:
        raise SystemExit(f"{len(reads)} of {CRITERIA['contests']} contests read: no verdict yet")
    reads = reads[:CRITERIA["contests"]]
    v = test_verdict(reads)
    v["contests"] = [r["contest_id"] for r in reads]
    with open(os.path.join(DATA, "verdict.json"), "w") as fh:
        json.dump(v, fh, indent=1, sort_keys=True)
    log(f"[sdf] verdict: {v}")
    return v


if __name__ == "__main__":
    sys.path.insert(0, ROOT)
    os.environ.setdefault("VIGIL_NO_BG", "1")
    a = sys.argv[1:]
    if a and a[0] == "dev":
        res = dev(a[1])
        os.makedirs(DATA, exist_ok=True)
        with open(os.path.join(DATA, "dev.json"), "w") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)
    elif a and a[0] == "read":
        read(a[a.index("--contest") + 1], a[a.index("--board") + 1])
    elif a and a[0] == "verdict":
        write_verdict()
    else:
        raise SystemExit(__doc__)
