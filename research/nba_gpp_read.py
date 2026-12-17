"""The registered read of the NBA tournament test (research/data/nba_gpp/prereg.json; research/reports/nba_gpp.md
section 7). Read ONCE, by the rule in prereg.json, from the records the error-log workflow pulls:

    git fetch origin sim-history
    git show origin/sim-history:errors/nba-gpp-captures-latest.json > /tmp/nba-gpp.json
    python3 research/nba_gpp_read.py /tmp/nba-gpp.json [--counts-only]

--counts-only prints how many records are eligible and nothing about any outcome (allowed at any time; the decision
statistic is computed only without it). Exit 0 always; the verdict is printed and returned by read().
"""
import json
import math
import sys

TOP_FRAC = 0.82          # nba_gpp.TOP_FRAC at registration (the secondary's hit line)
MIN_SLATES = 30
FALLBACK_MIN = 20
MATCHED_MIN = 0.95


def eligible(recs):
    """The records the rule counts (prereg.json "population"), one a date, with why each other one is out."""
    by_date, out = {}, []
    for r in recs:
        g = r.get("graded") or {}
        arms = g.get("arms") or {}
        why = None
        if r.get("refused"):
            why = f"refused: {r['refused']}"
        elif not r.get("server_pre_lock"):
            why = "did not reach the server before the lock"
        elif not g:
            why = "not graded"
        elif not (g.get("real_optimum") or {}).get("proven"):
            why = "the real optimum was not proven"
        elif not g.get("pool") or g.get("matched", 0) / g["pool"] < MATCHED_MIN:
            why = f"fewer than {MATCHED_MIN:.0%} of the pool matched a box"
        elif any(len((r.get("arms") or {}).get(a, {}).get("lineups") or []) < 2 for a in ("mean", "gpp")):
            why = "an arm has fewer than two lineups"
        elif any((arms.get(a) or {}).get("share_of_optimum") is None for a in ("mean", "gpp")):
            why = "an arm's lineups could not be scored"
        if why:
            out.append((r.get("date"), r.get("dg"), why))
            continue
        prev = by_date.get(r["date"])
        if prev is None or len(r.get("games") or []) > len(prev.get("games") or []):
            by_date[r["date"]] = r
    return [by_date[d] for d in sorted(by_date)], out


def paired(xs):
    n = len(xs)
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n > 1 else float("nan")
    se = sd / math.sqrt(n) if n > 1 else float("nan")
    return m, se, (m / se if se and se > 0 else float("nan"))


def read(recs, counts_only=False):
    el, out = eligible(recs)
    res = {"eligible": len(el), "excluded": len(out), "excluded_why": out}
    if counts_only:
        return res
    if len(el) < FALLBACK_MIN:
        res["verdict"] = f"insufficient: {len(el)} eligible slates (the rule needs {MIN_SLATES}, or {FALLBACK_MIN} at "\
                         "the fallback date)"
        return res
    share = {a: [r["graded"]["arms"][a]["share_of_optimum"] for r in el] for a in ("mean", "gpp")}
    hit = {a: [1.0 if r["graded"]["arms"][a]["best"] >= TOP_FRAC * r["graded"]["real_optimum"]["points"] else 0.0
               for r in el] for a in ("mean", "gpp")}
    d_share = [g - m for g, m in zip(share["gpp"], share["mean"])]
    d_hit = [g - m for g, m in zip(hit["gpp"], hit["mean"])]
    p_m, p_se, p_z = paired(d_share)
    h_m, h_se, _hz = paired(d_hit)
    res.update(primary={"mean_diff": round(p_m, 5), "se": round(p_se, 5), "z": round(p_z, 3),
                        "mean_share": round(sum(share["mean"]) / len(el), 4),
                        "gpp_share": round(sum(share["gpp"]) / len(el), 4)},
               secondary={"mean_hits": sum(hit["mean"]), "gpp_hits": sum(hit["gpp"]),
                          "diff": round(h_m, 4), "se": round(h_se, 4)})
    passed = p_z >= 2.0 and (h_m >= -h_se if math.isfinite(h_se) else h_m >= 0)
    res["verdict"] = ("PASS: nba-gpp-1's two entries reached a larger share of each slate's best lineup than the mean "
                      "optimizer's two, by 2 SE, and reached the target line no less often") if passed else (
        "NOT PASSED: no improvement established on these slates (the mean optimizer stays; nba-gpp-1 stays research)")
    return res


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    with open(args[0]) as fh:
        recs = json.load(fh).get("captures") or []
    print(json.dumps(read(recs, counts_only="--counts-only" in sys.argv), indent=1))
