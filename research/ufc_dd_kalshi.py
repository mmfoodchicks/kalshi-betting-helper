"""UFC deep dive, step 2: Kalshi's own pre-fight prices on settled fights.

Kalshi's public /markets list keeps the recently settled KXUFCFIGHT markets
(262 on 2026-12-03: 13 card dates from 2026-09-26). For every fight that
settled yes/no this reads the two markets' hourly candlesticks and keeps, per
fighter market, the YES bid/ask at two moments:

  "mid0"  the last hourly candle ending at or before MIDNIGHT ET of the
          ticker's day -- predlog._event_ts, the cutoff the live record uses
          for both its log-time rule and its closing snapshot;
  "pre"   the last hourly candle ending at least one hour before the market's
          close_time. A KXUFCFIGHT market closes when the winner is declared
          (can_close_early), a bout lasts at most 25 minutes plus walkouts, so
          this is a price from before the bout began. It may know how EARLIER
          bouts on the card went, which is not information about this bout.

Also kept: the scalar (draw / no contest / cancelled) markets, counted only.

Output: research/data/ufc_dd/kalshi_settled.json. Network once; replayable from
the cache.
"""
import datetime
import re
import time
import zoneinfo

import ufc_dd_common as C

B = "https://api.elections.kalshi.com/trade-api/v2"
_MON = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}


def _ts(s):
    return int(datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def event_ts(ticker):
    """predlog._event_ts for a day-only ticker: midnight ET of the ticker's day."""
    m = re.search(r"-(\d{2})([A-Z]{3})(\d{2})", ticker)
    return int(datetime.datetime(2000 + int(m[1]), _MON[m[2]], int(m[3]),
                                 tzinfo=zoneinfo.ZoneInfo("America/New_York")).timestamp())


def _c(x):
    try:
        return round(float(x) * 100, 1)
    except (TypeError, ValueError):
        return None


def settled(series, stamp):
    out, cur = [], ""
    for page in range(40):
        # `stamp` only names the cache entry: the settled list changes weekly
        d = C.get_json(f"{B}/markets?series_ticker={series}&status=settled&limit=1000"
                       + (f"&cursor={cur}" if cur else "") + f"&_dd={stamp}")
        out += d.get("markets", [])
        cur = d.get("cursor") or ""
        if not cur:
            break
        time.sleep(0.4)
    return out


def candles(m):
    u = (f"{B}/series/{m['ticker'].split('-')[0]}/markets/{m['ticker']}/candlesticks"
         f"?start_ts={_ts(m['open_time'])}&end_ts={_ts(m['close_time'])}&period_interval=60")
    try:
        d = C.get_json(u)
    except Exception:
        return []
    time.sleep(0.25 if C.stats["miss"] else 0)
    out = []
    for c in d.get("candlesticks") or []:
        a, b = _c((c.get("yes_ask") or {}).get("close_dollars")), _c((c.get("yes_bid") or {}).get("close_dollars"))
        out.append((c.get("end_period_ts"), b, a, float(c.get("volume_fp") or 0)))
    return out


def _at(cs, t):
    best = None
    for end, b, a, _v in cs:
        if end <= t and a is not None and b is not None and 0 < b <= a < 100:
            best = (end, b, a)
    return best


def main(stamp="20261203"):
    ms = settled("KXUFCFIGHT", stamp)
    by = {}
    for m in ms:
        by.setdefault(m["event_ticker"], []).append(m)
    fights, scalar = [], 0
    for ev, pair in sorted(by.items()):
        if len(pair) != 2:
            continue
        if any(m.get("result") not in ("yes", "no") for m in pair):
            scalar += 1
            continue
        row = {"event": ev, "ev_ts": event_ts(ev), "sides": []}
        for m in sorted(pair, key=lambda x: x["ticker"]):
            cs = candles(m)
            close = _ts(m["close_time"])
            row["sides"].append({
                "ticker": m["ticker"], "name": m.get("yes_sub_title"), "yes": 1 if m["result"] == "yes" else 0,
                "open": _ts(m["open_time"]), "close": close,
                "occurrence": _ts(m["occurrence_datetime"]) if m.get("occurrence_datetime") else None,
                "volume": round(float(m.get("volume_fp") or 0)),
                "mid0": _at(cs, row["ev_ts"]), "pre": _at(cs, close - 3600), "n_candles": len(cs)})
        fights.append(row)
    C.save("kalshi_settled.json", {"read": stamp, "markets": len(ms), "scalar_events": scalar, "fights": fights})
    print("markets", len(ms), "fights", len(fights), "scalar events", scalar, C.stats)


if __name__ == "__main__":
    main()
