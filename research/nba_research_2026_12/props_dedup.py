"""Re-summarize a saved cross-section (espn_props_probe.py's out.json) with
ESPN's SECOND rebounds ladder removed.

The saved pull of 2026-12-02 12:52 UTC was taken before the probe dropped the
second ladder ESPN files under type 220 "Rebounds Milestones" (a first-quarter
ladder under the full game's name: Jokic 7+ .. 20+, then 2+ .. 8+). Kalshi
answered 429 to the re-pull, so the fix is applied to the saved rows here: the
rows are in ESPN's order, and within one (player, stat) a threshold that does
not rise starts the second ladder -- every row from there is dropped.

THAT IS NOT ENOUGH OFFLINE, and the output says so: the saved rows are only
the rungs Kalshi also lists, so where the full-game ladder starts above
Kalshi's low rungs (Diabate: game ladder from 7+, Kalshi lists 4+ and 6+) the
first-quarter ladder's 4+ / 6+ arrive with nothing before them and pass as the
first ladder (DraftKings "8%" beside Kalshi's 83-87c). The rebounds MILESTONE
rows therefore stay contaminated and are reported apart
(`reb_milestones_contaminated`), out of every pooled milestone figure. The
rebounds over/under PAIRS are a different ESPN type (3, "Total Rebounds") and
are clean. The probe itself now drops the second ladder on the full item
list, where the restart is always visible.

Usage: python3 research/nba_research_2026_12/props_dedup.py IN.json [OUT.json]
"""
import json
import statistics
import sys


def summarize(rows, key):
    xs = [r for r in rows if r.get(key) is not None]
    if not xs:
        return {"n": 0}
    d = [100.0 * r[key] - r["k_mid"] for r in xs]
    return {"n": len(xs),
            "mean_dk_minus_kalshi_mid_c": round(statistics.fmean(d), 2),
            "median_abs_c": round(statistics.median(abs(x) for x in d), 2),
            "mean_abs_c": round(statistics.fmean(abs(x) for x in d), 2),
            "rms_c": round((sum(x * x for x in d) / len(d)) ** 0.5, 2),
            "share_inside_bid_ask": round(sum(1 for r in xs if r["k_bid"] <= 100.0 * r[key] <= r["k_ask"])
                                          / len(xs), 3),
            "share_gap_over_5c": round(sum(1 for x in d if abs(x) > 5.0) / len(d), 3),
            "kalshi_mean_spread_c": round(statistics.fmean(r["k_ask"] - r["k_bid"] for r in xs), 2),
            "kalshi_zero_volume_share": round(sum(1 for r in xs if r["k_vol"] == 0) / len(xs), 3)}


def main():
    d = json.load(open(sys.argv[1]))
    last, second, keep, dropped = {}, set(), [], 0
    for r in d["milestone_rows"]:
        key = (r["game"], r["player"], r["stat"])
        if key in second or (key in last and r["k"] <= last[key]):
            second.add(key)
            dropped += 1
            continue
        last[key] = r["k"]
        keep.append(r)
    reb = [r for r in keep if r["stat"] == "reb"]
    keep = [r for r in keep if r["stat"] != "reb"]
    stats = sorted({r["stat"] for r in keep})
    pair_stats = sorted({r["stat"] for r in d["pair_rows"]})
    out = {"source": sys.argv[1], "fetched_utc": d["fetched_utc"], "games": d["games"],
           "milestone_rows_in": len(d["milestone_rows"]), "second_ladder_rows_dropped": dropped,
           "players_with_second_ladder": sorted({f"{k[1]} ({k[2]})" for k in second}),
           "milestone_overround": d["milestone_overround"],
           "pairs_all": summarize(d["pair_rows"], "dk_fair"),
           "pairs_by_stat": {s: summarize([r for r in d["pair_rows"] if r["stat"] == s], "dk_fair")
                             for s in pair_stats},
           "reb_milestones_contaminated": summarize(reb, "dk_adj"),
           "milestones_adj_all_ex_reb": summarize(keep, "dk_adj"),
           "milestones_adj_by_stat": {s: summarize([r for r in keep if r["stat"] == s], "dk_adj") for s in stats},
           "milestones_adj_by_kalshi_price": {
               lab: summarize([r for r in keep if lo <= r["k_mid"] < hi], "dk_adj")
               for lab, lo, hi in (("under_20c", 0, 20), ("20_to_80c", 20, 80), ("80c_up", 80, 101))},
           "milestones_adj_by_kalshi_volume": {
               "zero": summarize([r for r in keep if r["k_vol"] == 0], "dk_adj"),
               "traded": summarize([r for r in keep if r["k_vol"] > 0], "dk_adj")},
           "largest_gaps": [
               {k: r[k] for k in ("game", "player", "stat", "k", "dk_adj", "k_bid", "k_ask", "k_vol")}
               for r in sorted(keep, key=lambda r: -abs(100 * r["dk_adj"] - r["k_mid"]))[:10]]}
    print(json.dumps(out, indent=1))
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w") as f:
            json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
