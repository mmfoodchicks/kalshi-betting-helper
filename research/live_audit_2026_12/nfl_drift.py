"""NFL-DRIFT against the outcomes: on the frozen prop logs' rungs whose games
are final, who was closer -- the slate sim's figure or Kalshi's mid?

Inputs: the props files off the data branch (fetch.py: nfl_props_2026_wNN.json;
`model[suffix].rungs[key] = {type, first:[ts, p_model, mid], last:[...], qual}`,
nfl_props_log._model_rungs -- the model's figure is the shared slate sim's
marginal `marg`, the mid is combo_engine.market_reference off a believable
book, both written on the same pass and frozen 5 minutes before kickoff) and
outcomes_2026.json (fetch_outcomes.py: Sleeper's box, ESPN's finals).

Definitions (each printed table uses exactly these):
  rung      a YES leg: prop "stat > line"; total|N "points >= N" (Kalshi's
            "over N-0.5"); spread|T|B "T wins by >= B"; ml|T "T wins" (a tie
            scores 0 for both clubs).
  ladder    game x player x stat (props); game (totals); game x club (spreads);
            game (the two moneyline rungs). Each rung is weighted 1/rungs of
            its ladder, as mx_record weights a ladder as ONE forecast.
  log loss  -log(q) or -log(1-q), q clipped to [0.001, 0.999] (predlog._ll).
  diff      model log loss minus Kalshi's, weighted; POSITIVE = Kalshi closer.
  SE        of the weighted mean difference, clustered by GAME (ratio
            estimator: sqrt(G/(G-1) * sum_g (d_g - m w_g)^2) / W).
  gap       weighted mean of (model - mid): the drift alarm's own quantity.
  bias      weighted mean of (figure - outcome): positive = the figure ran high.
  void      a prop whose player has no row with a recorded stat or game played
            in Sleeper's box that week: skipped, counted. (Kalshi settles such
            a line at the pre-game fair price; mx_record never scores it.)
  td        rush + receiving + return/defensive TDs in Sleeper's box (Kalshi's
            anytime-TD market; passing TDs do not count).

Usage: python3 nfl_drift.py <data_dir> <outcomes.json> [out.json]
"""
import collections
import json
import math
import os
import re
import sys
import unicodedata

CANON = {"WAS": "WSH", "JAC": "JAX", "LA": "LAR"}      # kalshi_nfl._CANON
TD_KEYS = ("rush_td", "rec_td", "st_td", "def_td", "fum_rec_td")


def canon(ab):
    return CANON.get((ab or "").upper(), (ab or "").upper())


def norm(name):
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", " ", s.lower())
    s = re.sub(r"[^a-z ]", " ", s)
    return " ".join(s.split())


def ll(q, y):
    q = min(0.999, max(0.001, float(q)))
    return -math.log(q if y else 1.0 - q)


def played(rec):
    if (rec.get("gp") or 0) >= 1 or (rec.get("off_snp") or 0) > 0:
        return True
    return any(rec.get(k) for k in ("pass_att", "rush_att", "rec_tgt", "rec", "rush_yd", "rec_yd", "pass_yd"))


def stat_value(rec, stat):
    if stat == "td":
        return sum(float(rec.get(k) or 0) for k in TD_KEYS)
    return float(rec.get(stat) or 0)


def load_rows(data_dir, outcomes):
    """One dict per graded rung."""
    rows, skipped = [], collections.Counter()
    for fn in sorted(os.listdir(data_dir)):
        m = re.match(r"nfl_props_(\d{4})_w(\d\d)\.json$", fn)
        if not m:
            continue
        wk = m.group(2)
        props = json.load(open(os.path.join(data_dir, fn)))
        oc = (outcomes.get("weeks") or {}).get(wk)
        if not oc or not props.get("model"):
            skipped["week without model rungs or outcomes: w" + wk] += 1
            continue
        for suf, rec in props["model"].items():
            g = (props.get("games") or {}).get(suf) or {}
            fin = oc["games"].get(str(g.get("espn_id")))
            if not fin or fin.get("state") != "post":
                skipped["game not final / not matched"] += len(rec.get("rungs") or {})
                continue
            home, away = canon(fin["home"]), canon(fin["away"])
            pts = {home: fin["hs"], away: fin["as"]}
            kick = rec.get("kickoff") or g.get("kickoff")
            by_ladder = collections.defaultdict(list)
            for key, r in (rec.get("rungs") or {}).items():
                parts = key.split("|")
                y = lad = None
                if parts[0] == "prop":
                    stat, name, line = parts[1], norm(parts[2]), float(parts[3])
                    cands = [c for c in oc["players"].get(name, []) if canon(c.get("team")) in pts]
                    cands = [c for c in cands if played(c)]
                    if len(cands) != 1:
                        skipped["prop void / player not in the box"] += 1
                        continue
                    y = 1 if stat_value(cands[0], stat) > line else 0
                    lad = ("prop", stat, name)
                elif parts[0] == "total":
                    y = 1 if (fin["hs"] + fin["as"]) >= float(parts[1]) else 0
                    lad = ("total",)
                elif parts[0] == "spread" and len(parts) == 3:
                    t = canon(parts[1])
                    if t not in pts:
                        skipped["spread club not in game"] += 1
                        continue
                    opp = away if t == home else home
                    y = 1 if (pts[t] - pts[opp]) >= float(parts[2]) else 0
                    lad = ("spread", t)
                elif parts[0] == "ml" and len(parts) == 2:
                    t = canon(parts[1])
                    if t not in pts:
                        continue
                    opp = away if t == home else home
                    y = 1 if pts[t] > pts[opp] else 0
                    lad = ("ml",)
                else:
                    skipped["other key (|no etc.)"] += 1
                    continue
                for which in ("first", "last"):
                    row = r.get(which)
                    if not row or (kick and row[0] > kick - 300):
                        skipped["sighting inside 5 min of kickoff"] += 1
                        continue
                    by_ladder[(lad, which)].append(
                        {"week": wk, "game": suf, "type": r.get("type"), "which": which, "key": key,
                         "p": float(row[1]), "m": float(row[2]), "y": y, "qual": r.get("qual"),
                         "lead_h": (kick - row[0]) / 3600.0 if kick else None})
            for (_lad, _which), rs in by_ladder.items():
                for x in rs:
                    x["w"] = 1.0 / len(rs)
                    x["ladder"] = (suf,) + _lad
                rows.extend(rs)
    return rows, skipped


def summarize(rs):
    """The weighted, game-clustered comparison for one set of rungs."""
    if not rs:
        return None
    W = sum(x["w"] for x in rs)
    per = collections.defaultdict(lambda: [0.0, 0.0])        # game -> [sum w*d, sum w]
    lm = lk = gap = bm = bk = 0.0
    for x in rs:
        a, b = ll(x["p"], x["y"]), ll(x["m"], x["y"])
        lm += x["w"] * a
        lk += x["w"] * b
        gap += x["w"] * (x["p"] - x["m"])
        bm += x["w"] * (x["p"] - x["y"])
        bk += x["w"] * (x["m"] - x["y"])
        per[x["game"]][0] += x["w"] * (a - b)
        per[x["game"]][1] += x["w"]
    d = (lm - lk) / W
    G = len(per)
    se = (math.sqrt(G / (G - 1.0) * sum((dg - d * wg) ** 2 for dg, wg in per.values())) / W) if G > 1 else None
    # the weight on the model in a logit blend that minimises the weighted log loss (grid of 0.05)

    def blend_loss(w):
        t = 0.0
        for x in rs:
            p = min(0.999, max(0.001, x["p"]))
            m = min(0.999, max(0.001, x["m"]))
            z = w * math.log(p / (1 - p)) + (1 - w) * math.log(m / (1 - m))
            t += x["w"] * ll(1.0 / (1.0 + math.exp(-z)), x["y"])
        return t
    best_w = min((k * 0.05 for k in range(21)), key=blend_loss)
    def clus(vals):
        """SE of a weighted mean of per-rung values, clustered by game."""
        mean = sum(x["w"] * v for x, v in zip(rs, vals)) / W
        pg = collections.defaultdict(float)
        for x, v in zip(rs, vals):
            pg[x["game"]] += x["w"] * (v - mean)
        return math.sqrt(G / (G - 1.0) * sum(v * v for v in pg.values())) / W if G > 1 else None
    se_bm, se_bk = clus([x["p"] - x["y"] for x in rs]), clus([x["m"] - x["y"] for x in rs])
    return {"rungs": len(rs), "ladders": round(W, 1), "games": G,
            "se_bias_model": None if se_bm is None else round(se_bm, 4),
            "se_bias_kalshi": None if se_bk is None else round(se_bk, 4),
            "slope_model": platt(rs, "p"), "slope_kalshi": platt(rs, "m"),
            "bins_model": bins(rs, "p"), "bins_kalshi": bins(rs, "m"),
            "ll_model": round(lm / W, 4), "ll_kalshi": round(lk / W, 4), "diff": round(d, 4),
            "se": None if se is None else round(se, 4), "z": None if not se else round(d / se, 2),
            "gap_model_minus_mid": round(gap / W, 4), "bias_model": round(bm / W, 4),
            "bias_kalshi": round(bk / W, 4), "hit": round(sum(x["w"] * x["y"] for x in rs) / W, 4),
            "best_model_weight_in_sample": round(best_w, 2)}


def platt(rs, f):
    """[intercept a, slope b] of the weighted logistic fit y ~ a + b * logit(figure): b < 1 = the
    figure is over-confident (too spread), b > 1 = under-confident; a at b = 1 is a level bias."""
    a, b = 0.0, 1.0
    zs = [math.log(min(0.999, max(0.001, x[f])) / (1 - min(0.999, max(0.001, x[f])))) for x in rs]
    for _ in range(40):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for x, z in zip(rs, zs):
            q = 1.0 / (1.0 + math.exp(-(a + b * z)))
            e, v = x["w"] * (q - x["y"]), x["w"] * q * (1 - q)
            g0 += e
            g1 += e * z
            h00 += v
            h01 += v * z
            h11 += v * z * z
        det = h00 * h11 - h01 * h01
        if abs(det) < 1e-12:
            break
        da, db = (h11 * g0 - h01 * g1) / det, (h00 * g1 - h01 * g0) / det
        a, b = a - da, b - db
        if abs(da) + abs(db) < 1e-9:
            break
    return [round(a, 3), round(b, 3)]


def bins(rs, f, edges=(0.1, 0.25, 0.4, 0.6, 0.75, 0.9)):
    """Reliability: [low edge, weighted n (ladders), mean figure, hit rate] per band of the figure."""
    acc = collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    for x in rs:
        i = sum(1 for e in edges if x[f] >= e)
        acc[i][0] += x["w"]
        acc[i][1] += x["w"] * x[f]
        acc[i][2] += x["w"] * x["y"]
    lows = (0.0,) + tuple(edges)
    return [[lows[i], round(v[0], 1), round(v[1] / v[0], 3), round(v[2] / v[0], 3)] for i, v in sorted(acc.items())]


def means_table(data_dir, outcomes):
    """Sleeper's frozen projection and Kalshi's ladder-implied mean against
    the box, per stat, on players who played: mean signed error (figure -
    actual) and MAE, SE of the signed error clustered by game."""
    acc = collections.defaultdict(lambda: collections.defaultdict(list))
    for fn in sorted(os.listdir(data_dir)):
        m = re.match(r"nfl_props_(\d{4})_w(\d\d)\.json$", fn)
        if not m:
            continue
        wk = m.group(2)
        props = json.load(open(os.path.join(data_dir, fn)))
        oc = (outcomes.get("weeks") or {}).get(wk)
        if not oc:
            continue
        sl = props.get("sleeper") or {}
        for suf, g in (props.get("games") or {}).items():
            fin = oc["games"].get(str(g.get("espn_id")))
            if not fin or fin.get("state") != "post":
                continue
            clubs = {canon(fin["home"]), canon(fin["away"])}
            for nm, pl in (g.get("players") or {}).items():
                cands = [c for c in oc["players"].get(norm(nm), []) if canon(c.get("team")) in clubs and played(c)]
                if len(cands) != 1:
                    continue
                proj = ((sl.get(norm(nm)) or {}).get("stats") or {})
                for stat, v in (pl.get("stats") or {}).items():
                    if stat == "td" or v.get("mean") is None:
                        continue
                    s = proj.get(stat)
                    if s is None:
                        continue
                    act = stat_value(cands[0], stat)
                    acc[stat][suf].append((float(s) - act, float(v["mean"]) - act))
    out = {}
    for stat, per in acc.items():
        n = sum(len(v) for v in per.values())
        G = len(per)
        res = {"n": n, "games": G}
        for i, who in ((0, "sleeper"), (1, "kalshi_implied")):
            mean = sum(e[i] for v in per.values() for e in v) / n
            se = math.sqrt(G / (G - 1.0) * sum((sum(e[i] for e in v) - mean * len(v)) ** 2
                                               for v in per.values())) / n if G > 1 else None
            res[who] = {"bias": round(mean, 2), "se": None if se is None else round(se, 2),
                        "mae": round(sum(abs(e[i]) for v in per.values() for e in v) / n, 2)}
        out[stat] = res
    return out


TRIM_FLOORS = (("pass_yd", 150.0), ("rush_yd", 25.0), ("rec_yd", 25.0), ("rec", 2.5))   # research/nfl_trim.FLOORS


def trim_ratios(data_dir, outcomes):
    """research/nfl_trim.py's player-level ratio (sum actual / sum projected, players projected at
    or over the sim's prop floor who played) on the weeks AFTER its fit window, from the FROZEN
    Sleeper projections in the props logs. Descriptive: the trim's own harness reads Sleeper's
    projection endpoint, this reads what was frozen before each kickoff. SE by a week jackknife."""
    per = collections.defaultdict(lambda: collections.defaultdict(lambda: [0.0, 0.0, 0]))
    for fn in sorted(os.listdir(data_dir)):
        m = re.match(r"nfl_props_(\d{4})_w(\d\d)\.json$", fn)
        if not m:
            continue
        wk = m.group(2)
        oc = (outcomes.get("weeks") or {}).get(wk)
        if not oc or not oc["players"]:
            continue
        for nm, pl in (json.load(open(os.path.join(data_dir, fn))).get("sleeper") or {}).items():
            cands = [c for c in oc["players"].get(nm, []) if canon(c.get("team")) == canon(pl.get("team"))
                     and played(c)]
            if len(cands) != 1:
                continue
            for stat, floor in TRIM_FLOORS:
                s = (pl.get("stats") or {}).get(stat)
                if s is not None and float(s) >= floor:
                    acc = per[stat][wk]
                    acc[0] += stat_value(cands[0], stat)
                    acc[1] += float(s)
                    acc[2] += 1
    out = {}
    for stat, weeks in per.items():
        a, p, n = (sum(v[i] for v in weeks.values()) for i in range(3))
        jk = [(a - v[0]) / (p - v[1]) for v in weeks.values()]
        k = len(jk)
        mean = sum(jk) / k
        se = math.sqrt((k - 1.0) / k * sum((x - mean) ** 2 for x in jk)) if k > 1 else None
        out[stat] = {"n": n, "weeks": sorted(weeks), "ratio": round(a / p, 4),
                     "se_week_jackknife": None if se is None else round(se, 4),
                     "by_week": {w: round(v[0] / v[1], 3) for w, v in sorted(weeks.items())}}
    return out


def main(data_dir, outcomes_path, out_path=None):
    outcomes = json.load(open(outcomes_path))
    rows, skipped = load_rows(data_dir, outcomes)
    res = {"skipped": dict(skipped), "by_type": {}, "by_type_week": {}, "liquid_only": {}}
    types = sorted({x["type"] for x in rows})
    for which in ("last", "first"):
        res["by_type"][which] = {}
        for t in types + ["*props", "*all"]:
            rs = [x for x in rows if x["which"] == which and
                  (x["type"] == t or (t == "*props" and x["key"].startswith("prop")) or t == "*all")]
            res["by_type"][which][t] = summarize(rs)
    for t in types:
        res["by_type_week"][t] = {wk: summarize([x for x in rows if x["which"] == "last" and x["type"] == t
                                                 and x["week"] == wk])
                                  for wk in sorted({x["week"] for x in rows})}
        # the drift alarm reads only liquid rungs (quality >= 0.5, nfl_props_log.DRIFT_QUAL)
        res["liquid_only"][t] = summarize([x for x in rows if x["which"] == "last" and x["type"] == t
                                           and (x["qual"] or 0) >= 0.5])
    res["means"] = means_table(data_dir, outcomes)
    hdr = "%-11s %6s %7s %5s %8s %8s %8s %7s %6s %7s %7s %7s %5s" % (
        "type", "rungs", "ladders", "games", "ll_model", "ll_kal", "diff", "se", "z", "gap", "b_model", "b_kal", "w*")
    for which in ("last", "first"):
        print("\n== %s sighting (the %s) ==" % (which, "close, frozen >= 5 min before kickoff" if which == "last"
                                              else "first pre-game sighting"))
        print(hdr)
        for t, s in res["by_type"][which].items():
            if s:
                print("%-11s %6d %7.1f %5d %8.4f %8.4f %+8.4f %7s %6s %+7.4f %+7.4f %+7.4f %5.2f" % (
                    t, s["rungs"], s["ladders"], s["games"], s["ll_model"], s["ll_kalshi"], s["diff"],
                    s["se"], s["z"], s["gap_model_minus_mid"], s["bias_model"], s["bias_kalshi"],
                    s["best_model_weight_in_sample"]))
    print("\n== close: bias +/- SE (figure - outcome), calibration [intercept, slope], reliability ==")
    for t, x in res["by_type"]["last"].items():
        if x:
            print("%-11s model %+.4f +/- %.4f  Kalshi %+.4f +/- %.4f | fit model %s Kalshi %s" % (
                t, x["bias_model"], x["se_bias_model"], x["bias_kalshi"], x["se_bias_kalshi"],
                x["slope_model"], x["slope_kalshi"]))
            print("     model  bins [low, n, said, hit]:", x["bins_model"])
            print("     Kalshi bins [low, n, said, hit]:", x["bins_kalshi"])
    print("\n== by week, close: diff (se) | gap | model bias | Kalshi bias ==")
    for t, per in res["by_type_week"].items():
        print(t)
        for wk, s in per.items():
            if s:
                print("   w%s games %2d  diff %+.4f (%s)  gap %+.4f  b_model %+.4f  b_kal %+.4f" % (
                    wk, s["games"], s["diff"], s["se"], s["gap_model_minus_mid"], s["bias_model"], s["bias_kalshi"]))
    print("\n== means (figure - actual), players who played ==")
    for stat, s in res["means"].items():
        print("%-8s n %4d games %3d  Sleeper bias %+6.2f (se %s) MAE %5.2f | Kalshi-implied bias %+6.2f (se %s) MAE %5.2f"
              % (stat, s["n"], s["games"], s["sleeper"]["bias"], s["sleeper"]["se"], s["sleeper"]["mae"],
                 s["kalshi_implied"]["bias"], s["kalshi_implied"]["se"], s["kalshi_implied"]["mae"]))
    res["trim_ratios"] = trim_ratios(data_dir, outcomes)
    print("\n== nfl_trim's player ratio (actual / Sleeper's frozen projection) on the weeks after its fit ==")
    for stat, s in res["trim_ratios"].items():
        print("%-8s n %4d  ratio %.3f +/- %s  by week %s" % (stat, s["n"], s["ratio"], s["se_week_jackknife"],
                                                           s["by_week"]))
    print("\nskipped:", dict(skipped))
    if out_path:
        with open(out_path, "w") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
