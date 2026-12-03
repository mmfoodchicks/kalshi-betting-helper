"""Snapshot Kalshi's KC @ LAR receiving-yard (and reception) books for the Rams' backup receivers, verbatim.

Every market of KXNFLRECYDS / KXNFLREC on the event, filtered to the named players, is saved WHOLE (the API's own
record: ticker, title, yes_sub_title, rules, bid/ask in dollars, sizes, last price, volume, open interest, Kalshi's
own updated/created times) with the moment we read it (UTC, before and after the request), plus each market's
orderbook (the depth behind the best bid and ask). Read only; nothing is traded.

    python3 research/kclar_2026w13_quotes.py OUTDIR
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

EVENT = "26DEC03KCLAR"
PLAYERS = ("Xavier Smith", "CJ Daniels", "Tutu Atwell")
BASE = "https://api.elections.kalshi.com/trade-api/v2"


def get(url):
    """One read, retried on Kalshi's 429 (its edge bucket: 600 tokens refilled 200 a second, a list read 50, a
    single market 10 -- research/reports/crypto_rate.md) after 2, 4, 8, 16 s."""
    for wait in (2, 4, 8, 16, None):
        t0 = time.time()
        try:
            body = urllib.request.urlopen(url, timeout=20).read()
            return json.loads(body), t0, time.time()
        except urllib.error.HTTPError as e:
            if e.code != 429 or wait is None:
                raise
            time.sleep(wait)


def main():
    outdir = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(outdir, exist_ok=True)
    snap = {"event": EVENT, "players": list(PLAYERS), "series": {}}
    for s in ("KXNFLRECYDS", "KXNFLREC"):
        d, t0, t1 = get(f"{BASE}/markets?event_ticker={s}-{EVENT}&limit=1000")
        rows = []
        for m in d.get("markets", []):
            sub = m.get("yes_sub_title") or ""
            if not any(sub.startswith(p + ":") for p in PLAYERS):
                continue
            ob, o0, o1 = None, None, None
            try:
                ob, o0, o1 = get(f"{BASE}/markets/{m['ticker']}/orderbook")
            except Exception as e:      # the book is depth only; the market record already holds the best quotes
                ob = {"error": repr(e)}
            rows.append({"market": m, "orderbook": ob,
                         "orderbook_read_utc": (time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(o0)) + f".{int((o0 % 1) * 1000):03d}Z") if o0 else None})
            time.sleep(0.6)
        snap["series"][s] = {"read_start_utc": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t0)) + f".{int((t0 % 1) * 1000):03d}Z",
                             "read_end_utc": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t1)) + f".{int((t1 % 1) * 1000):03d}Z",
                             "markets": rows}
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path = os.path.join(outdir, f"kalshi_kclar_backups_{stamp}.json")
    with open(path, "w") as fh:
        json.dump(snap, fh, indent=1, sort_keys=True)
    # a readable summary beside it
    for s, v in snap["series"].items():
        print(f"{s} read {v['read_start_utc']}")
        for r in sorted(v["markets"], key=lambda r: (r["market"].get("yes_sub_title"), )):
            m = r["market"]
            print(f"  {m.get('ticker'):48s} {m.get('yes_sub_title'):26s} bid {m.get('yes_bid_dollars')} ask "
                  f"{m.get('yes_ask_dollars')} | updated {m.get('updated_time') or m.get('last_updated_time')}")
    print(path)


if __name__ == "__main__":
    main()
