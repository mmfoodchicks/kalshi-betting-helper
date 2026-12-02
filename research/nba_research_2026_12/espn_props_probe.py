"""One cross-section: DraftKings' NBA player props as ESPN's core API carries
them, beside Kalshi's open prop books for the same players and thresholds.

DESCRIPTIVE ONLY. One moment on one date says how the two books sit against
each other at that moment; it says nothing about which is the better
forecaster (that needs settled outcomes -- the registered test in the report).

What it reads (all public, unauthenticated, read-only, paced):
  * site.api.espn.com .../nba/scoreboard?dates=YYYYMMDD     the date's games
  * sports.core.api.espn.com .../events/<id>/competitions/<id>/odds/100/propBets
        provider 100 = DraftKings. Items carry type.name ("Total Points",
        "Points Milestones", ...), odds (american/decimal, current and open),
        current.target, lastUpdated, and an athlete $ref.
  * the athlete $ref (one call a player) for his display name
  * api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXNBA...&status=open

Definitions (read these beside any number this prints):
  * An over/under PAIR is two consecutive items with the same athlete, type
    and target. ESPN does not label which is the over. This script ASSUMES the
    first is the over and CHECKS it: where a player's points milestone sits at
    line + 0.5, the over's raw implied probability should be the one nearer
    the milestone's (`order_check`).
  * dk_fair (pair) = over_raw / (over_raw + under_raw), raw = 1 / decimal odds:
    the two-way multiplicative de-vig, P(stat >= line + 0.5).
  * dk_raw (milestone "N+") = 1 / decimal odds: ONE-SIDED, vig still in it. An
    upper bound on DraftKings' fair figure. `milestone_overround` is the median
    of milestone_raw / pair_fair where the two coincide; dk_adj = dk_raw / that.
  * Kalshi mid = (yes_bid + yes_ask) / 2 on books with both sides and a spread
    of at most MAX_SPREAD cents; "inside" = dk figure within [bid, ask].

Usage:
  python3 research/nba_research_2026_12/espn_props_probe.py YYYYMMDD [max_games] [out.json]
"""
import json
import re
import statistics
import sys
import time
import unicodedata
import urllib.request

UA = {"User-Agent": "research-client/1.0", "Accept": "application/json"}
SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}"
PROPS = ("https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{e}"
         "/competitions/{e}/odds/100/propBets?lang=en&region=us&limit=200&page={p}")
KALSHI = "https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={s}&status=open&limit=200"
SERIES = {"KXNBAPTS": "pts", "KXNBAREB": "reb", "KXNBAAST": "ast", "KXNBA3PT": "fg3m", "KXNBAPRA": "pra"}
PAIR_TYPES = {"Total Points": "pts", "Total Rebounds": "reb", "Total Assists": "ast",
              "Total 3-Point Field Goals": "fg3m", "Total Points, Rebounds, and Assists": "pra"}
MILE_TYPES = {"Points Milestones": "pts", "Rebounds Milestones": "reb", "Assists Milestones": "ast",
              "3-Point Field Goals Milestones": "fg3m", "Points + Assists + Rebounds Milestones": "pra"}
MAX_SPREAD = 10.0
PACE_S = 0.12
KALSHI_PACE_S = 1.5
_MON = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}


def get(url, timeout=25):
    time.sleep(PACE_S)
    req = urllib.request.Request(url.replace("http://", "https://"), headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def norm(name):
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", "", s)
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b", "", s)
    return " ".join(s.split())


def espn_props(event_id, names):
    items, page = [], 1
    while True:
        d = get(PROPS.format(e=event_id, p=page))
        items += d.get("items") or []
        if page >= (d.get("pageCount") or 1):
            break
        page += 1
    out = []
    for it in items:
        ref = (it.get("athlete") or {}).get("$ref")
        if not ref:
            continue
        aid = ref.split("/athletes/")[1].split("?")[0]
        if aid not in names:
            try:
                names[aid] = (get(ref) or {}).get("displayName") or ""
            except Exception as e:                      # one player is not the probe
                print("athlete lookup failed", aid, repr(e)[:80], file=sys.stderr)
                names[aid] = ""
        try:
            dec = float(((it.get("odds") or {}).get("decimal") or {}).get("value"))
        except (TypeError, ValueError):
            continue
        tgt = ((it.get("current") or {}).get("target") or {}).get("value")
        out.append({"aid": aid, "name": names[aid], "type": (it.get("type") or {}).get("name"),
                    "raw": 1.0 / dec if dec > 1.0 else None, "target": tgt,
                    "updated": it.get("lastUpdated")})
    return out, len(items)


def kalshi_open(series, date_code):
    rows, cursor = [], None
    for _ in range(15):
        url = KALSHI.format(s=series) + (f"&cursor={cursor}" if cursor else "")
        time.sleep(KALSHI_PACE_S)       # three back-to-back runs at 0.12 s a page read 429
        d = get(url)
        rows += d.get("markets") or []
        cursor = d.get("cursor")
        if not cursor or not d.get("markets"):
            break
    out = {}
    for m in rows:
        if f"-{date_code}" not in (m.get("event_ticker") or ""):
            continue
        t = re.match(r"^\s*(.*?):\s*(\d+)\+", m.get("title") or "")
        if not t:
            continue
        try:
            bid = float(m.get("yes_bid_dollars")) * 100.0
            ask = float(m.get("yes_ask_dollars")) * 100.0
        except (TypeError, ValueError):
            continue
        out[(norm(t.group(1)), int(t.group(2)))] = {
            "ticker": m.get("ticker"), "bid": bid, "ask": ask,
            "vol": float(m.get("volume_fp") or 0.0), "oi": float(m.get("open_interest_fp") or 0.0)}
    return out


def summarize(rows, key):
    xs = [r for r in rows if r.get(key) is not None]
    if not xs:
        return {"n": 0}
    d = [100.0 * r[key] - r["k_mid"] for r in xs]
    return {"n": len(xs),
            "mean_dk_minus_kalshi_mid_c": round(statistics.fmean(d), 2),
            "mean_abs_c": round(statistics.fmean(abs(x) for x in d), 2),
            "rms_c": round((sum(x * x for x in d) / len(d)) ** 0.5, 2),
            "share_inside_bid_ask": round(sum(1 for r in xs if r["k_bid"] <= 100.0 * r[key] <= r["k_ask"])
                                          / len(xs), 3),
            "share_gap_over_5c": round(sum(1 for x in d if abs(x) > 5.0) / len(d), 3),
            "kalshi_mean_spread_c": round(statistics.fmean(r["k_ask"] - r["k_bid"] for r in xs), 2)}


def main():
    date = sys.argv[1]
    max_games = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    out_path = sys.argv[3] if len(sys.argv) > 3 else None
    yy, mm, dd = date[2:4], int(date[4:6]), date[6:8]
    date_code = f"{yy}{[k for k, v in _MON.items() if v == mm][0]}{dd}"
    sb = get(SITE.format(d=date))
    events = [e for e in sb.get("events") or []
              if (((e["competitions"][0].get("status") or {}).get("type")) or {}).get("state") == "pre"]
    events = events[:max_games]
    kal = {stat: kalshi_open(series, date_code) for series, stat in SERIES.items()}
    names, pair_rows, mile_rows, types, n_items = {}, [], [], {}, 0
    order_ok = order_n = 0
    n_second = [0]
    ratios = []
    for e in events:
        props, n = espn_props(e["id"], names)
        n_items += n
        for p in props:
            types[p["type"]] = types.get(p["type"], 0) + 1
        fair = {}                                   # (aid, stat, k) -> pair de-vig
        for a, b in zip(props, props[1:]):
            if (a["type"] in PAIR_TYPES and a["type"] == b["type"] and a["aid"] == b["aid"]
                    and a["target"] == b["target"] and a["raw"] and b["raw"] and a["target"] is not None):
                stat, k = PAIR_TYPES[a["type"]], int(float(a["target"]) + 0.5)
                if (a["aid"], stat, k) in fair:
                    continue
                fair[(a["aid"], stat, k)] = (a["raw"] / (a["raw"] + b["raw"]), a["raw"], b["raw"],
                                             a["name"], a["updated"])
        last_k, second = {}, set()
        for p in props:
            if p["type"] in MILE_TYPES and p["raw"] and p["target"] is not None:
                k = int(float(p["target"]))
                # ESPN files TWO ladders under type 220 "Rebounds Milestones" for one
                # player (seen 2026-12-02: Jokic 7+ .. 20+, then 2+ .. 8+ at first-quarter
                # prices; there is no "Rebounds Milestones - 1st Quarter" type). The type
                # id cannot separate them, so a ladder that RESTARTS at a lower threshold
                # is a second market and is dropped (counted in `second_ladder_items`).
                lk = (p["aid"], p["type"])
                if lk in second or (lk in last_k and k <= last_k[lk]):
                    second.add(lk)
                    n_second[0] += 1
                    continue
                last_k[lk] = k
                mstat = MILE_TYPES[p["type"]]
                hit = fair.get((p["aid"], mstat, k))
                if hit:
                    order_n += 1
                    order_ok += abs(hit[1] - p["raw"]) <= abs(hit[2] - p["raw"])
                    ratios.append(p["raw"] / hit[0])
                q = kal[mstat].get((norm(p["name"]), k))
                if q and q["bid"] > 0 and q["ask"] < 100 and q["ask"] - q["bid"] <= MAX_SPREAD:
                    mile_rows.append({"game": e["shortName"], "player": p["name"], "stat": mstat, "k": k,
                                      "dk_raw": round(p["raw"], 4), "k_bid": q["bid"], "k_ask": q["ask"],
                                      "k_mid": (q["bid"] + q["ask"]) / 2.0, "k_vol": q["vol"],
                                      "dk_updated": p["updated"], "ticker": q["ticker"]})
        for (aid, stat, k), (f, _o, _u, name, upd) in fair.items():
            q = kal[stat].get((norm(name), k))
            if q and q["bid"] > 0 and q["ask"] < 100 and q["ask"] - q["bid"] <= MAX_SPREAD:
                pair_rows.append({"game": e["shortName"], "player": name, "stat": stat, "k": k,
                                  "dk_fair": round(f, 4), "k_bid": q["bid"], "k_ask": q["ask"],
                                  "k_mid": (q["bid"] + q["ask"]) / 2.0, "k_vol": q["vol"],
                                  "dk_updated": upd, "ticker": q["ticker"]})
    over = statistics.median(ratios) if ratios else None
    for r in mile_rows:
        r["dk_adj"] = round(r["dk_raw"] / over, 4) if over else None
    res = {"date": date, "fetched_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "games": [e["shortName"] for e in events], "espn_prop_items": n_items, "espn_types": types,
           "kalshi_open_rungs": {s: len(v) for s, v in kal.items()},
           "second_ladder_items": n_second[0],
           "order_check": {"n": order_n, "first_is_over": order_ok},
           "milestone_overround": round(over, 4) if over else None,
           "pairs_all": summarize(pair_rows, "dk_fair"),
           "pairs_by_stat": {s: summarize([r for r in pair_rows if r["stat"] == s], "dk_fair")
                             for s in sorted(set(SERIES.values()))},
           "milestones_raw": summarize(mile_rows, "dk_raw"),
           "milestones_adj": summarize(mile_rows, "dk_adj"),
           "milestones_adj_by_stat": {s: summarize([r for r in mile_rows if r["stat"] == s], "dk_adj")
                                      for s in sorted(set(SERIES.values()))},
           "milestones_adj_by_price": {
               lab: summarize([r for r in mile_rows if lo <= r["k_mid"] < hi], "dk_adj")
               for lab, lo, hi in (("under_20c", 0, 20), ("20_to_80c", 20, 80), ("80c_up", 80, 101))},
           "kalshi_zero_volume_share": round(
               sum(1 for r in pair_rows + mile_rows if r["k_vol"] == 0) / max(1, len(pair_rows) + len(mile_rows)), 3)}
    print(json.dumps(res, indent=1))
    if out_path:
        res["pair_rows"], res["milestone_rows"] = pair_rows, mile_rows
        with open(out_path, "w") as f:
            json.dump(res, f, indent=0)


if __name__ == "__main__":
    main()
