"""Reproducible checks for research/reports/dfs_research_2026_12.md.

Reads ONLY what is already public in this repository:
  - the committed per-contest summaries, research/data/dk_fields/dk_field_<cid>.json
    (counts, shares and lineups as player names; no entrant is named in them), and
  - the boards the PC served, errors/tourney-<dg>.json on the data branch
    (`git fetch origin sim-history` first; --ref names the ref, default origin/sim-history).

No standings export is read, and nothing here touches production code. Run:

    nice -n 10 python3 research/dfs_research_2026_12/checks.py [--ref origin/sim-history]

It prints every table the report quotes and writes them to
research/dfs_research_2026_12/checks.json. Every figure is DESCRIPTIVE: five classic contests and
nine showdowns, with at most five listed top lineups a contest (and those are often ties of one
build). Nothing here is a test.

Definitions, once (each mirrors dk_standings._shape so the real and board columns are comparable):
  stack     the number of the lineup's WR/TE on the quarterback's team (3 = three or more)
  bring     a WR/TE on the quarterback's opponent
  salary    the sum of DraftKings salaries (showdown: the captain at 1.5x)
  rake      1 - prize_pool / (entry_fee x entries), entries as the contest FILLED (the summary's count);
            negative = overlay. "rake at full" uses max_entries instead.
  own sum / geomean   the sum and the geometric mean of the lineup's players' ownership, in percent.
            REAL ownership comes from the summary, which lists only the 40 most-owned players; a
            player outside it is given half the smallest listed figure and counted in `unlisted`.
  mean copies seen by an entry   sum n^2 / N over the copies histogram: how many entries (itself
            included) hold the lineup of an entry drawn at random. The tie-dilution of a field-typical entry.
"""
import argparse
import collections
import glob
import json
import math
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FIELDS = os.path.join(ROOT, "research", "data", "dk_fields")
CAP = 50000
LISTS = ("top_money", "top_top1", "top_ev", "top_win")


def _board(ref, dg):
    try:
        raw = subprocess.check_output(["git", "-C", ROOT, "show", "%s:errors/tourney-%s.json" % (ref, dg)],
                                      stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        return None
    return json.loads(raw)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 3) if xs else None


def _pct(n, d):
    return round(100.0 * n / d, 1) if d else None


def _geo(xs):
    return round(math.exp(sum(math.log(max(x, 1e-6)) for x in xs) / len(xs)), 2) if xs else None


def _real_own(summary):
    own = {o["name"]: o for o in summary["ownership"]}
    floor = min(o["pct"] for o in summary["ownership"]) / 2.0
    return own, floor


# ---------------------------------------------------------------------------------------------
# 1. contests: structure, rake, top-heaviness, duplication
# ---------------------------------------------------------------------------------------------
def contest_rows(summaries):
    rows = []
    for s in summaries:
        c, d, p = s["contest"], s["duplicates"], s["points"]
        n = s["entries"]
        hist = d.get("copies_histogram") or {}
        seen = None
        if hist:
            tot = sum(int(k) * v for k, v in hist.items())
            seen = round(sum(int(k) ** 2 * v for k, v in hist.items()) / tot, 2)
        rows.append({
            "contest": s["contest_id"], "kind": s["kind"], "name": c["name"], "fee": c["entry_fee"],
            "entries": n, "max_entries": c["max_entries"], "filled_pct": _pct(n, c["max_entries"]),
            "prize_pool": c["prize_pool"],
            "rake_pct": round(100 * (1 - c["prize_pool"] / (c["entry_fee"] * n)), 2),
            "rake_at_full_pct": round(100 * (1 - c["prize_pool"] / (c["entry_fee"] * c["max_entries"])), 2),
            "first_share_pct": _pct(c["first_prize"], c["prize_pool"]),
            "paid_pct": _pct(c["places_paid"], n),
            "first_per_fee": round(c["first_prize"] / c["entry_fee"]),
            "max_entry_users_entries_pct": s.get("max_entry_users_pct"),
            "collision": d["distinct_pair_collision"],
            "in_duplicated_pct": d["entries_in_duplicated_lineups_pct"], "max_copies": d["max_copies"],
            "mean_copies_seen": seen,
            "first_tied": sum(1 for t in s["top_lineups"] if t["rank"] == 1),
            "cash_line": p["cash_line"], "top1": p["top_1pct"], "first": p["first"], "median": p["median"],
        })
    return rows


def board_contests(ref, dgs):
    """Every contest a served classic board priced, with the board's own (EXPERIMENTAL) simulated
    figures for its lists: one slate, several contests, the same candidates."""
    rows = []
    for dg in dgs:
        b = _board(ref, dg)
        if not b or b.get("kind") != "classic" or len(b.get("results") or {}) < 2:
            continue
        for cid, r in b["results"].items():
            c = r["contest"]
            row = {"dg": dg, "contest": cid, "name": c["name"], "fee": c["entry_fee"],
                   "max_entries": c["max_entries"], "per_user": c.get("max_entries_per_user"),
                   "rake_at_full_pct": round(100 * (1 - c["prize_pool"] / (c["entry_fee"] * c["max_entries"])), 2),
                   "first_share_pct": _pct(c["first_prize"], c["prize_pool"]),
                   "paid_pct": _pct(c["places_paid"], c["max_entries"])}
            for k in ("top_money", "top_ev"):
                row[k + "_roi_pct_mean"] = _mean([e.get("roi_pct") for e in r.get(k) or []])
                row[k + "_cash_pct_mean"] = _mean([e.get("cash_pct") for e in r.get(k) or []])
            rows.append(row)
    return rows


# ---------------------------------------------------------------------------------------------
# 2. classic: the real field, the real top lineups and the board's lists, one definition
# ---------------------------------------------------------------------------------------------
def _classic_shape(lineups, pool, own=None, floor=None, own_key=None):
    """lineups: lists of (slot, name). pool: name -> {pos, team, opp, salary}."""
    st, bring, sal, osum, ogeo, unl, flex = collections.Counter(), 0, [], [], [], 0, collections.Counter()
    n = 0
    for lu in lineups:
        if not all(nm in pool for _, nm in lu):
            continue
        rows = [(s, pool[nm], nm) for s, nm in lu]
        qb = next((r for s, r, _ in rows if s == "QB"), None)
        if qb is None:
            continue
        n += 1
        pc = [r for s, r, _ in rows if s != "QB" and r["pos"] in ("WR", "TE")]
        st[min(3, sum(1 for r in pc if r["team"] == qb["team"]))] += 1
        bring += any(r["team"] == qb.get("opp") for r in pc)
        sal.append(sum(r["salary"] for _, r, _ in rows))
        for s, r, _ in rows:
            if s == "FLEX":
                flex[r["pos"]] += 1
        if own is not None:
            o = []
            for _, _, nm in rows:
                if nm in own:
                    o.append(own[nm]["pct"])
                else:
                    o.append(floor)
                    unl += 1
            osum.append(sum(o))
            ogeo.append(_geo(o))
        elif own_key:
            o = [r.get(own_key) or 0.01 for _, r, _ in rows]
            osum.append(sum(o))
            ogeo.append(_geo(o))
    if not n:
        return {"n": 0}
    return {"n": n, "stack_pct": [_pct(st[k], n) for k in (0, 1, 2, 3)], "bring_back_pct": _pct(bring, n),
            "salary_mean": round(sum(sal) / n), "at_cap_pct": _pct(sum(1 for x in sal if x == CAP), n),
            "left_300_plus_pct": _pct(sum(1 for x in sal if x <= CAP - 300), n),
            "left_1000_plus_pct": _pct(sum(1 for x in sal if x <= CAP - 1000), n),
            "flex_pct": {k: _pct(v, n) for k, v in flex.most_common()},
            "own_sum": _mean(osum), "own_geomean": _mean(ogeo), "unlisted_players": unl}


def classic_rows(ref, summaries):
    out = []
    for s in summaries:
        if s["kind"] != "classic":
            continue
        dg = s["contest"]["draft_group_id"]
        b = _board(ref, dg)
        row = {"contest": s["contest_id"], "dg": dg, "entries": s["entries"],
               "real_field": {k: s["shape"].get(k) for k in
                              ("stack_pct", "bring_back_pct", "salary_mean", "salary_at_cap_pct")}}
        own, floor = _real_own(s)
        row["real_top40_own_sq_sum"] = round(sum((o["pct"] / 100) ** 2 for o in s["ownership"]), 3)
        row["real_most_owned"] = [s["ownership"][0]["name"], s["ownership"][0]["pct"]]
        if not b or b.get("kind") != "classic":
            row["board"] = None
            out.append(row)
            continue
        pool = {}
        for p in b["players"]:
            g = p.get("game") or ""
            opp = p.get("opp")
            if not opp and "@" in g:
                a, h = g.split("@")
                opp = h if p["team"] == a else a
            pool[p["name"]] = {"pos": p["pos"], "team": p["team"], "opp": opp, "salary": p["salary"],
                               "field_pct": p.get("field_pct"), "opt_pct": p.get("opt_pct"),
                               "casual_pct": p.get("casual_pct"), "proj": p.get("proj")}
        # the real winners (the summary's five listed lineups; ties of one build are ONE build)
        seen, tops = set(), []
        for t in s["top_lineups"]:
            key = tuple(sorted(nm for _, nm in t["lineup"]))
            if key not in seen:
                seen.add(key)
                tops.append([(sl, nm) for sl, nm in t["lineup"]])
        row["real_top5_distinct"] = _classic_shape(tops, pool, own=own, floor=floor)
        row["real_top5_distinct"]["by_board_field_pct"] = {
            k: _classic_shape(tops, pool, own_key="field_pct").get(k) for k in ("own_sum", "own_geomean")}
        # the public's 20 most-copied builds
        mc = s["duplicates"].get("most_copied") or []
        mcl = []
        for m in mc:
            names = m["lineup"]
            if not all(nm in pool for nm in names):
                continue
            # slots: the QB and DST are fixed by position; the rest only need "not QB" for the shape
            mcl.append([("QB" if pool[nm]["pos"] == "QB" else "DST" if pool[nm]["pos"] == "DST" else "X", nm)
                        for nm in names])
        row["real_most_copied20"] = _classic_shape(mcl, pool, own=own, floor=floor)
        row["real_most_copied20"].pop("flex_pct", None)
        # the board's lists, in the contest the summary is of (else the first contest)
        res = b["results"].get(str(s["contest_id"])) or next(iter(b["results"].values()))
        row["board_field_model"] = {"mean_salary": (b.get("field_model") or {}).get("mean_salary"),
                                    "max_own_pct": (b.get("field_model") or {}).get("max_own_pct"),
                                    "model": (b.get("field_model") or {}).get("model"), "engine": b.get("engine")}
        lists = {}
        for k in LISTS + ("portfolio",):
            ent = res.get(k)
            if isinstance(ent, dict):
                ent = ent.get("entries")
            if not ent:
                continue
            lus = [[(p["slot"], p["name"]) for p in e["lineup"]] for e in ent]
            sh = _classic_shape(lus, pool, own=own, floor=floor)
            sh["by_board_field_pct"] = {kk: _classic_shape(lus, pool, own_key="field_pct").get(kk)
                                        for kk in ("own_sum", "own_geomean")}
            sh["expected_copies_mean"] = _mean([e.get("expected_copies") for e in ent])
            # is any of the board's lineups one of the public's 20 most-copied builds?
            mcs = {tuple(sorted(m["lineup"])): m["copies"] for m in mc}
            sh["in_public_top20_copied"] = sum(1 for lu in lus if tuple(sorted(nm for _, nm in lu)) in mcs)
            lists[k] = sh
        row["board"] = lists
        # ownership error over the real top 40 (percentage points), each stamped target
        err = {}
        for key in ("field_pct", "opt_pct", "casual_pct"):
            d = [abs(o["pct"] - (pool.get(o["name"], {}).get(key) or 0.0)) for o in s["ownership"]]
            if any(pool.get(o["name"], {}).get(key) is not None for o in s["ownership"]):
                err[key] = round(sum(d) / len(d), 2)
        row["top40_own_mae"] = err
        row["chalk_top5_real_vs_board"] = [
            [o["name"], o["pos"], o["salary"], o["pct"], pool.get(o["name"], {}).get("field_pct"),
             pool.get(o["name"], {}).get("proj"), o.get("fpts")] for o in s["ownership"][:5]]
        out.append(row)
    return out


# ---------------------------------------------------------------------------------------------
# 3. showdown
# ---------------------------------------------------------------------------------------------
def _sd_shape(lineups, pool, own=None, floor=None):
    """lineups: lists of (slot, name); pool: name -> {pos, team, salary}."""
    n, sal, cpt, split, kick, dst, kd_cpt, osum, ogeo = 0, [], collections.Counter(), collections.Counter(), 0, 0, 0, [], []
    for lu in lineups:
        if not all(nm in pool for _, nm in lu):
            continue
        n += 1
        sal.append(sum(pool[nm]["salary"] * (1.5 if s == "CPT" else 1) for s, nm in lu))
        cp = next(pool[nm] for s, nm in lu if s == "CPT")
        cpt[cp["pos"]] += 1
        kd_cpt += cp["pos"] in ("K", "DST")
        tc = collections.Counter(pool[nm]["team"] for _, nm in lu)
        split["-".join(str(v) for v in sorted(tc.values(), reverse=True))] += 1
        kick += any(pool[nm]["pos"] == "K" for _, nm in lu)
        dst += any(pool[nm]["pos"] == "DST" for _, nm in lu)
        if own is not None:
            o = []
            for s, nm in lu:
                r = own.get(nm)
                if r is None:
                    o.append(floor)
                elif s == "CPT":
                    o.append(max(r.get("cpt_pct") or 0.0, 0.01))
                else:
                    o.append(max(r["pct"] - (r.get("cpt_pct") or 0.0), 0.01))
            osum.append(sum(o))
            ogeo.append(_geo(o))
    if not n:
        return {"n": 0}
    return {"n": n, "salary_mean": round(sum(sal) / n), "at_cap_pct": _pct(sum(1 for x in sal if x >= CAP), n),
            "left_500_plus_pct": _pct(sum(1 for x in sal if x <= CAP - 500), n),
            "left_2100_plus_pct": _pct(sum(1 for x in sal if x <= CAP - 2100), n),
            "captain_pos_pct": {k: _pct(v, n) for k, v in cpt.most_common()},
            "split_pct": {k: _pct(v, n) for k, v in split.most_common()},
            "with_kicker_pct": _pct(kick, n), "with_dst_pct": _pct(dst, n), "k_dst_captain": kd_cpt,
            "own_sum": _mean(osum), "own_geomean": _mean(ogeo)}


def showdown_rows(ref, summaries):
    out = []
    for s in summaries:
        if s["kind"] != "showdown":
            continue
        dg = s["contest"]["draft_group_id"]
        b = _board(ref, dg)
        own, floor = _real_own(s)
        row = {"contest": s["contest_id"], "dg": dg, "name": s["contest"]["name"], "entries": s["entries"],
               "real_field": {"salary_mean": s["shape"].get("salary_mean"),
                              "salary_median": s["shape"].get("salary_median"),
                              "split_pct": s["shape"].get("team_split_pct")},
               "first_tied": sum(1 for t in s["top_lineups"] if t["rank"] == 1)}
        # the field's captain mix by position, from the 40 listed players' cpt_pct
        cp = collections.Counter()
        for o in s["ownership"]:
            cp[o.get("pos") or "?"] += o.get("cpt_pct") or 0.0
        row["real_field"]["captain_pos_pct_listed"] = {k: round(v, 1) for k, v in cp.most_common()}
        pool = {o["name"]: {"pos": o.get("pos"), "team": o.get("team"), "salary": o.get("salary")}
                for o in s["ownership"] if o.get("salary")}
        if b and b.get("kind") == "showdown":
            for p in b["players"]:
                pool.setdefault(p["name"], {"pos": p["pos"], "team": p["team"], "salary": p["salary"]})
        seen, tops = set(), []
        for t in s["top_lineups"]:
            key = tuple((sl == "CPT", nm) for sl, nm in sorted(t["lineup"], key=lambda x: x[1]))
            if key not in seen:
                seen.add(key)
                tops.append([(sl, nm) for sl, nm in t["lineup"]])
        row["real_top5_distinct"] = _sd_shape(tops, pool, own=own, floor=floor)
        w = s["top_lineups"][0]["lineup"]
        wc = next(nm for sl, nm in w if sl == "CPT")
        row["winner"] = {"captain": wc, "captain_pos": pool.get(wc, {}).get("pos"),
                         "captain_cpt_own_pct": (own.get(wc) or {}).get("cpt_pct"),
                         "salary": row["real_top5_distinct"].get("salary_mean") if len(tops) == 1 else
                         _sd_shape([[(sl, nm) for sl, nm in w]], pool).get("salary_mean")}
        row["real_max_copies"] = s["duplicates"]["max_copies"]
        if b and b.get("kind") == "showdown":
            lists = {}
            for k in LISTS + ("portfolio20",):
                ent = (b.get("portfolio") or {}).get("20", {}).get("entries") if k == "portfolio20" else b.get(k)
                if not ent:
                    continue
                lus = [[(p["slot"], p["name"]) for p in e["lineup"]] for e in ent]
                sh = _sd_shape(lus, pool, own=own, floor=floor)
                sh["expected_copies_mean"] = _mean([e.get("expected_copies") for e in ent])
                sh["expected_copies_max"] = max((e.get("expected_copies") or 0) for e in ent)
                lists[k] = sh
            row["board"] = lists
            row["board_mins_before_lock"] = b.get("mins_before_lock")
            row["board_rules"] = b.get("rules")
            if all(nm in {p["name"] for p in b["players"]} for _, nm in w):
                bp = {p["name"]: p for p in b["players"]}
                row["winner"]["all_six_in_board_pool"] = True
                row["winner"]["field_only_players"] = [nm for _, nm in w if bp[nm].get("field_only")]
            else:
                row["winner"]["all_six_in_board_pool"] = False
        else:
            row["board"] = None
        out.append(row)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="origin/sim-history")
    a = ap.parse_args()
    summaries = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(FIELDS, "dk_field_*.json")))]
    ls = subprocess.check_output(["git", "-C", ROOT, "ls-tree", "--name-only", a.ref, "errors/"]).decode().split()
    dgs = sorted({x.split("tourney-")[1].split(".json")[0] for x in ls
                  if "/tourney-" in x and x.endswith(".json") and "pick" not in x and "list" not in x})
    out = {"ref": a.ref, "ref_commit": subprocess.check_output(["git", "-C", ROOT, "rev-parse", a.ref]).decode().strip(),
           "summaries": len(summaries),
           "contests": contest_rows(summaries),
           "board_contests": board_contests(a.ref, dgs),
           "classic": classic_rows(a.ref, summaries),
           "showdown": showdown_rows(a.ref, summaries)}
    with open(os.path.join(HERE, "checks.json"), "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write("\n")

    print("== 1. contests (the 14 committed summaries)")
    for r in out["contests"]:
        print("%s %-8s $%-4g n=%-6d filled %5s%% rake %6.2f%% (full %5.2f%%) 1st %4s%% of pool = %6dx fee; paid %4s%%; "
              "150-max entrants' entries %s%%; dup %5s%%, max %d, mean copies seen %s; first tied x%d"
              % (r["contest"], r["kind"], r["fee"], r["entries"], r["filled_pct"], r["rake_pct"],
                 r["rake_at_full_pct"], r["first_share_pct"], r["first_per_fee"], r["paid_pct"],
                 r["max_entry_users_entries_pct"], r["in_duplicated_pct"], r["max_copies"],
                 r["mean_copies_seen"], r["first_tied"]))
    print("== 1b. one slate, several contests: the board's own simulated figures (EXPERIMENTAL)")
    for r in out["board_contests"]:
        print("dg %s %s $%g max %d (%s/user) rake@full %.2f%% 1st %s%% paid %s%% | money list ROI %s cash %s | ev list ROI %s cash %s"
              % (r["dg"], r["contest"], r["fee"], r["max_entries"], r["per_user"], r["rake_at_full_pct"],
                 r["first_share_pct"], r["paid_pct"], r["top_money_roi_pct_mean"], r["top_money_cash_pct_mean"],
                 r["top_ev_roi_pct_mean"], r["top_ev_cash_pct_mean"]))
    print("== 2. classic")
    for r in out["classic"]:
        print("--", r["contest"], "dg", r["dg"], "real field", r["real_field"], "most owned", r["real_most_owned"],
              "top-40 sum own^2", r["real_top40_own_sq_sum"])
        if not r.get("board"):
            print("   no classic board on the data branch")
            continue
        print("   board field model", r["board_field_model"], "top-40 own MAE", r["top40_own_mae"])
        print("   chalk [name,pos,salary,real%,board field%,proj,fpts]", r["chalk_top5_real_vs_board"])
        for k in ("real_top5_distinct", "real_most_copied20"):
            print("   %-18s %s" % (k, r[k]))
        for k, v in r["board"].items():
            print("   board %-12s %s" % (k, v))
    print("== 3. showdown")
    for r in out["showdown"]:
        print("--", r["contest"], r["name"][-14:], "n", r["entries"], "real", r["real_field"], "first tied x", r["first_tied"],
              "max copies", r["real_max_copies"])
        print("   winner", r["winner"])
        print("   real_top5_distinct", r["real_top5_distinct"])
        if r.get("board"):
            print("   board built %s min before lock" % r.get("board_mins_before_lock"))
            for k, v in r["board"].items():
                print("   board %-12s %s" % (k, v))


def summary(path=None):
    """The aggregate lines the report quotes, from checks.json (run main() first)."""
    out = json.load(open(path or os.path.join(HERE, "checks.json")))
    med = lambda xs: sorted(xs)[len(xs) // 2] if xs else None
    print("== S. the aggregates the report quotes")
    cl = [r for r in out["classic"] if r.get("board")]
    for k in ("top_money", "top_top1", "top_ev", "top_win", "portfolio"):
        real = [r["board"][k]["own_sum"] for r in cl if k in r["board"]]
        bel = [r["board"][k]["by_board_field_pct"]["own_sum"] for r in cl if k in r["board"]]
        sal = [r["board"][k]["salary_mean"] for r in cl if k in r["board"]]
        te = sum((r["board"][k].get("flex_pct") or {}).get("TE", 0) for r in cl if k in r["board"])
        print("classic %-10s own-sum REAL %s | as the board believed %s | ratio %s | salary %s | TE-at-FLEX share summed %s"
              % (k, [round(x) for x in real], [round(x) for x in bel],
                 [round(a / b, 2) for a, b in zip(real, bel)], sal, te))
    print("classic real top-5 distinct: own-sum REAL %s, believed %s, salary %s, n %s, FLEX %s, stack %s"
          % ([round(r["real_top5_distinct"]["own_sum"]) for r in cl],
             [round(r["real_top5_distinct"]["by_board_field_pct"]["own_sum"]) for r in cl],
             [r["real_top5_distinct"]["salary_mean"] for r in cl], [r["real_top5_distinct"]["n"] for r in cl],
             [r["real_top5_distinct"]["flex_pct"] for r in cl], [r["real_top5_distinct"]["stack_pct"] for r in cl]))
    print("classic real field salary %s at cap %s | board FIELD MODEL salary %s | top-40 MAE field_pct %s"
          % ([r["real_field"]["salary_mean"] for r in cl], [r["real_field"]["salary_at_cap_pct"] for r in cl],
             [r["board_field_model"]["mean_salary"] for r in cl], [r["top40_own_mae"].get("field_pct") for r in cl]))
    sd = out["showdown"]
    w = [r["winner"] for r in sd]
    print("showdown winners: salary %s (median %s) | captain pos %s | captain CPT-own %s (median %s) | first tied (5 = five or more) %s"
          % ([x["salary"] for x in w], med([x["salary"] for x in w]), [x["captain_pos"] for x in w],
             [x["captain_cpt_own_pct"] for x in w], med([x["captain_cpt_own_pct"] for x in w]),
             [r["first_tied"] for r in sd]))
    print("showdown winner buildable from the board's own pool (all six present, none field-only, captain not K/DST): %s of %d"
          % (sum(1 for r in sd if r["winner"].get("all_six_in_board_pool") and not r["winner"].get("field_only_players")
                 and r["winner"]["captain_pos"] not in ("K", "DST")), len(sd)))
    sb = [r for r in sd if r.get("board")]
    for k in ("top_money", "top_win", "portfolio20"):
        print("showdown %-11s salary %s | expected copies mean %s max %s | kicker %% %s"
              % (k, [r["board"][k]["salary_mean"] for r in sb if k in r["board"]],
                 [r["board"][k]["expected_copies_mean"] for r in sb if k in r["board"]],
                 [r["board"][k]["expected_copies_max"] for r in sb if k in r["board"]],
                 [r["board"][k]["with_kicker_pct"] for r in sb if k in r["board"]]))
    print("showdown real field salary mean %s" % [r["real_field"]["salary_mean"] for r in sd])
    by = collections.defaultdict(list)
    for r in out["contests"]:
        by[r["kind"]].append(r)
    for k, rs in by.items():
        print("%s: n=%d rake %s first share %s 150-max entrants' entries %s first split on %d of %d"
              % (k, len(rs), [r["rake_pct"] for r in rs], [r["first_share_pct"] for r in rs],
                 [r["max_entry_users_entries_pct"] for r in rs], sum(1 for r in rs if r["first_tied"] > 1), len(rs)))
    # one slate, the flagship contest against the high-stakes one (the board's own simulated ROI, EXPERIMENTAL)
    g = collections.defaultdict(list)
    for r in out["board_contests"]:
        g[r["dg"]].append(r)
    hi = n = 0
    for dg, rs in g.items():
        lo = [r for r in rs if r["fee"] <= 25]
        up = [r for r in rs if r["fee"] > 25]
        if lo and up:
            n += 1
            hi += lo[0]["top_ev_roi_pct_mean"] > max(r["top_ev_roi_pct_mean"] for r in up)
    print("slates with a <=$25 contest and a higher-stakes one: %d; the board's EV list reads a higher simulated ROI in the "
          "<=$25 contest on %d (ONE field model serves every contest of a slate: this is structure, not a measured edge)" % (n, hi))


    # what an entry that never takes FIRST can get back: (1 - rake) x (1 - first place's share of the pool),
    # and the multiple of an average entry's below-first return it needs to break even without first place
    for r in out["contests"]:
        acc = (1 - r["rake_pct"] / 100.0) * (1 - r["first_share_pct"] / 100.0)
        print("%s %-8s below-first return of an average entry %.3f of fees; break-even needs %.2fx; "
              "entries for a fair 1%% shot at first: %d (= $%d)"
              % (r["contest"], r["kind"], acc, 1 / acc, round(0.01 * r["entries"]), round(0.01 * r["entries"] * r["fee"])))


if __name__ == "__main__":
    main()
    summary()
