"""The crypto terminal (2026-11-27): Kalshi's fifteen-minute and hourly crypto
contracts priced off the rule that settles them, the exchange data behind
them, a chart, and a PAPER record kept before any outcome is known.

PAPER ONLY. This module reads public market data with GET requests and
writes nothing anywhere but its own SQLite record: no order, no account, no
credential, no Kalshi endpoint that needs a key (guards CX-PAPER).

Why it is shaped the way it is: every crypto feature was removed on
2026-10-29 after the old 90-second quote recorder's backtest read every quote
saved since August into one gunicorn worker as dicts (~1.39 KB a row) and
drove it to 2,047/2,048 MB. So here:

- the record keeps a handful of rows per market at FIXED looks before the
  close (four per fifteen-minute market, three per hourly strike, five
  strikes an hour), in its own file (`crypto_record.db`, beside predlog.db),
  under table names the one-way drop (`store._CRYPTO_TABLES`) never names;
- every read of it is an SQL aggregate (`record`): no fetchall, no row ever
  becomes a Python object beyond a bounded GROUP BY;
- storage is bounded by retention and downsampling (`prune`, `KEEP_*`);
- nothing CPU-bound runs anywhere: the model is a closed form (a normal CDF
  and a 60-step bisection a row), the work is a few HTTP GETs, cached per
  process on a fixed key set (coin x granularity x series).

What settles the contracts (Kalshi's own rules text, `rules_primary` /
`rules_secondary` on every market, read 2026-11-27; parsed per market by
`parse_rule`, and a market whose rule does not parse is shown unpriced):

- KX<COIN>15M "up in the next 15 minutes": YES if the simple average of the
  sixty seconds of CF Benchmarks' real-time index (BRTI for bitcoin) before
  the close is AT LEAST the same sixty-second average before the open. That
  opening average is the market's floor_strike (it equals the previous
  window's expiration_value), so it is known for the whole window.
- KX<COIN>D hourly above/below: YES if the sixty-second average before the
  hour is ABOVE the strike (many strikes an hour; DOGE's are "custom" strikes
  whose exact figure is in `custom_strike`, and its 15-minute floor_strike is
  rounded to 6 places while the precise one, 7 places, is in custom_strike).
- A settled market carries `expiration_value`, the official average. That is
  the only public copy of the index: CF Benchmarks' real-time feed is
  licensed. The live level here is therefore a PROXY -- the median of four of
  the index's constituent exchanges' mids -- and it says so wherever it is
  shown, with each source's price, age and distance from the median.

The model is deliberately the benchmark: a driftless random walk on log price
at an EWMA of realised one-minute volatility, with the settlement AVERAGE
handled exactly (`settle_sd`) and the proxy's measured distance from the
index added in quadrature. Its validation on held-out history is
`research/crypto_validation.py` (report `research/reports/crypto_validation.md`);
until the live record decides otherwise every edge it prints is "unproven".
"""
import contextlib
import json
import math
import os
import re
import sqlite3
import statistics
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timedelta, timezone

import errlog

# The kill switch. VIGIL_CRYPTO=off stops the recorder and the board answers
# "switched off" -- the owner ordered every crypto feature removed once
# (2026-10-29); turning this one off again must not need a deploy of code.
ENABLED = os.environ.get("VIGIL_CRYPTO", "on").strip().lower() not in ("off", "0", "false", "no")

_UA = "vigil-terminal/1.0"

# Coin -> its exchange symbols, its Kalshi series and the CF Benchmarks index
# Kalshi names in the rules. Every series was read live on 2026-11-27.
COINS = {
    "BTC": {"coinbase": "BTC-USD", "kraken": "XBTUSD", "bitstamp": "btcusd", "gemini": "btcusd",
            "m15": "KXBTC15M", "hourly": "KXBTCD", "index": "BRTI"},
    "ETH": {"coinbase": "ETH-USD", "kraken": "ETHUSD", "bitstamp": "ethusd", "gemini": "ethusd",
            "m15": "KXETH15M", "hourly": "KXETHD", "index": "ETHUSD_RTI",
            # KXETHD's rules call it "Ethereum Real-Time Index (ERTI)"; the series' own
            # settlement source is cfbenchmarks.com/data/indices/ETHUSD_RTI (read 2026-11-27)
            "aliases": ("ERTI",)},
    "SOL": {"coinbase": "SOL-USD", "kraken": "SOLUSD", "bitstamp": "solusd", "gemini": "solusd",
            "m15": "KXSOL15M", "hourly": "KXSOLD", "index": "SOLUSD_RTI"},
    "XRP": {"coinbase": "XRP-USD", "kraken": "XRPUSD", "bitstamp": "xrpusd", "gemini": "xrpusd",
            "m15": "KXXRP15M", "hourly": "KXXRPD", "index": "XRPUSD_RTI"},
    "DOGE": {"coinbase": "DOGE-USD", "kraken": "XDGUSD", "bitstamp": "dogeusd", "gemini": "dogeusd",
             "m15": "KXDOGE15M", "hourly": "KXDOGED", "index": "DOGEUSD_RTI"},
}
# Kraken answers with its own legacy names for some pairs.
_KRAKEN_KEYS = {"XBTUSD": ("XXBTZUSD", "XBTUSD"), "ETHUSD": ("XETHZUSD", "ETHUSD"),
                "XRPUSD": ("XXRPZUSD", "XRPUSD"), "XDGUSD": ("XDGUSD", "XXDGZUSD"), "SOLUSD": ("SOLUSD",)}

WINDOW_S = 60            # the settlement average's window (Kalshi's rules: "sixty seconds")
# Chosen on the validation's DEVELOPMENT week (closes 2026-11-13..19, 3,257 markets at the
# 300 s look, research/crypto_validation.py) by pooled log loss over a 5 x 5 grid, then
# frozen before the held-out week was scored. 60 min / 0.9 read 0.3830 nats, the runner-up
# (120 min / 0.9) 0.3834: the surface is flat, so neither figure is a discovery. The 0.9:
# one-minute closes carry trade-to-trade noise that a sixty-second average does not.
VOL_HALFLIFE_MIN = 60    # EWMA half-life of one-minute log returns
VOL_MULT = 0.9           # multiplier on the EWMA volatility
# The proxy's distance from the index, in log terms: RMS of log(official sixty-second
# average / Coinbase's (O+H+L+C)/4 of the same minute) on the development week, the median
# over coins (BTC 1.85, ETH 2.48, SOL 2.90, XRP 2.76, DOGE 3.65 bp). Measured on Coinbase
# alone; the board's four-exchange median is probably tighter, and the live record's
# proxy_rms_bps measures that path.
PROXY_SD = 0.000276
STALE_S = 30             # a source quote older than this is flagged and left out of the median

_cache = {}
_cache_lock = threading.Lock()


def _get(url, timeout=6):
    """GET only: no request body is ever built here (CX-PAPER)."""
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ---- Kalshi reads: one door, on crypto's own budget (2026-12-02) ----------------------------------------------
# The server's Kalshi budget is shared with every board, and it is counted per IP. Read off Kalshi's own answers
# on 2026-12-02 (unauthenticated; the 429's x-ratelimit-* headers) and its documentation
# (docs.kalshi.com/getting_started/rate_limits: token buckets per IP, "most requests cost 10 tokens", public reads
# charge the IP's budget first, 429s carry no cooldown penalty, back off):
#   - the IP's bucket holds 600 tokens and refills 200 a second (x-ratelimit-limit 600; x-ratelimit-reset is the
#     time to FULL: remaining 323 -> 1.385 s, 538 -> 0.31 s);
#   - every LIST read this module makes -- /markets with any filter, /events, candlesticks -- costs 50 tokens
#     (x-ratelimit-cost: 50), a single market 10. So the whole app has 4 list reads a second, 12 in a burst;
#   - every public GET is served from Kalshi's edge for 15 s (cache-control: public, max-age=15; "Hit from
#     cloudfront" with an age): the same URL inside 15 s is the same answer whoever asks, and asking sooner buys
#     nothing. A URL that changes every call (a timestamp in it) never hits the edge.
# What ran before, counted from the code (research/crypto_kalshi_rate.py replays both): the recorder made 105 reads
# an hour in bursts of 5 to 10 a look, each retried twice within ~2 s on a 429 by the boards' getter (up to 30
# requests, 1,500 tokens, at the moment the bucket was empty); an open tab made ~19 reads a minute, 4 or 5 of them
# in the same second of every refresh (250 of the bucket's 600 tokens), from three workers with three caches.
# The ledger's CRYPTO-log / CRYPTO-grade / CRYPTO-prev15 429s were those. Now:
#   - PAGES take one attempt, never a retry, from a bucket of KX_PAGE_BURST reads refilled one every
#     KX_PAGE_EVERY_S (per process); a 429 starts a cooldown (KX_COOL_S, doubling to KX_COOL_MAX_S) in which no
#     page read is sent. A read that is not sent serves the last answer it holds IF that answer is still the
#     right market (never last hour's ladder), else raises Paced -- the board shows that part as unavailable;
#   - the RECORDER has its own bucket (a page can never spend a look's reads) and retries a 429 twice, SPACED
#     (KX_REC_RETRY_S: the bucket refills from empty in 3 s), never at once; a read refused through both retries
#     ends that look's Kalshi reads (KX_REC_BREAK_S) -- the old loop went on to ask for every other coin;
#   - throttling is ledgered as itself, CRYPTO-429, once per KX_NOTE_S with its counts -- not as its symptoms.
KX_CDN_S = 15
KX_PAGE_BURST, KX_PAGE_EVERY_S = 4, 4.0          # at most 15 page reads a minute a process, 4 at once
KX_REC_BURST, KX_REC_EVERY_S = 8, 5.0            # a look needs at most 6 (one m15 batch, five hourly ladders)
KX_REC_WAIT_S = 20.0                             # the recorder may wait this long for a token; a page never waits
KX_REC_RETRY_S = (2.5, 5.0)
KX_REC_BREAK_S = 30.0                            # a read refused through both retries ends the look's Kalshi reads
KX_COOL_S, KX_COOL_MAX_S = 15.0, 240.0
KX_NOTE_S = 600.0
_kx = {"calls": 0, "r429": 0, "paced": 0, "stale": 0, "until": 0.0, "step": 0.0, "noted": 0.0, "n0": 0, "r0": 0,
       "rec_until": 0.0}
_kx_lock = threading.Lock()
_lane = threading.local()


class Paced(Exception):
    """A Kalshi read crypto chose not to send (its budget, or a cooldown after a 429). Not an error: counted in
    kalshi_status(), never ledgered."""


class _Bucket:
    def __init__(self, burst, every):
        self.burst, self.every, self.n, self.t = float(burst), float(every), float(burst), time.time()

    def take(self, wait=0.0):
        with _kx_lock:
            now = time.time()
            self.n = min(self.burst, self.n + max(0.0, now - self.t) / self.every)
            self.t = now
            if self.n >= 1.0:
                self.n -= 1.0
                return True
            need = (1.0 - self.n) * self.every
            if need > wait:
                return False
            self.n -= 1.0                        # owed: the sleep below pays it
        time.sleep(need)
        return True


_buckets = {"page": _Bucket(KX_PAGE_BURST, KX_PAGE_EVERY_S), "rec": _Bucket(KX_REC_BURST, KX_REC_EVERY_S)}


def _in_lane(name):
    """Runs a function in a lane of the door: "rec" (the recorder: its own bucket, spaced retries) or "act" (the
    owner's own click -- a paper buy or sell reads ONE market, 10 tokens: one attempt, never held back)."""
    def deco(fn):
        def run(*a, **k):
            prev = getattr(_lane, "v", "page")
            _lane.v = name
            try:
                return fn(*a, **k)
            finally:
                _lane.v = prev
        run.__name__, run.__doc__, run.__wrapped__ = fn.__name__, fn.__doc__, fn
        return run
    return deco


_recorder = _in_lane("rec")


def _note(code, e, **kw):
    """The ledger, except for a read crypto chose not to send (counted, not an error)."""
    if not isinstance(e, Paced):
        errlog.note(code, e, **kw)


def _kx_429(lane, now):
    _kx["r429"] += 1
    _kx["step"] = min(KX_COOL_MAX_S, max(KX_COOL_S, _kx["step"] * 2))
    _kx["until"] = now + _kx["step"]
    if now - _kx["noted"] >= KX_NOTE_S:
        errlog.note("CRYPTO-429", msg=f"Kalshi answered 429 to {_kx['r429'] - _kx['r0']} of {_kx['calls'] - _kx['n0']} "
                                      f"crypto reads since the last note; page reads paused {_kx['step']:.0f} s", path=lane)
        _kx.update(noted=now, n0=_kx["calls"], r0=_kx["r429"])


def _kalshi(path):
    """Kalshi's public trade API: GET only, no key, on crypto's own budget (above)."""
    import kalshi
    lane = getattr(_lane, "v", "page")
    now = time.time()
    if lane != "act" and now < _kx["until" if lane == "page" else "rec_until"]:
        _kx["paced"] += 1
        raise Paced("cooling down after a 429")
    if lane != "act" and not _buckets[lane].take(KX_REC_WAIT_S if lane == "rec" else 0.0):
        _kx["paced"] += 1
        raise Paced("crypto's Kalshi budget is spent for the moment")
    waits = KX_REC_RETRY_S if lane == "rec" else ()
    for k in range(len(waits) + 1):
        _kx["calls"] += 1
        try:
            d = _get(kalshi.BASE + path, timeout=10)
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            _kx_429(lane, time.time())
            if lane != "rec":
                raise Paced("Kalshi answered 429") from None
            if k == len(waits):
                _kx["rec_until"] = time.time() + KX_REC_BREAK_S
                raise
            time.sleep(waits[k])
            continue
        if _kx["step"] and time.time() >= _kx["until"]:
            _kx["step"] = _kx["step"] / 2 if _kx["step"] > KX_COOL_S else 0.0
        return d


def kalshi_status():
    """What the door did in this process (the board prints it when a read was held back)."""
    now = time.time()
    return {"calls": _kx["calls"], "r429": _kx["r429"], "paced": _kx["paced"], "stale": _kx["stale"],
            "cooldown_s": round(max(0.0, _kx["until"] - now), 1)}


def _shared_dir():
    """Where the workers share Kalshi answers kept longer than the edge's 15 s (three gunicorn workers held three
    caches: a 60-second ladder was fetched by whichever worker had not seen it). A fixed handful of small files
    (coin x kind), rewritten in place; off in a hermetic test process unless a directory is named."""
    d = os.environ.get("CRYPTO_CACHE_DIR")
    if d is None and not os.environ.get("VIGIL_NO_BG"):
        d = os.path.join(tempfile.gettempdir(), "vigil-cx-cache")
    return d or None


def _shared_read(key):
    d = _shared_dir()
    if not d:
        return None
    try:
        with open(os.path.join(d, "-".join(str(k) for k in key) + ".json"), encoding="utf-8") as fh:
            got = json.load(fh)
        return (float(got["ts"]), got["v"])
    except (OSError, ValueError, KeyError, TypeError):
        return None                               # absent or half-written: a miss, by design


def _shared_write(key, ts, val):
    d = _shared_dir()
    if not d:
        return
    try:
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "-".join(str(k) for k in key) + ".json")
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"ts": ts, "v": val}, fh)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError) as e:
        errlog.note("CRYPTO-shared", e, path=str(key))


def _kcached(key, ttl, fn, fresh=False, ok=None, shared=False):
    """The cache in front of a Kalshi read. Keys are bounded (coin x kind). `ok(value)` says whether a held answer
    is still the right market; one that is not is never served. An answer the right market's but past its TTL is
    served only when the read was not sent (Paced), counted as stale. A value that fails `ok` straight from a
    fetch (Kalshi has not listed or settled it yet) is handed back once and asked for again by the next board.
    `fresh` (the recorder at a look) always asks."""
    now = time.time()
    good = (lambda v: True) if ok is None else ok
    with _cache_lock:
        hit = _cache.get(key)
    if shared and not fresh:
        sh = _shared_read(key)
        if sh and (not hit or sh[0] > hit[0]):
            hit = sh
            with _cache_lock:
                _cache[key] = hit
    if hit and not fresh:
        age = now - hit[0]
        if age < ttl and good(hit[1]):
            return hit[1]
    try:
        val = fn()
    except Paced:
        if fresh or not hit or not good(hit[1]):
            raise
        _kx["stale"] += 1
        return hit[1]
    with _cache_lock:
        _cache[key] = (time.time(), val)
    if shared:
        _shared_write(key, time.time(), val)
    return val


def _cached(key, ttl, fn, fresh=False):
    """A small TTL cache. Keys are bounded (coin x granularity x series), so it
    cannot grow on values that never repeat -- the pattern that killed two
    Render instances (CLAUDE.md)."""
    now = time.time()
    if not fresh:
        with _cache_lock:
            hit = _cache.get(key)
            if hit and now - hit[0] < ttl:
                return hit[1]
    val = fn()
    with _cache_lock:
        _cache[key] = (time.time(), val)
    return val


def _f(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp() if s else None
    except ValueError:
        return None


# ---- exchange data ----------------------------------------------------------
def _src_coinbase(sym):
    d = _get(f"https://api.exchange.coinbase.com/products/{sym}/ticker")
    t = d.get("time")
    ts = _ts(t[:26] + "Z") if t else None
    return {"bid": _f(d.get("bid")), "ask": _f(d.get("ask")), "last": _f(d.get("price")), "ts": ts}


def _src_kraken(sym):
    d = (_get(f"https://api.kraken.com/0/public/Ticker?pair={sym}") or {}).get("result") or {}
    row = next((d[k] for k in _KRAKEN_KEYS.get(sym, (sym,)) if k in d), None) or next(iter(d.values()), None)
    if not row:
        raise ValueError("kraken: no row")
    # Kraken's ticker carries no timestamp: the fetch moment stands in.
    return {"bid": _f(row["b"][0]), "ask": _f(row["a"][0]), "last": _f(row["c"][0]), "ts": None}


def _src_bitstamp(sym):
    d = _get(f"https://www.bitstamp.net/api/v2/ticker/{sym}/")
    return {"bid": _f(d.get("bid")), "ask": _f(d.get("ask")), "last": _f(d.get("last")), "ts": _f(d.get("timestamp"))}


def _src_gemini(sym):
    d = _get(f"https://api.gemini.com/v1/pubticker/{sym}")
    ts = _f((d.get("volume") or {}).get("timestamp"))
    return {"bid": _f(d.get("bid")), "ask": _f(d.get("ask")), "last": _f(d.get("last")),
            "ts": ts / 1000.0 if ts else None}


_SOURCES = (("coinbase", _src_coinbase), ("kraken", _src_kraken), ("bitstamp", _src_bitstamp),
            ("gemini", _src_gemini))


def _proxy_now(coin):
    c = COINS[coin]
    now = time.time()
    rows = []
    for name, fn in _SOURCES:
        sym = c.get(name)
        try:
            q = fn(sym)
        except Exception as e:
            errlog.note("CRYPTO-src", e, path=f"{name}:{sym}")
            rows.append({"source": name, "ok": False, "error": str(e)[:80]})
            continue
        bid, ask, last = q.get("bid"), q.get("ask"), q.get("last")
        mid = (bid + ask) / 2.0 if bid and ask and ask >= bid else last
        age = (now - q["ts"]) if q.get("ts") else None
        rows.append({"source": name, "ok": mid is not None, "mid": mid,
                     "age_s": round(age, 1) if age is not None else None,
                     "stale": bool(age is not None and age > STALE_S)})
    live = [r["mid"] for r in rows if r.get("ok") and not r.get("stale")]
    price = statistics.median(live) if live else None
    for r in rows:
        if price and r.get("mid"):
            r["dev_bps"] = round(1e4 * (r["mid"] / price - 1.0), 1)
    return {"coin": coin, "price": price, "n_sources": len(live), "sources": rows, "ts": now,
            "basis": f"median of {len(live)} exchange mids -- a PROXY for CF Benchmarks' {c['index']}, "
                     "which is licensed and not public; Kalshi settles on the index itself"}


def proxy(coin, fresh=False):
    """The live level: the median of the constituent exchanges' mids."""
    return _cached(("proxy", coin), 4, lambda: _proxy_now(coin), fresh=fresh)


_GRANS = (60, 300, 900, 3600)


def candles(coin, gran=60):
    """[[t, open, high, low, close, volume], ...] oldest first: Coinbase's public
    candles, its last 300 (one call). Coinbase rows are [time, low, high,
    open, close, volume], newest first."""
    gran = int(gran)
    if gran not in _GRANS:
        raise ValueError(f"granularity {gran} not offered")
    sym = COINS[coin]["coinbase"]

    def fetch():
        raw = _get(f"https://api.exchange.coinbase.com/products/{sym}/candles?granularity={gran}")
        return [[int(r[0]), float(r[3]), float(r[2]), float(r[1]), float(r[4]), float(r[5])] for r in reversed(raw)]
    return _cached(("candles", coin, gran), 15 if gran <= 300 else 60, fetch)


def window_candles(coin, gran, start, end):
    """Coinbase candles for ONE market window [start, end), at most 300 (one call): what the chart draws. The
    models read their own trailing history (realised_vol, direction_now); the window never limits them. Cached on
    (coin, gran) with the window inside the value, so the key set stays bounded as windows roll."""
    gran = int(gran)
    if gran not in _GRANS:
        raise ValueError(f"granularity {gran} not offered")
    start = int(start) - int(start) % gran
    end = min(int(end), int(time.time()) + gran)
    if end <= start or (end - start) // gran > 300:
        raise ValueError("window too long for one call")
    sym = COINS[coin]["coinbase"]

    def fetch():
        raw = _get(f"https://api.exchange.coinbase.com/products/{sym}/candles?granularity={gran}"
                   f"&start={datetime.fromtimestamp(start, timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
                   f"&end={datetime.fromtimestamp(end, timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
        rows = [[int(r[0]), float(r[3]), float(r[2]), float(r[1]), float(r[4]), float(r[5])] for r in reversed(raw)]
        return {"start": start, "rows": [r for r in rows if start <= r[0] < end]}
    val = _cached(("wcandles", coin, gran), 15, fetch)
    if val.get("start") != start:
        val = _cached(("wcandles", coin, gran), 15, fetch, fresh=True)
    return val["rows"]


def ewma_sigma(closes, halflife_min=None, mult=None):
    """Per-SECOND volatility of log price from one-minute closes, oldest first:
    an EWMA of squared one-minute log returns (the newest weighs most,
    half-life `halflife_min`), divided by sqrt(60), times `mult`. Zero-mean,
    as the random-walk benchmark assumes. None under 30 closes."""
    h = VOL_HALFLIFE_MIN if halflife_min is None else halflife_min
    k = VOL_MULT if mult is None else mult
    cl = [x for x in closes if x and x > 0]
    if len(cl) < 30:
        return None
    lam = 0.5 ** (1.0 / h)
    num = den = 0.0
    w = 1.0
    for i in range(len(cl) - 1, 0, -1):
        r = math.log(cl[i] / cl[i - 1])
        num += w * r * r
        den += w
        w *= lam
    return k * math.sqrt(num / den / 60.0) if num > 0 else None


def realised_vol(coin):
    return ewma_sigma([r[4] for r in candles(coin, 60)])


# ---- the settlement rule ----------------------------------------------------
_RX_WINDOW = re.compile(r"\b(?:sixty|60)[ -]seconds?\b", re.I)
_RX_INDEX = re.compile(r"CF Benchmarks'\s+(?P<name>[^()]*?)\s*(?:\((?P<code>[A-Z0-9_]+)\))?\s+before\b")
_RX_UP = re.compile(r"\bis at least the simple average of the (?:sixty|60) seconds of CF Benchmarks'", re.I)
# "at least <number>": some 15-minute markets state the opening average as a
# number (111 of 26,061 rows of the validation week, e.g. KXBTC15M-26NOV221730-30)
_RX_CMP = re.compile(r"\bis (?P<op>above|below|at least) \$?(?P<num>[0-9][0-9,]*(?:\.[0-9]+)?)", re.I)
_OPS = {"above": (">", "greater", "above"), "at least": (">=", "greater_or_equal", "at least"),
        "below": ("<", "less", "below")}
_RX_ROUND = re.compile(r"rounded to the nearest (\d+) decimal places?", re.I)


def _norm_index(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def index_names(coin):
    """Every name Kalshi's rules use for `coin`'s CF Benchmarks index, normalized."""
    c = COINS[coin]
    return {_norm_index(x) for x in (c["index"],) + tuple(c.get("aliases", ()))}


def parse_rule(m, coin=None):
    """What one Kalshi market settles on, read from its own rules text and
    strike fields: {"index", "window_s", "op" (">=", ">" or "<"), "strike",
    "reference" ("open_avg" -- the same average before the window opened -- or
    "fixed"), "close_ts", "round_digits", "no_data_no", "says"}; None when the
    rule is not one this model prices (a one-touch, a range, an unnamed index,
    a strike the text and the fields disagree on). Refusing is the point: a
    market priced on a reference it does not settle on is the error this
    terminal exists to avoid."""
    text = str(m.get("rules_primary") or "")
    sec = str(m.get("rules_secondary") or "")
    if "average" not in text.lower() or not _RX_WINDOW.search(text):
        return None
    mi = _RX_INDEX.search(text)
    if not mi:
        return None
    code = (mi.group("code") or mi.group("name") or "").strip()
    if not code or len(code) > 40:
        return None
    if coin and _norm_index(code) not in index_names(coin):
        return None
    cs = m.get("custom_strike") if isinstance(m.get("custom_strike"), dict) else {}
    # the precise strike: custom_strike carries it where floor_strike is rounded
    # (DOGE 15-minute: floor_strike 0.058187, custom_strike 0.0581877)
    precise = _f(cs.get("floor_strike")) if cs.get("floor_strike") not in (None, "") else None
    floor = precise if precise is not None else _f(m.get("floor_strike"))
    cap = _f(cs.get("cap_strike")) if cs.get("cap_strike") not in (None, "") else _f(m.get("cap_strike"))
    stype = m.get("strike_type")
    if stype == "custom":
        stype = cs.get("strike_type")
    rd = _f(cs.get("round_digits"))
    mr = _RX_ROUND.search(sec)
    if rd is None and mr:
        rd = float(mr.group(1))
    out = {"index": code, "window_s": WINDOW_S, "close_ts": _ts(m.get("close_time")),
           "round_digits": int(rd) if rd is not None else None,
           "no_data_no": "resolve to no" in sec.lower()}
    if _RX_UP.search(text):
        if stype != "greater_or_equal" or floor is None:
            return None
        out.update(op=">=", strike=floor, reference="open_avg")
        out["says"] = (f"YES if the simple average of the 60 seconds of CF Benchmarks' {code} before the close "
                       f"is at least the same average before the window opened ({_fmt(floor)})")
        return out
    mc = _RX_CMP.search(text)
    if not mc:
        return None
    num = _f(mc.group("num").replace(",", ""))
    op, want, word = _OPS[mc.group("op").lower()]
    field = (cap if cap is not None else floor) if op == "<" else floor
    if stype != want or field is None or num is None:
        return None
    # the text and the field must name the same strike (to the rounding the
    # market states); a disagreement is a rule this code does not understand
    tol = 0.5 * 10 ** -(int(rd) if rd is not None else 2) + 1e-12
    if abs(num - field) > max(tol, 1e-9 * abs(field)):
        return None
    out.update(op=op, strike=field, reference="fixed")
    out["says"] = (f"YES if the simple average of the 60 seconds of CF Benchmarks' {code} before the close "
                   f"is {word} {_fmt(field)}")
    return out


def _fmt(x):
    if x is None:
        return "?"
    if abs(x) >= 100:
        return f"{x:,.2f}"
    return f"{x:.7g}"


# ---- the settlement-average model -------------------------------------------
def _phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def settle_sd(sigma_s, tau_s, window_s=WINDOW_S, proxy_sd=None):
    """SD of log(settlement average) around log(current level), `tau_s`
    seconds before the close. The average of a Brownian path over its final
    `window_s` seconds has variance window/3 measured from the window's start,
    so with more than a window to go the variance time is tau - 2*window/3
    (the final tick's tau would overstate it by 40 seconds' worth). Inside the
    window only the part still to come is uncertain: (tau/window)^2 x tau/3 --
    the part already elapsed is taken AT THE CURRENT LEVEL (an approximation
    the board flags; the record never logs inside the window). The proxy's
    own distance from the index adds in quadrature."""
    ps = PROXY_SD if proxy_sd is None else proxy_sd
    tau = max(0.0, float(tau_s))
    if tau > window_s:
        t_eff = tau - 2.0 * window_s / 3.0
    else:
        t_eff = (tau / window_s) ** 2 * tau / 3.0
    return math.sqrt(max(0.0, sigma_s) ** 2 * t_eff + ps ** 2)


def p_yes(rule, level, sigma_s, tau_s, proxy_sd=None):
    """P(YES) under the driftless random walk for a parsed rule. For a
    continuous average "at least" and "above" are the same event (the rounding
    to the stated decimals moves it by under 1e-6 at these levels)."""
    if not rule or not level or not rule.get("strike") or sigma_s is None:
        return None
    sd = settle_sd(sigma_s, tau_s, proxy_sd=proxy_sd)
    z = math.log(level / rule["strike"]) / sd if sd > 0 else (math.inf if level >= rule["strike"] else -math.inf)
    p = _phi(z) if math.isfinite(z) else (1.0 if z > 0 else 0.0)
    return p if rule["op"] in (">=", ">") else 1.0 - p


def implied_vol(rule, level, tau_s, p_target):
    """The per-second volatility at which the model gives `p_target` (Kalshi's
    mid), by bisection; None where none does (the price on the wrong side of a
    half, or at an extreme). The honest way to read a gap between the model
    and Kalshi: not "the market is wrong by 13 cents" but "the market prices
    X% volatility where the last hour ran Y%"."""
    if not rule or not level or tau_s is None or tau_s <= 0 or p_target is None or not 0.02 < p_target < 0.98:
        return None
    lo, hi = 1e-8, 5e-3
    f = lambda sg: p_yes(rule, level, sg, tau_s) - p_target          # noqa: E731
    flo, fhi = f(lo), f(hi)
    if flo * fhi > 0:
        return None
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        fm = f(mid)
        if fm * flo > 0:
            lo, flo = mid, fm
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _ann(sigma_s):
    return round(100.0 * sigma_s * math.sqrt(365 * 86400), 1) if sigma_s else None


# ---- Kalshi -------------------------------------------------------------------
def _cents(v):
    x = _f(v)
    return round(x * 100.0, 2) if x is not None and 0 < x < 1 else None


def _fee(ticker, cents):
    try:
        import kalshi
        return kalshi.fee_for_market(ticker, cents)
    except Exception as e:
        errlog.note("CRYPTO-fee", e)
        return 7.0 * (cents / 100.0) * (1.0 - cents / 100.0) if cents else 0.0


def _quote(m, coin):
    """The compact row kept from one market (the raw hourly event answer is
    ~360 KB for bitcoin; only these fields survive the call)."""
    return {"ticker": m.get("ticker"), "rule": parse_rule(m, coin), "close_ts": _ts(m.get("close_time")),
            "open_ts": _ts(m.get("open_time")), "event": m.get("event_ticker"),
            "yes_bid": _cents(m.get("yes_bid_dollars")), "yes_bid_size": _f(m.get("yes_bid_size_fp")),
            "yes_ask_size": _f(m.get("yes_ask_size_fp")), "yes_ask": _cents(m.get("yes_ask_dollars")),
            "no_bid": _cents(m.get("no_bid_dollars")), "no_ask": _cents(m.get("no_ask_dollars")),
            "volume": _f(m.get("volume_fp"))}


def m15_batch(now=None, fresh=False):
    """The five coins' open fifteen-minute markets in ONE read (`tickers=`, the tickers built from the next
    quarter-hour as the book recorder builds them): {"close": ts, "rows": {coin: quote}}. One URL for every coin,
    every worker and the recorder, so Kalshi's edge serves it to all of them for its 15 s. A coin whose ticker
    the answer does not carry is simply absent (m15_market reads its series instead)."""
    close = next_close(now or time.time(), 900)
    tickers = {m15_ticker(COINS[c]["m15"], close): c for c in COINS}

    def fetch():
        ms = (_kalshi("/markets?tickers=" + ",".join(tickers)) or {}).get("markets") or []
        rows = {}
        for m in ms:
            coin = tickers.get(m.get("ticker"))
            if coin and m.get("close_time") and m.get("rules_primary"):
                rows[coin] = _quote(m, coin)
        return {"close": close, "rows": rows}
    return _kcached(("m15all",), KX_CDN_S, fetch, fresh=fresh, ok=lambda v: v.get("close") == close)


def m15_series(coin, fresh=False):
    """The open fifteen-minute market read by its series (the fallback when the batch does not carry it)."""
    series = COINS[coin]["m15"]

    def fetch():
        ms = (_kalshi(f"/markets?series_ticker={series}&status=open&limit=5") or {}).get("markets") or []
        ms = [m for m in ms if m.get("close_time")]
        return _quote(min(ms, key=lambda m: m["close_time"]), coin) if ms else None
    return _kcached(("m15", coin), KX_CDN_S, fetch, fresh=fresh,
                    ok=lambda v: v is None or (v.get("close_ts") or 0) > time.time())


def m15_market(coin, fresh=False, batch=None):
    """The open fifteen-minute market for `coin`: from the batched read (`batch`, or one fetched here), else its
    series. Every time and strike is still Kalshi's own (the market's fields and rules text)."""
    if batch is None:
        try:
            batch = m15_batch(fresh=fresh)
        except Paced:
            raise
        except Exception as e:
            errlog.note("CRYPTO-m15-batch", e)
            batch = {}
    q = (batch.get("rows") or {}).get(coin)
    return q if q else m15_series(coin, fresh=fresh)


_ET = None


def _et():
    global _ET
    if _ET is None:
        from zoneinfo import ZoneInfo
        _ET = ZoneInfo("America/New_York")
    return _ET


def hourly_event_ticker(series, close_utc):
    """Kalshi names an hourly event by its close in Eastern time,
    <series>-YYMONDDHH (KXBTCD-26NOV2705 closes 5 AM ET = 10:00 UTC on
    2026-11-27, read live)."""
    et = close_utc.astimezone(_et())
    return f"{series}-{et:%y}{et.strftime('%b').upper()}{et:%d}{et:%H}"


def hourly_markets(coin, now=None, fresh=False, ttl=KX_CDN_S):
    """The next hour's above/below ladder for `coin`, compact. `ttl`: 15 s while the Hourly tab is the one shown
    (the edge's own cache time), a minute otherwise -- a 188-strike ladder is a 50-token read and ~360 KB."""
    series = COINS[coin]["hourly"]
    now = now or time.time()
    close = datetime.fromtimestamp(now, timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    ev = hourly_event_ticker(series, close)

    def fetch():
        ms = (_kalshi(f"/markets?event_ticker={ev}&limit=400") or {}).get("markets") or []
        rows = [_quote(m, coin) for m in ms]
        rows = [r for r in rows if r["rule"] and r["rule"]["op"] == ">"]
        return {"event": ev, "close_ts": close.timestamp(), "unpriced": len(ms) - len(rows),
                "markets": sorted(rows, key=lambda r: r["rule"]["strike"])}
    # keyed on the coin alone (an event-keyed cache would gain a key an hour,
    # forever); a cached ladder for an hour already gone is fetched again
    return _kcached(("hourly", coin), ttl, fetch, fresh=fresh, ok=lambda v: v.get("event") == ev, shared=True)


def _edges(ticker, p, q):
    """Fee-in edge in cents per contract, buying at the ASK on each side."""
    out = {}
    for side, ask, prob in (("yes", q.get("yes_ask"), p), ("no", q.get("no_ask"), 1.0 - p)):
        if ask is None or prob is None:
            out[side] = None
            continue
        fee = _fee(ticker, ask)
        out[side] = round(100.0 * prob - ask - fee, 1)
        out[side + "_fee"] = round(fee, 2)
    return out


def price_row(q, level, sigma_s, now):
    """One market priced: the model, its volatility band, Kalshi's book, the
    implied volatility and the fee-in edges."""
    rule = q.get("rule")
    row = dict(q)
    tau = (q.get("close_ts") or now) - now
    row["tau_s"] = round(tau, 1)
    row["in_window"] = bool(tau < WINDOW_S)
    bid, ask = q.get("yes_bid"), q.get("yes_ask")
    mid = (bid + ask) / 2.0 if bid is not None and ask is not None and ask > bid else None
    row["kalshi_mid"] = round(mid, 2) if mid is not None else None
    row["spread_c"] = round(ask - bid, 2) if mid is not None else None
    if not rule or tau <= 0:
        row["p_model"] = None
        return row
    p = p_yes(rule, level, sigma_s, tau)
    row["p_model"] = round(p, 4) if p is not None else None
    if p is None:
        return row
    # the band: the same model at 0.8x and 1.25x the volatility -- how much the
    # figure leans on a volatility estimate that is itself noisy
    a, b = p_yes(rule, level, sigma_s * 0.8, tau), p_yes(rule, level, sigma_s * 1.25, tau)
    row["p_band"] = [round(min(a, b), 4), round(max(a, b), 4)]
    sd = settle_sd(sigma_s, tau)
    row["z"] = round(math.log(level / rule["strike"]) / sd, 2) if sd > 0 else None
    iv = implied_vol(rule, level, tau, mid / 100.0) if mid is not None else None
    row["implied_vol_ann_pct"] = _ann(iv)
    if mid is not None and iv is None and 2.0 < mid < 98.0:
        # seen live 2026-11-27: two minutes out, proxy 1.2 bp over the strike,
        # model 57%, Kalshi 81.5c -- no volatility reaches 81.5% from that level
        row["iv_note"] = ("no volatility reconciles the model with Kalshi's price: the market is reading the index "
                          "at a different level than the proxy (or knows the seconds already averaged)")
    row["edge"] = _edges(q["ticker"], p, q)
    row["what_if"] = what_if(rule, level, sigma_s, tau)
    row["p_cross"] = p_cross(level, rule["strike"], sigma_s, tau)
    row["signal"] = signal(row)
    return row


# The "what if" panel (v2, 2026-11-27): the model's fair YES a minute from now if the level moves by
# these many basis points -- about $25 / $50 / $100 on bitcoin at $61k -- and the chance the level
# CROSSES the strike before the close. Both are the v1 model read forward, not a forecast of direction:
# no indicator beat the random walk on held-out history (research/reports/crypto_moves.md).
WHATIF_BP = (4, 8, 16)


def what_if(rule, level, sigma_s, tau):
    if not rule or not level or not sigma_s or tau <= 60 + WINDOW_S:
        return []
    out = []
    for bp in sorted({-b for b in WHATIF_BP} | set(WHATIF_BP)):
        lv = level * math.exp(bp / 1e4)
        out.append({"bp": bp, "move": round(lv - level, 6), "level": lv,
                    "p": round(p_yes(rule, lv, sigma_s, tau - 60), 4)})
    return out


def p_cross(level, strike, sigma_s, tau):
    """P(the level touches the strike at least once before the close) under the driftless walk: the
    reflection principle, 2 x (1 - Phi(|ln(L/K)| / sd)), the proxy's own distance from the index in the
    sd. The honest version of "when might it flip": a touch, not a settlement on the other side."""
    if not level or not strike or not sigma_s or tau <= 0:
        return None
    sd = math.sqrt(sigma_s ** 2 * tau + PROXY_SD ** 2)
    return round(min(1.0, 2.0 * (1.0 - _phi(abs(math.log(level / strike)) / sd))), 4)


def signal(row):
    """The paper signal for one market at this moment, by the v1 paper rule (fee-in edge at the ask of
    PAPER_EDGE_C or more). Every one is unproven while the record says the model loses to Kalshi."""
    if row.get("in_window"):
        return {"code": "none", "text": "no opportunity: inside the settlement window"}
    e = row.get("edge") or {}
    ys, ns = e.get("yes"), e.get("no")
    if ys is not None and ys >= PAPER_EDGE_C and (ns is None or ys >= ns):
        return {"code": "yes_entry", "text": f"YES entry: {ys:+.1f}c fee-in edge at the ask"}
    if ns is not None and ns >= PAPER_EDGE_C:
        return {"code": "no_entry", "text": f"NO entry: {ns:+.1f}c fee-in edge at the ask"}
    return {"code": "none", "text": f"no opportunity: no side clears {PAPER_EDGE_C:g}c after the fee"}


_RESEARCH = {}


def research():
    """The committed research verdicts the panels print (read once per process: the files change only
    with a deploy)."""
    if not _RESEARCH:
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research", "data", "crypto")
        for k, f in (("moves", "moves.json"), ("settlement_v1", "validation.json"), ("hybrid", "hybrid.json"),
                     ("regimes", "regimes.json"), ("scenarios", "scenarios.json")):
            try:
                with open(os.path.join(base, f), encoding="utf-8") as fh:
                    _RESEARCH[k] = json.load(fh)
            except (OSError, ValueError) as e:
                errlog.note("CRYPTO-research", e, path=f)
                _RESEARCH[k] = None
    m = _RESEARCH.get("moves") or {}
    v = _RESEARCH.get("settlement_v1") or {}
    return {"direction": {h: {k: d.get(k) for k in ("chosen", "passed", "gain_vs_rw_nats", "se_days",
                                                      "persistence_gain_vs_rw", "heldout_rows", "reversal_rate_heldout",
                                                      "reversal_bins", "heldout_up_rate", "weights", "weight_names",
                                                      "by_coin_diff_vs_rw")}
                          for h, d in (m.get("direction") or {}).items()},
            "settlement_drift": m.get("settlement_drift"), "intrawindow": m.get("intrawindow"),
            "proxy": m.get("proxy"), "untested": m.get("untested"),
            "settlement_v1": {"decision": v.get("decision"), "heldout_300": (v.get("heldout") or {}).get("300", {})
                              .get("pooled")},
            "hybrid": (_RESEARCH.get("hybrid") or {}).get("r2_hybrid"),
            "zero_delay_heldout": (((_RESEARCH.get("regimes") or {}).get("r4_delay") or {}).get("zero_delay") or {})
            .get("heldout"),
            "final_reversal": {k: {x: v.get(x) for x in ("passed", "challenger_gain_vs_null", "se_days",
                                                         "null_calibration_heldout", "base_rate_heldout")}
                               for k, v in ((_RESEARCH.get("hybrid") or {}).get("r1_final_reversal") or {}).items()
                               if isinstance(v, dict) and "passed" in v},
            "scenarios": {k: {x: v.get(x) for x in ("passed", "gain_vs_null_nats", "se_days", "by_coin_diff_vs_null",
                                                     "heldout_rates", "null_rates_mean", "heldout_rows")}
                          for k, v in (((_RESEARCH.get("scenarios") or {}).get("scenarios")) or {}).items()
                          if isinstance(v, dict) and "passed" in v},
            "uncertain": ((_RESEARCH.get("scenarios") or {}).get("uncertain")),
            "report": "research/reports/crypto_moves.md"}


# ---- the movement outlook (UI v3, research/crypto_scenarios.py, rule committed first in 7ddb640) ------------
# Direction bars at 30 s / 1 / 3 / 5 minutes and up / sideways / down scenarios at 3 and 5 minutes and to the
# 15-minute close. Every figure says what it is: VALIDATED (beat the random walk on held-out minutes by the rule),
# the RANDOM WALK's own (the null), UNCERTAIN (a validated model whose lean is inside the band where its leans
# were no better than a coin flip on development), or UNTESTED (30 s: no sub-minute history is held). A horizon
# longer than the time left is not shown. No path is drawn: probabilities only.
def outlook(direction, m15=None):
    _ = research()
    S = _RESEARCH.get("scenarios") or {}
    sc, unc, dec = S.get("scenarios") or {}, S.get("uncertain") or {}, S.get("decomposition") or {}
    hz = (direction or {}).get("horizons") or {}
    tau = (m15 or {}).get("tau_s")
    out = {"direction": [{"h_s": 30, "status": "untested", "p_up": None,
                          "why": "no sub-minute history is held to test a 30-second forecast on"}],
           "scenarios": [], "band": "the meaningful move, 2 one-minute SDs", "tested": bool(sc)}
    for h in ("1", "3", "5"):
        d = hz.get(h) or {}
        row = {"h_s": 60 * int(h), "p_up": d.get("p_up")}
        u = unc.get(h) or {}
        thr = u.get("threshold")
        if not d.get("passed") or d.get("p_up") is None:
            row.update(status="null", p_up=0.5, why="no indicator beat the random walk at this horizon")
        elif not unc:
            row.update(status="uncertain", why="the lean's noise band is not measured yet")
        elif thr is None or abs(d["p_up"] - 0.5) < thr:
            row.update(status="uncertain", threshold=thr,
                       why="inside the band where this model's leans were no better than a coin flip on development"
                       if thr is not None else "the rule found no lean size from which every lean beat a coin flip on development")
        else:
            row.update(status="validated", threshold=thr, heldout=u.get("heldout"))
        out["direction"].append(row)
    f = (direction or {}).get("feat")
    mu, sd = sc.get("mu") or {}, sc.get("sd") or {}
    keys = [("3", 3), ("5", 5)]
    if tau is not None and 60 <= tau < 900:
        keys.append(("close", max(1, min(14, int(tau // 60)))))
    for key, h in keys:
        pu = 1 - _phi(2.0 / (VOL_MULT * math.sqrt(h)))
        p = [pu, 1 - 2 * pu, pu]
        v = sc.get(key) or {}
        src, way = "null", None
        if v.get("passed") and f and mu:
            x = [1.0] + [(f[k] - mu[k]) / (sd[k] or 1.0) for k in v["weight_names"][1:] if k != "ln_h"]
            if key == "close":
                x.append(math.log(h))
            zu = math.log(p[0]) + sum(a * b for a, b in zip(v["weights_up"], x))
            zd = math.log(p[2]) + sum(a * b for a, b in zip(v["weights_down"], x))
            zs = math.log(p[1])
            m = max(zu, zd, zs)
            e = [math.exp(zu - m), math.exp(zs - m), math.exp(zd - m)]
            p = [y / sum(e) for y in e]
            src = "validated"
            # which way, apart from how far (crypto_scenarios.decompose): where the held-out gain was all in HOW
            # FAR the price moves (3 and 5 minutes), the moved mass is split evenly -- a lean the evidence does not
            # carry is never printed as a direction
            way = bool((dec.get(key) or {}).get("which_way_supported"))
            if not way:
                p = [(p[0] + p[2]) / 2, p[1], (p[0] + p[2]) / 2]
        out["scenarios"].append({"key": key, "h_s": 60 * h, "up": round(p[0], 4), "sideways": round(p[1], 4),
                                 "down": round(p[2], 4), "source": src, "tested": bool(v), "which_way": way,
                                 "gain_vs_null_nats": v.get("gain_vs_null_nats"), "se_days": v.get("se_days")})
    if f and f.get("sig"):
        out["band_frac"] = round(2 * f["sig"], 6)
    return out


# ---- the direction model (v2): the research's own features, its passed weights -------------------------
# research/crypto_moves.py tested momentum, RSI, MACD, EMAs, volatility regime, volume and range position at
# 1, 3 and 5 minutes (rule committed first, eceaf12). The all-feature logistic PASSED at every horizon by the
# rule's letter: +0.7 / +1.4 / +2.0 millinats a minute over the random walk (z 2.8 / 3.8 / 3.6, all five coins),
# almost all of it beyond the fortnight's drift -- short-horizon MEAN REVERSION (the momentum weights are
# negative at 3 and 5 minutes). It is a 1-3 point tilt (the held-out probabilities sat at 48-53%), it did NOT
# become a settlement edge (the drift test failed) and trading on it inside the window lost (research report).
# The two functions below are the research's, copied so production does not import research/ (guard CXM-SAME
# holds them equal on a fixture with gaps).
MOVE_WARM = 300
DIR_MINUTES = 900               # three Coinbase calls: the 240-minute volatility EWMA 92.6% converged
def move_grid(rows, t0, t1):
    """Coinbase rows [t, low, high, open, close, vol] -> contiguous (t, o, h, l, c, v) from t0 to t1; a
    missing minute carries the previous close, volume 0."""
    by = {int(r[0]): r for r in rows}
    out, last = [], None
    for t in range(t0, t1, 60):
        r = by.get(t)
        if r:
            last = float(r[4])
            out.append((t, float(r[3]), float(r[2]), float(r[1]), last, float(r[5])))
        elif last is not None:
            out.append((t, last, last, last, last, 0.0))
    return out


def move_features(g):
    """One causal pass over a minute grid: the feature dict at each index uses candles 0..i only (None
    during the warm-up). Every recursion is a running EMA or a bounded window, so this is also how an
    incremental indicator computes it."""
    a5, a9, a12, a21, a26 = (2 / 6.0, 2 / 10.0, 2 / 13.0, 2 / 22.0, 2 / 27.0)
    l60, l15, l240 = (1 - 0.5 ** (1 / 60.0), 1 - 0.5 ** (1 / 15.0), 1 - 0.5 ** (1 / 240.0))
    out = []
    e5 = e9 = e12 = e21 = e26 = sig = None
    v60 = v15 = v240 = 0.0
    ag = al = 0.0
    prev_r1 = 0.0
    closes = deque(maxlen=16)
    hi, lo = deque(), deque()
    vols, vsum = deque(), 0.0
    for i, (t, o, h, low, c, v) in enumerate(g):
        if e5 is None:
            e5 = e9 = e12 = e21 = e26 = c
            sig = 0.0
        e5 += a5 * (c - e5)
        e9 += a9 * (c - e9)
        e12 += a12 * (c - e12)
        e21 += a21 * (c - e21)
        e26 += a26 * (c - e26)
        macd = e12 - e26
        sig = macd if i == 0 else sig + a9 * (macd - sig)
        r1 = math.log(c / closes[-1]) if closes else 0.0
        v60 += l60 * (r1 * r1 - v60)
        v15 += l15 * (r1 * r1 - v15)
        v240 += l240 * (r1 * r1 - v240)
        ag += (max(r1, 0.0) - ag) / 14.0
        al += (max(-r1, 0.0) - al) / 14.0
        closes.append(c)
        while hi and hi[-1][1] <= h:
            hi.pop()
        hi.append((i, h))
        while lo and lo[-1][1] >= low:
            lo.pop()
        lo.append((i, low))
        while hi[0][0] <= i - 60:
            hi.popleft()
        while lo[0][0] <= i - 60:
            lo.popleft()
        vols.append(v)
        vsum += v
        if len(vols) > 60:
            vsum -= vols.popleft()
        if i < MOVE_WARM or v60 <= 0:
            out.append(None)
            prev_r1 = r1
            continue
        s = math.sqrt(v60)
        k = lambda n: math.log(c / closes[-1 - n]) / (s * math.sqrt(n))      # noqa: E731
        rng = hi[0][1] - lo[0][1]
        out.append({"m1": k(1), "m3": k(3), "m5": k(5), "m15": k(15), "acc": (r1 - prev_r1) / s,
                    "rsi": (ag / (ag + al) - 0.5) * 2 if ag + al > 0 else 0.0,
                    "macd": (macd - sig) / (c * s), "ema_gap": (e5 - e21) / (c * s), "px_ema9": (c - e9) / (c * s),
                    "vol_reg": 0.5 * math.log(max(v15, 1e-18) / max(v240, 1e-18)),
                    "vol_z": math.log((v + 1e-9) / (vsum / len(vols) + 1e-9)),
                    "range_pos": ((c - lo[0][1]) / rng - 0.5) if rng > 0 else 0.0, "sig": s})
        prev_r1 = r1
    return out




def direction_now(coin):
    """P(up) at each horizon whose test passed, from the last COMPLETE minute (Coinbase's newest candle is
    the minute in progress and is dropped), P(reversal) against the trailing 5-minute move, and the bars of
    the last two hours where the 5-minute reversal chance reached 60% (held-out: said 61.8%, hit 58.7%)."""
    res = research().get("direction") or {}
    sym = COINS[coin]["coinbase"]

    def fetch():
        now = int(time.time())
        end = now - now % 60 - 60                     # the last complete minute's start
        rows = []
        for k in range(3):
            t1 = end - k * 300 * 60
            t0 = t1 - 299 * 60
            rows += _get(f"https://api.exchange.coinbase.com/products/{sym}/candles?granularity=60"
                         f"&start={datetime.fromtimestamp(t0, timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
                         f"&end={datetime.fromtimestamp(t1, timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
        g = move_grid([r for r in rows if int(r[0]) <= end], end - (DIR_MINUTES - 1) * 60, end + 60)
        f = move_features(g)
        out = {"as_of": end + 60, "horizons": {}, "marks": [],
               "bars": [[b[0], b[2], b[3], b[4]] for b in g[-16:]],          # t, high, low, close
               "feat": f[-1] if f else None}
        if not f or f[-1] is None:
            return out
        trail = (g[-1][4] > g[-6][4]) - (g[-1][4] < g[-6][4])
        out["trailing_5m"] = trail

        def p_up(x, d):
            z = d["weights"][0] + sum(w * x[n] for w, n in zip(d["weights"][1:], d["weight_names"][1:]))
            return 1.0 / (1.0 + math.exp(-z))
        for hz, d in res.items():
            if not d.get("passed") or not d.get("weights"):
                out["horizons"][hz] = {"passed": False}
                continue
            p = p_up(f[-1], d)
            out["horizons"][hz] = {"passed": True, "p_up": round(p, 4),
                                   "p_reversal": round(1 - p if trail > 0 else p, 4) if trail else None}
        d5 = res.get("5") or {}
        if d5.get("passed") and d5.get("weights"):
            for i in range(max(5, len(g) - 120), len(g)):
                if f[i] is None:
                    continue
                tr = (g[i][4] > g[i - 5][4]) - (g[i][4] < g[i - 5][4])
                p = p_up(f[i], d5)
                pr = (1 - p if tr > 0 else p) if tr else None
                if pr is not None and pr >= 0.6:
                    out["marks"].append([g[i][0], round(pr, 3), tr])
        return out
    return _cached(("direction", coin), 30, fetch)


# ---- the FINAL reversal (v2 stage 2; research/crypto_hybrid.py R1, rule committed first in df45623) --------
# The random walk answers "was that the last dip?" analytically (first passage): P(no new low below the
# window's low L before the close) = 2 Phi(ln(x/L) / (sigma sqrt tau)) - 1, likewise for the high, and the
# reflection principle for touching the strike again. On held-out history that null was badly calibrated
# (said 4%, hit 13%; said 45%, hit 52%: minute data and ticks hold more "no new extreme" than a continuous walk)
# and a momentum challenger beat it past 2 SE for all three questions, so the panel shows the challenger with
# the null beside it. Historical extremes were training LABELS only; nothing here reads a future bar.
SWING_RATIO = 0.132     # realized / walk-predicted remaining zigzag legs of 2 one-minute SDs, held-out (0.201 / 1.519)


def _logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def final_reversal(m15, direction, sigma_s=None):
    """For the open 15-minute window: P(the low so far is the final low), P(the high so far is the final
    high), P(the level touches the strike again) -- the walk's null and the challenger that beat it -- plus
    the expected remaining swings (the walk's figure scaled by what was measured), the expected time to the
    next 2-SD move against the current leg, and the moves the YES and NO contracts need to pay a round trip."""
    if not m15 or not m15.get("rule") or not direction or not direction.get("bars") or not direction.get("feat"):
        return None
    R = ((_RESEARCH.get("hybrid") or {}).get("r1_final_reversal")) if _RESEARCH else None
    if R is None:
        research()
        R = (_RESEARCH.get("hybrid") or {}).get("r1_final_reversal") or {}
    T = m15["close_ts"]
    t = direction["as_of"]
    bars = [b for b in direction["bars"] if T - 900 <= b[0] < t]
    tau = T - t
    if not bars or tau <= 0:
        return None
    f = direction["feat"]
    sig = sigma_s or (VOL_MULT * f["sig"] / math.sqrt(60.0))
    x, lo, hi = bars[-1][3], min(b[2] for b in bars), max(b[1] for b in bars)
    k = m15["rule"]["strike"]
    sd = sig * math.sqrt(tau)
    null = {"final_low": max(0.0, 2 * _phi(math.log(x / lo) / sd) - 1) if x >= lo else 0.0,
            "final_high": max(0.0, 2 * _phi(math.log(hi / x) / sd) - 1) if hi >= x else 0.0,
            "touch": min(1.0, 2 * (1 - _phi(abs(math.log(x / k)) / sd)))}
    out = {"as_of": t, "tau_s": tau, "level": x, "window_low": lo, "window_high": hi, "null": {}, "model": {}}
    for lab, pn in null.items():
        d = R.get(lab) or {}
        out["null"][lab] = round(pn, 4)
        if d.get("passed") and d.get("weights"):
            w = d["weights"]
            z = w[0] + w[1] * _logit(pn) + sum(wi * f[n] for wi, n in zip(w[2:], d["weight_names"][2:]))
            out["model"][lab] = round(1 / (1 + math.exp(-z)), 4)
    delta = 2 * f["sig"]                                       # a "meaningful" move: 2 one-minute SDs
    out["swings_expected"] = round(SWING_RATIO * sig ** 2 * tau / delta ** 2, 2)
    out["meaningful"] = meaningful(m15["rule"], x, lo, hi, delta, sig, tau)
    # the current leg: from whichever extreme came last; the time for the walk's drawdown from the leg's
    # extreme to reach delta (reflected Brownian motion: (delta^2 - d^2) / sigma^2)
    i_lo = max(i for i, b in enumerate(bars) if b[2] == lo)
    i_hi = max(i for i, b in enumerate(bars) if b[1] == hi)
    up = i_lo > i_hi
    ext = max(b[1] for b in bars[i_lo:]) if up else min(b[2] for b in bars[i_hi:])
    dd = abs(math.log(ext / x))
    out["leg"] = "up" if up else "down"
    out["next_reversal_s"] = round(max(0.0, delta ** 2 - dd ** 2) / sig ** 2) if dd < delta else 0
    out["persist_to_close"] = round(_survive(dd, delta, sig, tau), 4)
    # executable: how far the level must move for a $10 buy now to be sold for a profit after both fees
    need = {}
    for side in ("yes", "no"):
        ask, bid = m15.get(f"{side}_ask"), m15.get(f"{side}_bid")
        if ask is None or bid is None:
            continue
        n = contracts_for_dollars(1000, ask)
        if n <= 0:
            continue
        cost = n * ask + order_fee_c(ask, n)
        be = (cost + 1.0) / n                                  # the bid that returns the cost after its own fee
        while be < 100 and n * be - order_fee_c(be, n) < cost:
            be += 0.5
        need[side] = {"contracts": n, "cost_c": cost, "breakeven_bid_c": round(be, 1),
                      "move_c": round(be - bid, 1)}
    out["round_trip"] = need
    return out


def meaningful(rule, x, lo, hi, delta, sig, tau):
    """UI v3 (2026-11-28): what "meaningful" means, in price and in contract value, and the walk's chance of a
    MEANINGFUL new extreme. A marginal new low (a cent past the old one) breaks "the low held" -- the figure the
    challenger was validated on -- but it is no reversal anyone could trade, so the page shows beside it the walk's
    chance of a new low at least one meaningful move (2 one-minute SDs, the swing count's own unit) past the old
    one. That figure is the RANDOM WALK's and UNVALIDATED: the walk's any-size final low was the figure the
    challenger beat (said 4% where 13% held, crypto_hybrid.md), so it is labelled, never blended."""
    sd = sig * math.sqrt(tau)
    out = {"move_frac": round(delta, 6), "move_usd": round(x * (math.exp(delta) - 1), 6),
           "basis": "2 one-minute standard deviations of the recent volatility"}
    p0, pu, pd = (p_yes(rule, v, sig, tau) for v in (x, x * math.exp(delta), x * math.exp(-delta)))
    out["yes_c_per_contract"] = round(50 * (abs(pu - p0) + abs(p0 - pd)), 2) if None not in (p0, pu, pd) else None
    if sd > 0:
        out["new_low_walk"] = round(min(1.0, 2 * (1 - _phi((math.log(x / lo) + delta) / sd))), 4)
        out["new_high_walk"] = round(min(1.0, 2 * (1 - _phi((math.log(hi / x) + delta) / sd))), 4)
    return out


def _survive(d, delta, sig, tau, terms=4000):
    """P(a driftless walk's drawdown from its running extreme, now d, stays under delta for tau seconds):
    reflected at 0, absorbed at delta -- the heat equation's cosine series. Near tau = 0 the series is only
    conditionally convergent (partial sums swing by ~4/(pi N)), so it stops once the terms are negligible and
    otherwise returns the mean of the last two partial sums (error ~1/N^2)."""
    if d >= delta:
        return 0.0
    a = sig ** 2 * tau / delta ** 2
    s = prev = 0.0
    for k in range(terms):
        n = 2 * k + 1
        e = math.exp(-(n * math.pi) ** 2 * a / 8)
        prev = s
        s += (4 / math.pi) * ((-1) ** k) / n * math.cos(n * math.pi * d / (2 * delta)) * e
        if e < 1e-15:
            break
    else:
        s = 0.5 * (s + prev)
    return min(1.0, max(0.0, s))


# ---- the market windows (UI v3, 2026-11-28): 15 Minute, Hourly, Daily ------------------------------------------
# Every time, strike and rule comes from Kalshi's own metadata (open_time, close_time, the strike fields, the
# rules text), never a clock rule: the markets differ by coin and Kalshi can move them. Daily is the event that
# closes at 5 PM Eastern (event tickers <series>-YYMONDD17, read 2026-11-28 for all five coins); a coin with
# none open within 26 hours has no Daily tab. The previous window keeps ITS OWN strike.
def _settled_m15(coin, open_ts=None):
    """The last settled 15-minute market: its window, its own strike and its official settlement average. It
    changes once a quarter-hour, so it is kept five minutes and asked again only when it is not the window that
    closed where the open one began (`open_ts`)."""
    series = COINS[coin]["m15"]

    def fetch():
        ms = (_kalshi(f"/markets?series_ticker={series}&status=settled&limit=1") or {}).get("markets") or []
        if not ms:
            return None
        m = ms[0]
        r = parse_rule(m, coin)
        return {"ticker": m.get("ticker"), "open_ts": _ts(m.get("open_time")), "close_ts": _ts(m.get("close_time")),
                "strike": r["strike"] if r else None, "settle": _f(m.get("expiration_value")),
                "result": str(m.get("result") or "").lower() or None}
    return _kcached(("settled15", coin), 300, fetch, shared=True,
                    ok=lambda v: open_ts is None or bool(v and v.get("close_ts") and abs(v["close_ts"] - open_ts) < 1))


def _event_settle(event):
    """A settled event's official value (every strike of one event shares it) and its strikes."""
    ms = (_kalshi(f"/markets?event_ticker={event}&limit=400") or {}).get("markets") or []
    vals = [_f(m.get("expiration_value")) for m in ms if _f(m.get("expiration_value"))]
    strikes = [r["strike"] for r in (parse_rule(m) for m in ms) if r and r.get("op") == ">"]
    return (vals[0] if vals else None), strikes, (ms[0] if ms else {})


def _prev_hour(coin, close_ts):
    series = COINS[coin]["hourly"]
    prev_close = close_ts - 3600
    ev = hourly_event_ticker(series, datetime.fromtimestamp(prev_close, timezone.utc))

    def fetch():
        settle, strikes, m = _event_settle(ev)
        own = min(strikes, key=lambda k: abs(k - settle)) if settle and strikes else None
        return {"event": ev, "open_ts": prev_close - 3600, "close_ts": prev_close, "settle": settle, "strike": own,
                "strike_basis": "the strike nearest its settlement value (an hourly event lists many strikes)"}
    # a settled hour never changes: kept the hour, asked again only for a new hour or while unsettled
    return _kcached(("prevhour", coin), 3600, fetch, shared=True,
                    ok=lambda v: v.get("event") == ev and v.get("settle") is not None)


def daily_event(coin, now=None):
    """The open event of the coin's hourly series that closes at 5 PM Eastern within the next 26 hours, or None."""
    series = COINS[coin]["hourly"]
    now = now or time.time()

    def fetch():
        evs = (_kalshi(f"/events?series_ticker={series}&status=open&limit=50") or {}).get("events") or []
        out = []
        for e in evs:
            t = _ts(e.get("strike_date") or e.get("close_time"))
            if t and datetime.fromtimestamp(t, timezone.utc).astimezone(_et()).hour == 17:
                out.append((t, e.get("event_ticker")))
        return sorted(out)
    for t, ev in _kcached(("dailyev", coin), 900, fetch, shared=True):
        if now < t <= now + 26 * 3600:
            return ev, t
    return None


def _ladder_window(coin, ev, level, sigma, now, kind, ttl=30):
    def fetch():
        ms = (_kalshi(f"/markets?event_ticker={ev}&limit=400") or {}).get("markets") or []
        rows = [_quote(m, coin) for m in ms]
        return {"event": ev, "rows": [r for r in rows if r["rule"] and r["rule"]["op"] == ">"]}
    # the QUOTES are what is kept (shared by the workers); the pricing below is redone on every board. An empty
    # ladder fails `ok`, so it is asked again (after the edge's 15 s), never kept as "no daily market"
    rows = _kcached(("dailywin", coin), ttl, fetch, shared=True,
                    ok=lambda v: v.get("event") == ev and bool(v.get("rows")))["rows"]
    if not rows or not level:
        return None
    tgt = min(rows, key=lambda r: abs(r["rule"]["strike"] - level))
    row = price_row(tgt, level, sigma, now)
    return {"kind": kind, "event": ev, "ticker": row["ticker"], "open_ts": row.get("open_ts"),
            "close_ts": row["close_ts"], "strikes": len(rows), "target": row,
            "target_basis": "the listed strike nearest the level now (the event lists %d)" % len(rows)}


def windows(coin, out, level, sigma, now, tab=None):
    """The three tabs' windows for the board: times and targets from Kalshi's metadata."""
    w = {}
    m = out.get("m15")
    if m:
        w["m15"] = {"kind": "m15", "ticker": m["ticker"], "open_ts": m.get("open_ts") or (m["close_ts"] - 900),
                    "close_ts": m["close_ts"], "target": m}
        try:
            w["m15"]["previous"] = _settled_m15(coin, w["m15"]["open_ts"])
        except Exception as e:
            _note("CRYPTO-prev15", e, path=coin)
    h = out.get("hourly")
    if h and h.get("markets") and level:
        tgt = min(h["markets"], key=lambda r: abs(r["rule"]["strike"] - level))
        w["hourly"] = {"kind": "hourly", "event": h["event"], "ticker": tgt["ticker"],
                       "open_ts": tgt.get("open_ts") or (h["close_ts"] - 3600), "close_ts": h["close_ts"],
                       "target": tgt, "target_basis": "the listed strike nearest the level now"}
        try:
            w["hourly"]["previous"] = _prev_hour(coin, h["close_ts"])
        except Exception as e:
            _note("CRYPTO-prevhour", e, path=coin)
    try:
        d = daily_event(coin, now)
        # the event's name travels apart from its window, so the page can tell "Kalshi lists no daily market" from
        # "the daily market's ladder could not be read this time" (a None is refetched next board, never cached)
        w["daily_event"] = d[0] if d else None
        w["daily"] = None
        if d:
            w["daily"] = _ladder_window(coin, d[0], level, sigma, now, "daily",
                                        ttl=KX_CDN_S if tab == "daily" else 30 if tab is None else 60)
    except Exception as e:
        _note("CRYPTO-daily", e, path=coin)
        w["daily"] = None
    return w


def board(coin, tab=None):
    """Everything the tab shows for one coin, one call. Light: a few cached
    HTTP GETs and closed-form arithmetic (no simulation). `tab` is the market tab on screen: its ladder is read
    at the edge's 15 s, the other tabs' once a minute."""
    coin = coin.upper()
    if coin not in COINS:
        raise ValueError(f"unknown coin {coin}")
    if not ENABLED:
        return {"coin": coin, "coins": list(COINS), "off": True,
                "note": "the crypto terminal is switched off (VIGIL_CRYPTO=off)"}
    now = time.time()
    px = proxy(coin)
    level = px.get("price")
    try:
        sigma = realised_vol(coin)
    except Exception as e:
        errlog.note("CRYPTO-vol", e, path=coin)
        sigma = None
    rec = record_summary()
    out = {"coin": coin, "coins": list(COINS), "ts": now, "proxy": px, "sigma_s": sigma,
           "sigma_ann_pct": _ann(sigma), "paper_only": True, "symbol": COINS[coin]["coinbase"],
           "model": {"name": "driftless random walk at realised volatility, settlement-average aware",
                     "vol_halflife_min": VOL_HALFLIFE_MIN, "vol_mult": VOL_MULT, "proxy_sd": PROXY_SD,
                     "window_s": WINDOW_S, "validation": "research/reports/crypto_validation.md"},
           "edges_proven": bool(rec and rec.get("decided") == "model"),
           "record": rec}
    try:
        out["direction"] = direction_now(coin)
    except Exception as e:
        errlog.note("CRYPTO-direction", e, path=coin)
        out["direction"] = None
    try:
        q = m15_market(coin)
        out["m15"] = price_row(q, level, sigma, now) if q else None
        out["final"] = final_reversal(out["m15"], out.get("direction"))      # the research's own sigma
        out["outlook"] = outlook(out.get("direction"), out["m15"])
    except Exception as e:
        _note("CRYPTO-m15", e, path=coin)
        out["m15"] = None
    try:
        h = hourly_markets(coin, now, ttl=KX_CDN_S if tab in (None, "hourly") else 60)
        if h and level:
            near = sorted(h["markets"], key=lambda r: abs(r["rule"]["strike"] - level))[:9]
            out["hourly"] = {"event": h["event"], "close_ts": h["close_ts"], "unpriced": h["unpriced"],
                             "markets": [price_row(r, level, sigma, now)
                                         for r in sorted(near, key=lambda r: r["rule"]["strike"])]}
        else:
            out["hourly"] = None
    except Exception as e:
        _note("CRYPTO-hourly", e, path=coin)
        out["hourly"] = None
    try:
        out["windows"] = windows(coin, out, level, sigma, now, tab)
    except Exception as e:
        _note("CRYPTO-windows", e, path=coin)
        out["windows"] = {}
    out["kalshi"] = kalshi_status()
    return out


# ---- the paper record: logged before the close, graded off Kalshi's settlement ----
def _db_path():
    explicit = os.environ.get("CRYPTO_DB")
    if explicit:
        return explicit
    beside = os.environ.get("PREDLOG_DB") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "predlog.db")
    return os.path.join(os.path.dirname(os.path.abspath(beside)), "crypto_record.db")


_db_lock = threading.Lock()
TABLE = "cx_forecasts"          # never one of store._CRYPTO_TABLES (that drop is one-way; guard CX-DROP)
# The looks, seconds before the close. One row per market per look, written
# once (the primary key). Every look is at least a full settlement window
# before the close, so nothing logged has seen a second of the average.
CHECKPOINTS = {"m15": (600, 300, 120, 60), "hourly": (1800, 900, 300)}
DECISION_LOOK = {"m15": 300, "hourly": 900}
HOURLY_STRIKES = 5               # the strikes nearest the level, per hourly look
PAPER_EDGE_C = 3.0               # the paper rule buys a side whose fee-in edge clears this, at the decision look
# Retention (measured 2026-11-27, tests/guards_auto_crypto.py CX-STORE): the
# schedule logs 3,720 rows a day (5 coins x 96 fifteen-minute markets x 4 looks
# + 5 coins x 24 hours x 3 looks x 5 strikes) at 229 bytes a row in the file,
# 0.85 MB a day. Every look is kept DETAIL_DAYS, then only the decision look
# (1,080 rows a day) until KEEP_DAYS: 231,360 rows, ~53 MB at steady state. The
# disk is 1 GB and shared with every other store (render.yaml), and a year of
# detail was 109 MB, so six months. The row cap sits above the schedule in
# case it ever logs more than it should.
DETAIL_DAYS = 14
KEEP_DAYS = 180
MAX_ROWS = 300_000
DEAD_S = 7 * 86400               # a market unsettled a week after its close is void, never scored


def _conn(new=False):
    c = sqlite3.connect(_db_path(), timeout=30)
    if new:
        # incremental auto-vacuum must be set on a new file BEFORE WAL mode and
        # the first table (measured: set after WAL it reads back 0 and a prune
        # never shrinks the file); on a file that already has tables it is a no-op
        c.execute("PRAGMA auto_vacuum=INCREMENTAL")
    c.execute("PRAGMA journal_mode=WAL")
    # SQLite's own LN exists only when it was built with its math functions;
    # the record's log loss must not depend on how Debian built it.
    c.create_function("LN", 1, math.log, deterministic=True)
    return c


def init_db():
    with _db_lock, contextlib.closing(_conn(new=True)) as c:
        # pruned pages are handed back to the disk (prune): the file stays the
        # size of what is kept
        with c:
            c.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
                ticker TEXT NOT NULL, look_s INTEGER NOT NULL, coin TEXT NOT NULL, kind TEXT NOT NULL,
                logged_ts REAL NOT NULL, close_ts REAL NOT NULL, tau_s REAL NOT NULL, level REAL, strike REAL,
                op TEXT, sigma_s REAL, p_model REAL, yes_bid REAL, yes_ask REAL, no_ask REAL,
                fee_yes REAL, fee_no REAL, n_sources INTEGER,
                result INTEGER, settle_value REAL, graded_ts REAL,
                PRIMARY KEY (ticker, look_s)) WITHOUT ROWID""")
            # partial: only the ungraded rows (a few hundred at any time) are
            # indexed; a full (result, close_ts) index cost ~60 bytes on every row
            c.execute(f"CREATE INDEX IF NOT EXISTS cx_open ON {TABLE} (close_ts) WHERE result IS NULL")
            _create_v3(c)


def _log_row(c, coin, kind, look, row, level, sigma, n_sources, now):
    """One pre-close row. Refused unless it is at least a settlement window
    before its close and its book and level were read at this look."""
    rule = row.get("rule")
    tau = row["close_ts"] - now
    if not rule or row.get("p_model") is None or tau < WINDOW_S:
        return False
    e = row.get("edge") or {}
    c.execute(f"""INSERT OR IGNORE INTO {TABLE} (ticker, look_s, coin, kind, logged_ts, close_ts, tau_s, level,
                 strike, op, sigma_s, p_model, yes_bid, yes_ask, no_ask, fee_yes, fee_no, n_sources)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (row["ticker"], look, coin, kind, now, row["close_ts"], round(tau, 1), level, rule["strike"],
               rule["op"], sigma, row["p_model"], row.get("yes_bid"), row.get("yes_ask"), row.get("no_ask"),
               e.get("yes_fee"), e.get("no_fee"), n_sources))
    return True


def due_look(tau, looks, slack=45):
    """The look this moment falls on: within `slack` seconds AFTER it (the
    loop wakes on each look's second, so each is caught once; a late wake past
    the slack logs nothing rather than a row with less time left than its
    look says)."""
    for cp in looks:
        if cp - slack < tau <= cp:
            return cp
    return None


@_recorder
def log_tick(now=None):
    """One look: every coin's open fifteen-minute market and its hourly strikes
    nearest the level, logged at their looks. Everything is fetched fresh at
    this moment (never a cached quote from before it). The five fifteen-minute markets are ONE read
    (m15_batch), made only when a fifteen-minute look is due by the clock: the hourly looks at :30 and :45
    used to read all five for nothing (ten reads an hour)."""
    now = now or time.time()
    n = 0
    batch = None
    if due_look(next_close(now, 900) - now, CHECKPOINTS["m15"]):
        try:
            batch = m15_batch(now, fresh=True)
        except Exception as e:
            # the batch was refused after its spaced retries: this look's fifteen-minute rows are lost, and the
            # five series are NOT read one by one into the same throttle (that was the old burst)
            errlog.note("CRYPTO-log", e, path="m15-batch")
            batch = None
    for coin in COINS:
        try:
            rows = []
            q = m15_market(coin, fresh=True, batch=batch) if batch is not None else None
            cp15 = due_look(q["close_ts"] - now, CHECKPOINTS["m15"]) if q and q.get("close_ts") else None
            close_h = (math.floor(now / 3600.0) + 1) * 3600.0
            cph = due_look(close_h - now, CHECKPOINTS["hourly"])
            if not cp15 and not cph:
                continue
            px = proxy(coin, fresh=True)
            level = px.get("price")
            sigma = realised_vol(coin)
            if not level or not sigma:
                continue
            if cp15:
                rows.append(("m15", cp15, price_row(q, level, sigma, now)))
            if cph:
                h = hourly_markets(coin, now, fresh=True)
                for r in sorted(h["markets"], key=lambda r: abs(r["rule"]["strike"] - level))[:HOURLY_STRIKES]:
                    rows.append(("hourly", cph, price_row(r, level, sigma, now)))
            pred = None
            if cp15:
                try:
                    dn = direction_now(coin)
                    pred = (dn, final_reversal(rows[0][2], dn), None)
                    try:
                        pred = pred[:2] + (scen_row(dn, rows[0][2]["close_ts"]),)
                    except Exception as e:                     # the scenarios never cost the forecast its row
                        errlog.note("CRYPTO-scen", e, path=coin)
                except Exception as e:
                    errlog.note("CRYPTO-pred", e, path=coin)
            if rows:
                with _db_lock, contextlib.closing(_conn()) as c, c:
                    for kind, cp, row in rows:
                        n += bool(_log_row(c, coin, kind, cp, row, level, sigma, px.get("n_sources"), now))
                    if pred and log_pred(c, coin, cp15, rows[0][2], pred[0], pred[1], now):
                        log_scen(c, coin, cp15, rows[0][2], pred[0], pred[2], now)
        except Exception as e:
            errlog.note("CRYPTO-log", e, path=coin)
    return n


@_recorder
def grade_tick(now=None, max_markets=200, batch=20):
    """Grade rows whose market has closed, off Kalshi's own result and its
    official settlement value: one batched read (`tickers=`, twenty a call --
    a hundred answered 429 on 2026-11-27), oldest first; a refused fetch ends
    the pass; a market still unsettled a week after its close is void (-1)."""
    now = now or time.time()
    with _db_lock, contextlib.closing(_conn()) as c:
        tickers = [r[0] for r in c.execute(
            f"""SELECT ticker FROM {TABLE} WHERE result IS NULL AND close_ts < ?
                GROUP BY ticker ORDER BY MIN(close_ts) LIMIT ?""", (now - 90, max_markets))]
    graded = 0
    for i in range(0, len(tickers), batch):
        part = tickers[i:i + batch]
        try:
            ms = (_kalshi("/markets?tickers=" + ",".join(part)) or {}).get("markets") or []
        except Exception as e:
            errlog.note("CRYPTO-grade", e, path=part[0])
            break
        with _db_lock, contextlib.closing(_conn()) as c, c:
            for m in ms:
                res = str(m.get("result") or "").lower()
                if res in ("yes", "no"):
                    c.execute(f"UPDATE {TABLE} SET result=?, settle_value=?, graded_ts=? WHERE ticker=?",
                              (1 if res == "yes" else 0, _f(m.get("expiration_value")), now, m.get("ticker")))
                    graded += 1
            c.execute(f"UPDATE {TABLE} SET result=-1, graded_ts=? WHERE result IS NULL AND close_ts < ?",
                      (now, now - DEAD_S))
        time.sleep(0.3)
    return graded


def prune(now=None):
    """The storage bound: every look DETAIL_DAYS, the decision look to
    KEEP_DAYS, never more than MAX_ROWS (oldest first); freed pages go back
    to the disk."""
    now = now or time.time()
    with _db_lock, contextlib.closing(_conn()) as c:
        with c:
            c.execute(f"""DELETE FROM {TABLE} WHERE close_ts < ? AND look_s != (CASE kind WHEN 'm15' THEN
                          {DECISION_LOOK['m15']} ELSE {DECISION_LOOK['hourly']} END)""", (now - DETAIL_DAYS * 86400,))
            c.execute(f"DELETE FROM {TABLE} WHERE close_ts < ?", (now - KEEP_DAYS * 86400,))
            over = c.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0] - MAX_ROWS
            if over > 0:
                # exactly `over` rows, oldest closes first (a cut on close_ts alone
                # kept every row tied at the cut: 1,005 under a 1,000 cap)
                c.execute(f"""DELETE FROM {TABLE} WHERE (ticker, look_s) IN
                              (SELECT ticker, look_s FROM {TABLE} ORDER BY close_ts LIMIT ?)""", (over,))
            _prune_v3(c, now)
        # executescript steps the pragma to completion; a plain execute steps it
        # once and frees ONE page (measured: 1,056 free pages, one returned)
        c.executescript("PRAGMA incremental_vacuum;")


def record(coin=None, kind=None, look=None):
    """The graded record as SQL sums -- never a fetchall over the table (the
    removed recorder's backtest read ~1M rows into one worker as dicts).

    Per row: the model's probability and Kalshi's mid at the same look, log
    loss and Brier on the rows priced both ways, the paired difference's SE
    (one row per market at a single look), ten reliability bins each, the
    proxy's distance from the official average at the last look, and the
    paper rule: one contract on the side whose fee-in edge at the ask clears
    PAPER_EDGE_C at the decision look, its running P/L and drawdown by an SQL
    window over the close times."""
    where, args = ["result IN (0, 1)", "p_model IS NOT NULL"], {"e": PAPER_EDGE_C}
    if coin:
        where.append("coin = :coin")
        args["coin"] = coin
    if kind:
        where.append("kind = :kind")
        args["kind"] = kind
    w_all = " AND ".join(where)
    look_w = "look_s = :look" if look else \
        f"look_s = (CASE kind WHEN 'm15' THEN {DECISION_LOOK['m15']} ELSE {DECISION_LOOK['hourly']} END)"
    if look:
        args["look"] = int(look)
    w = f"{w_all} AND {look_w}"
    pm = "MIN(MAX(p_model, 0.001), 0.999)"
    mm = "MIN(MAX((yes_bid + yes_ask) / 200.0, 0.001), 0.999)"
    two = "yes_bid IS NOT NULL AND yes_ask IS NOT NULL AND yes_ask > yes_bid"
    llm = f"-(result * LN({pm}) + (1 - result) * LN(1 - {pm}))"
    llk = f"-(result * LN({mm}) + (1 - result) * LN(1 - {mm}))"
    q = f"""SELECT COUNT(*), SUM({llm}), SUM((p_model - result) * (p_model - result)), SUM(result),
                   MIN(close_ts), MAX(close_ts), COUNT(DISTINCT CAST(close_ts / 86400 AS INTEGER)),
                   SUM(CASE WHEN {two} THEN 1 ELSE 0 END),
                   SUM(CASE WHEN {two} THEN {llm} END), SUM(CASE WHEN {two} THEN {llk} END),
                   SUM(CASE WHEN {two} THEN ({llm} - {llk}) * ({llm} - {llk}) END),
                   SUM(CASE WHEN {two} THEN ((yes_bid + yes_ask) / 200.0 - result)
                                            * ((yes_bid + yes_ask) / 200.0 - result) END),
                   SUM(CASE WHEN {two} THEN (p_model - result) * (p_model - result) END)
            FROM {TABLE} WHERE {w}"""
    bins_q = f"""SELECT MIN(CAST(p_model * 10 AS INTEGER), 9) AS b, COUNT(*), AVG(p_model), AVG(result)
                 FROM {TABLE} WHERE {w} GROUP BY b ORDER BY b LIMIT 10"""
    kbins_q = f"""SELECT MIN(CAST((yes_bid + yes_ask) / 20.0 AS INTEGER), 9) AS b, COUNT(*),
                         AVG((yes_bid + yes_ask) / 200.0), AVG(result)
                  FROM {TABLE} WHERE {w} AND {two} GROUP BY b ORDER BY b LIMIT 10"""
    # the proxy against the official average, at the last look of each market
    # (its level a minute or more before the close, so it carries a minute's
    # moves as well as the proxy error -- an upper bound on the proxy's own)
    prox_q = f"""SELECT COUNT(*), AVG((LN(level) - LN(settle_value)) * (LN(level) - LN(settle_value)))
                 FROM {TABLE} WHERE {w_all} AND settle_value > 0 AND level > 0
                   AND look_s = (CASE kind WHEN 'm15' THEN 60 ELSE 300 END)"""
    paper_q = f"""WITH d AS (
                    SELECT close_ts, 100.0 * p_model - yes_ask - COALESCE(fee_yes, 0) AS ey,
                           100.0 * (1 - p_model) - no_ask - COALESCE(fee_no, 0) AS en, yes_ask, no_ask, result,
                           fee_yes, fee_no
                    FROM {TABLE} WHERE {w}),
                  b AS (SELECT close_ts,
                      CASE WHEN ey IS NOT NULL AND ey >= :e AND (en IS NULL OR ey >= en)
                             THEN (CASE WHEN result = 1 THEN 100.0 ELSE 0 END) - yes_ask - COALESCE(fee_yes, 0)
                           WHEN en IS NOT NULL AND en >= :e
                             THEN (CASE WHEN result = 0 THEN 100.0 ELSE 0 END) - no_ask - COALESCE(fee_no, 0)
                      END AS pnl FROM d),
                  t AS (SELECT close_ts, pnl, SUM(pnl) OVER (ORDER BY close_ts ROWS UNBOUNDED PRECEDING) AS cum
                        FROM b WHERE pnl IS NOT NULL),
                  u AS (SELECT cum, MAX(cum) OVER (ORDER BY close_ts ROWS UNBOUNDED PRECEDING) AS peak FROM t)
                  SELECT (SELECT COUNT(*) FROM t), (SELECT SUM(pnl) FROM t), (SELECT SUM(pnl * pnl) FROM t),
                         (SELECT MAX(MAX(peak, 0) - cum) FROM u),
                         (SELECT SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) FROM t)"""
    try:
        with contextlib.closing(_conn()) as c:
            r = c.execute(q, args).fetchone()
            bins = [x for x in c.execute(bins_q, args)]
            kbins = [x for x in c.execute(kbins_q, args)]
            px = c.execute(prox_q, args).fetchone()
            pr = c.execute(paper_q, args).fetchone()
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return {"n": 0, "decided": None}
        raise
    n = r[0] or 0
    out = {"n": n, "look": int(look) if look else "decision", "yes_rate": round(r[3] / n, 4) if n else None,
           "first_close_ts": r[4], "last_close_ts": r[5], "days": r[6] or 0,
           "model_logloss": round(r[1] / n, 4) if n else None, "model_brier": round(r[2] / n, 4) if n else None,
           "priced": r[7] or 0, "decided": None}
    k = r[7] or 0
    if k:
        dm = (r[8] - r[9]) / k
        var = max(0.0, r[10] / k - dm * dm)
        se = math.sqrt(var / k) if k > 1 else None
        out.update({"same_rows_model_logloss": round(r[8] / k, 4), "same_rows_kalshi_logloss": round(r[9] / k, 4),
                    "same_rows_model_brier": round(r[12] / k, 4), "same_rows_kalshi_brier": round(r[11] / k, 4),
                    "diff_logloss": round(dm, 4), "diff_se": round(se, 4) if se else None})
        # decided only on a real sample: DECIDE_MIN markets over DECIDE_DAYS
        # days, the paired difference past 2 SE either way
        if se and k >= DECIDE_MIN and (r[6] or 0) >= DECIDE_DAYS and abs(dm) > 2 * se:
            out["decided"] = "kalshi" if dm > 0 else "model"
    out["bins_model"] = [{"bin": b, "n": cnt, "said": round(p, 3), "hit": round(h, 3)} for b, cnt, p, h in bins]
    out["bins_kalshi"] = [{"bin": b, "n": cnt, "said": round(p, 3), "hit": round(h, 3)} for b, cnt, p, h in kbins]
    out["proxy_rms_bps"] = round(1e4 * math.sqrt(px[1]), 1) if px and px[0] and px[1] is not None else None
    out["proxy_n"] = px[0] if px else 0
    pn = pr[0] or 0
    out["paper"] = {"rule": f"one contract on the side whose fee-in edge at the ask is {PAPER_EDGE_C:g}c or more, "
                            f"at the {DECISION_LOOK['m15']} s look (hourly {DECISION_LOOK['hourly']} s)",
                    "bets": pn, "pnl_c": round(pr[1], 1) if pn else 0.0,
                    "per_bet_c": round(pr[1] / pn, 2) if pn else None,
                    "se_per_bet_c": round(math.sqrt(max(0.0, pr[2] / pn - (pr[1] / pn) ** 2) / pn), 2) if pn > 1 else None,
                    "max_drawdown_c": round(pr[3], 1) if pr[3] is not None else 0.0,
                    "win_rate": round(pr[4] / pn, 3) if pn else None}
    return out


DECIDE_MIN = 500
DECIDE_DAYS = 10


def record_by():
    """The record split by coin, kind and look: one GROUP BY, at most
    5 x 2 x 4 rows."""
    pm = "MIN(MAX(p_model, 0.001), 0.999)"
    mm = "MIN(MAX((yes_bid + yes_ask) / 200.0, 0.001), 0.999)"
    two = "yes_bid IS NOT NULL AND yes_ask IS NOT NULL AND yes_ask > yes_bid"
    q = f"""SELECT coin, kind, look_s, COUNT(*),
                   AVG(CASE WHEN {two} THEN -(result * LN({pm}) + (1 - result) * LN(1 - {pm})) END),
                   AVG(CASE WHEN {two} THEN -(result * LN({mm}) + (1 - result) * LN(1 - {mm})) END),
                   SUM(CASE WHEN {two} THEN 1 ELSE 0 END)
            FROM {TABLE} WHERE result IN (0, 1) AND p_model IS NOT NULL
            GROUP BY coin, kind, look_s ORDER BY coin, kind, look_s DESC LIMIT 64"""
    try:
        with contextlib.closing(_conn()) as c:
            return [{"coin": a, "kind": b, "look_s": cp, "n": n,
                     "model_logloss": round(x, 4) if x is not None else None,
                     "kalshi_logloss": round(y, 4) if y is not None else None, "priced": k}
                    for a, b, cp, n, x, y, k in c.execute(q)]
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return []
        raise


def _fee_sql(x):
    """Kalshi's quadratic taker fee in cents a contract at price x cents, in SQL (every crypto series:
    multiplier 1, read 2026-11-27)."""
    return f"(7.0 * ({x}) * (100.0 - ({x})) / 10000.0)"


def record_extra():
    """The v2 record's other views, all SQL with bounded output:

    - intrawindow: the paper rule entered at the 600 s look (the side whose fee-in edge at the ask clears
      PAPER_EDGE_C) and SOLD at the 300 s look at that side's logged bid (NO bid = 100 - YES ask), fee on
      both legs -- trading inside the window, never held to settlement; mean, SE, drawdown, turnover;
    - by_regime: model and Kalshi log loss at the decision look by the logged volatility (annualized
      under 40%, 40-80%, over 80%);
    - signals: each coin's last 100 decision-look rows with the side the paper rule took, for the chart's
      markers (logged before the close, never moved)."""
    two = "yes_bid IS NOT NULL AND yes_ask IS NOT NULL AND yes_ask > yes_bid"
    pm = "MIN(MAX(p_model, 0.001), 0.999)"
    mm = "MIN(MAX((yes_bid + yes_ask) / 200.0, 0.001), 0.999)"
    ey = f"(100.0 * a.p_model - a.yes_ask - {_fee_sql('a.yes_ask')})"
    en = f"(100.0 * (1 - a.p_model) - (100.0 - a.yes_bid) - {_fee_sql('100.0 - a.yes_bid')})"
    intra = f"""WITH t AS (
          SELECT a.close_ts AS ts,
            CASE WHEN {ey} >= {PAPER_EDGE_C} AND {ey} >= {en}
                   THEN b.yes_bid - {_fee_sql('b.yes_bid')} - a.yes_ask - {_fee_sql('a.yes_ask')}
                 WHEN {en} >= {PAPER_EDGE_C}
                   THEN (100.0 - b.yes_ask) - {_fee_sql('100.0 - b.yes_ask')} - (100.0 - a.yes_bid)
                        - {_fee_sql('100.0 - a.yes_bid')} END AS pnl
          FROM {TABLE} a JOIN {TABLE} b ON b.ticker = a.ticker AND b.look_s = 300
          WHERE a.kind = 'm15' AND a.look_s = 600 AND a.p_model IS NOT NULL
            AND a.yes_bid > 0 AND a.yes_ask > a.yes_bid AND b.yes_bid > 0 AND b.yes_ask > b.yes_bid),
        u AS (SELECT ts, pnl, SUM(pnl) OVER (ORDER BY ts ROWS UNBOUNDED PRECEDING) AS cum FROM t WHERE pnl IS NOT NULL),
        v AS (SELECT cum, MAX(cum) OVER (ORDER BY ts ROWS UNBOUNDED PRECEDING) AS peak FROM u)
        SELECT (SELECT COUNT(*) FROM u), (SELECT SUM(pnl) FROM u), (SELECT SUM(pnl * pnl) FROM u),
               (SELECT MAX(MAX(peak, 0) - cum) FROM v), (SELECT SUM(ABS(pnl)) FROM u)"""
    ann = "sigma_s * 5615.69"           # sqrt(365 x 86400): per-second to annual
    regime = f"""SELECT CASE WHEN {ann} < 0.4 THEN 'under 40%' WHEN {ann} < 0.8 THEN '40-80%' ELSE 'over 80%' END AS g,
                        COUNT(*), AVG(CASE WHEN {two} THEN -(result * LN({pm}) + (1 - result) * LN(1 - {pm})) END),
                        AVG(CASE WHEN {two} THEN -(result * LN({mm}) + (1 - result) * LN(1 - {mm})) END)
                 FROM {TABLE} WHERE result IN (0, 1) AND p_model IS NOT NULL AND sigma_s IS NOT NULL
                   AND look_s = (CASE kind WHEN 'm15' THEN {DECISION_LOOK['m15']} ELSE {DECISION_LOOK['hourly']} END)
                 GROUP BY g LIMIT 3"""
    side = f"""CASE WHEN yes_ask IS NOT NULL AND 100.0 * p_model - yes_ask - COALESCE(fee_yes, 0) >= {PAPER_EDGE_C}
                      THEN 'yes'
                    WHEN no_ask IS NOT NULL AND 100.0 * (1 - p_model) - no_ask - COALESCE(fee_no, 0) >= {PAPER_EDGE_C}
                      THEN 'no' END"""
    sig = f"""SELECT logged_ts, close_ts, ticker, kind, p_model, yes_bid, yes_ask, {side}, result FROM {TABLE}
              WHERE coin = ? AND look_s = (CASE kind WHEN 'm15' THEN {DECISION_LOOK['m15']}
                                                     ELSE {DECISION_LOOK['hourly']} END)
              ORDER BY close_ts DESC LIMIT 100"""
    out = {"intrawindow": {"trades": 0}, "by_regime": [], "signals": {}}
    try:
        with contextlib.closing(_conn()) as c:
            n, s, s2, dd, turn = c.execute(intra).fetchone()
            if n:
                m = s / n
                out["intrawindow"] = {
                    "rule": f"enter the side with a {PAPER_EDGE_C:g}c fee-in edge at the ask 10 min before the "
                            "close, sell at that side's bid 5 min before, fee on both legs",
                    "trades": n, "per_trade_c": round(m, 2), "total_c": round(s, 1),
                    "se_c": round(math.sqrt(max(0.0, s2 / n - m * m) / n), 2) if n > 1 else None,
                    "max_drawdown_c": round(dd or 0.0, 1), "turnover_c": round(turn or 0.0, 1)}
            out["by_regime"] = [{"regime": g, "n": k, "model_logloss": round(x, 4) if x is not None else None,
                                 "kalshi_logloss": round(y, 4) if y is not None else None}
                                for g, k, x, y in c.execute(regime)]
            for coin in COINS:
                out["signals"][coin] = [
                    {"ts": a, "close_ts": b, "ticker": t, "kind": k, "p": p, "bid": yb, "ask": ya, "side": sd,
                     "result": rs} for a, b, t, k, p, yb, ya, sd, rs in c.execute(sig, (coin,))]
    except sqlite3.OperationalError as e:
        if "no such table" not in str(e):
            raise
    return out


# ---- paper positions (v2): the owner's own simulated trades, at executable prices only ----------------
# PAPER: a position is a row in this file. Its entry is the ask Kalshi shows when the server reads the
# market at that moment (never a price the page sends), its exit the bid at that moment, its fee Kalshi's
# per-order taker fee rounded up to the cent; a position left open settles at Kalshi's result (no fee).
PAPER_TABLE = "cx_paper"
MAX_OPEN = 10
MAX_PAPER_ROWS = 2000
_paper_ready = None          # the record file the paper table was made in (tests switch files)


def _ensure_paper():
    global _paper_ready
    if _paper_ready == _db_path():
        return
    init_db()
    with _db_lock, contextlib.closing(_conn()) as c, c:
        c.execute(f"""CREATE TABLE IF NOT EXISTS {PAPER_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT NOT NULL, coin TEXT NOT NULL, side TEXT NOT NULL,
            qty INTEGER NOT NULL, close_ts REAL NOT NULL, entry_ts REAL NOT NULL, entry_c REAL NOT NULL,
            entry_fee_c REAL NOT NULL, p_entry REAL, exit_ts REAL, exit_c REAL, exit_fee_c REAL,
            result INTEGER, status TEXT NOT NULL)""")
    _paper_ready = _db_path()


def kalshi_fee_c(c, mult=1.0):
    """Kalshi's quadratic taker fee in cents for ONE contract at c cents (the expected per-contract figure)."""
    return mult * 7.0 * c * (100.0 - c) / 10000.0 if 0 < c < 100 else 0.0


def order_fee_c(c, n, mult=1.0):
    """The fee on one ORDER of n contracts at c cents: 0.07 x n x P x (1 - P) dollars x the series' multiplier,
    rounded UP to the cent (Kalshi's fee schedule; every crypto series' multiplier was 1 on 2026-11-27)."""
    return float(math.ceil(n * kalshi_fee_c(c, mult) - 1e-9)) if n > 0 else 0.0


def contracts_for_dollars(dollars_c, ask_c, mult=1.0):
    """What Kalshi's dollar Quick Order buys: the most contracts whose cost at the ask plus the order's fee
    fits in dollars_c cents."""
    if not ask_c or ask_c <= 0 or ask_c >= 100:
        return 0
    n = int(dollars_c // ask_c)
    while n > 0 and n * ask_c + order_fee_c(ask_c, n, mult) > dollars_c:
        n -= 1
    return n


def order_fee_cents(ticker, price_c, qty):
    """Kalshi's taker fee for one ORDER: the quadratic curve x the series' multiplier x qty, rounded UP to
    the cent (a per-contract figure without the rounding under-states a one-lot by up to 0.99c)."""
    per = _fee(ticker, price_c)
    return float(math.ceil(per * qty - 1e-9)) if per else 0.0


def _series_ok(ticker, coin):
    c = COINS.get(coin) or {}
    return bool(ticker) and any(str(ticker).startswith(s + "-") for s in (c.get("m15"), c.get("hourly")) if s)


@_in_lane("act")
def _market_now(ticker, coin):
    """One market, read fresh, priced by the model at this moment."""
    m = (_kalshi(f"/markets/{ticker}") or {}).get("market") or {}
    if not m or str(m.get("status") or "") not in ("active", "open"):
        return None, m
    q = _quote(m, coin)
    px = proxy(coin)
    return price_row(q, px.get("price"), realised_vol(coin), time.time()), m


def paper_open(ticker, coin, side, qty=None, dollars=None):
    """A paper buy at the ask the server reads now: `dollars` sizes it the way Kalshi's dollar Quick Order
    does (the most contracts the amount buys after the order's fee), else `qty` contracts."""
    coin = str(coin or "").upper()
    if side not in ("yes", "no") or not _series_ok(ticker, coin):
        raise ValueError("bad ticker or side")
    if dollars is not None:
        dollars = float(dollars)
        if not 1 <= dollars <= 100:
            raise ValueError("$1 to $100")
    else:
        qty = int(qty) if qty is not None else 1
        if not 1 <= qty <= 100:
            raise ValueError("quantity 1 to 100")
    _ensure_paper()
    with contextlib.closing(_conn()) as c:
        if c.execute(f"SELECT COUNT(*) FROM {PAPER_TABLE} WHERE status = 'open'").fetchone()[0] >= MAX_OPEN:
            raise ValueError(f"at most {MAX_OPEN} open paper positions")
    row, _m = _market_now(ticker, coin)
    if not row:
        raise ValueError("the market is not open")
    ask = row.get(f"{side}_ask")
    if ask is None:
        raise ValueError(f"no {side.upper()} ask: nothing to buy at")
    if dollars is not None:
        per = _fee(ticker, ask)
        qty = contracts_for_dollars(dollars * 100.0, ask, per / kalshi_fee_c(ask) if kalshi_fee_c(ask) else 1.0)
        if qty < 1:
            raise ValueError(f"${dollars:g} does not buy one contract at {ask:g}c after the fee")
    p = row.get("p_model")
    now = time.time()
    with _db_lock, contextlib.closing(_conn()) as c, c:
        cur = c.execute(f"""INSERT INTO {PAPER_TABLE} (ticker, coin, side, qty, close_ts, entry_ts, entry_c, entry_fee_c,
                            p_entry, status) VALUES (?,?,?,?,?,?,?,?,?, 'open')""",
                        (ticker, coin, side, qty, row["close_ts"], now, ask, order_fee_cents(ticker, ask, qty),
                         (p if side == "yes" else 1 - p) if p is not None else None))
        pid = cur.lastrowid
    return {"id": pid, "ticker": ticker, "side": side, "qty": qty, "entry_c": ask,
            "cost_c": ask * qty + order_fee_cents(ticker, ask, qty)}


def paper_close(pid):
    _ensure_paper()
    with contextlib.closing(_conn()) as c:
        r = c.execute(f"SELECT ticker, coin, side, qty FROM {PAPER_TABLE} WHERE id = ? AND status = 'open'",
                      (int(pid),)).fetchone()
    if not r:
        raise ValueError("no such open position")
    ticker, coin, side, qty = r
    row, _m = _market_now(ticker, coin)
    bid = (row or {}).get(f"{side}_bid")
    if bid is None:
        raise ValueError(f"no {side.upper()} bid: nothing to sell into (hold to settlement, or wait)")
    with _db_lock, contextlib.closing(_conn()) as c, c:
        c.execute(f"""UPDATE {PAPER_TABLE} SET exit_ts = ?, exit_c = ?, exit_fee_c = ?, status = 'closed'
                      WHERE id = ? AND status = 'open'""", (time.time(), bid, order_fee_cents(ticker, bid, qty), int(pid)))
    return {"id": int(pid), "exit_c": bid}


def evaluate(row, side, qty, entry_c, entry_fee_c):
    """Hold, close and the other side, each judged on its own (the owner's spec: never assume closing YES
    makes buying NO worthwhile). Values in cents for the whole position:
      close  = the side's BID now, less the exit fee (what selling actually returns);
      hold   = 100 x the model's chance of the side (settlement pays no fee) -- and, beside it, Kalshi's own
               mid for the side, since the record has the model LOSING to that price;
      other  = buying the other side now, its own fee-in edge at ITS ask, a separate decision."""
    other = "no" if side == "yes" else "yes"
    bid = row.get(f"{side}_bid")
    p = row.get("p_model")
    ps = (p if side == "yes" else 1 - p) if p is not None else None
    mid = row.get("kalshi_mid")
    mid_side = (mid if side == "yes" else 100.0 - mid) if mid is not None else None
    tk = row.get("ticker")
    close_v = (bid * qty - order_fee_cents(tk, bid, qty)) if bid is not None else None
    hold_v = 100.0 * ps * qty if ps is not None else None
    hold_mkt = mid_side * qty if mid_side is not None else None
    cost = entry_c * qty + entry_fee_c
    e_other = (row.get("edge") or {}).get(other)
    if close_v is None:
        verdict = "hold: no bid to sell into"
    elif hold_v is None:
        verdict = "no model figure: compare the bid with Kalshi's mid"
    else:
        verdict = "close" if close_v > hold_v else "hold"
    return {"bid_c": bid, "close_value_c": round(close_v, 1) if close_v is not None else None,
            "hold_value_model_c": round(hold_v, 1) if hold_v is not None else None,
            "hold_value_kalshi_mid_c": round(hold_mkt, 1) if hold_mkt is not None else None,
            "unrealized_c": round(close_v - cost, 1) if close_v is not None else None,
            "p_side": round(ps, 4) if ps is not None else None, "verdict_by_model": verdict,
            "other_side": {"side": other, "ask_c": row.get(f"{other}_ask"), "edge_c": e_other,
                           "worth_it_by_model": bool(e_other is not None and e_other >= PAPER_EDGE_C)},
            "note": "the model loses to Kalshi's price on the record: by Kalshi's own price holding is worth the "
                    "mid, and closing gives up half the spread plus the fee"}


def paper_positions():
    """Open positions valued at this moment (one batched market read for at most MAX_OPEN), and the
    closed and settled record as SQL sums."""
    _ensure_paper()
    with contextlib.closing(_conn()) as c:
        opens = [x for x in c.execute(
            f"""SELECT id, ticker, coin, side, qty, close_ts, entry_ts, entry_c, entry_fee_c, p_entry FROM {PAPER_TABLE}
                WHERE status = 'open' ORDER BY entry_ts LIMIT {MAX_OPEN}""")]
        pnl = """(CASE WHEN status = 'closed' THEN exit_c * qty - exit_fee_c
                        WHEN status = 'settled' THEN 100.0 * result * qty ELSE 0 END) - entry_c * qty - entry_fee_c"""
        n, tot, wins, s2, fees = c.execute(
            f"""SELECT COUNT(*), SUM({pnl}), SUM(CASE WHEN {pnl} > 0 THEN 1 ELSE 0 END), SUM(({pnl}) * ({pnl})),
                       SUM(entry_fee_c + COALESCE(exit_fee_c, 0)) FROM {PAPER_TABLE} WHERE status IN ('closed', 'settled')""").fetchone()
        recent = [{"id": a, "ticker": b, "side": s, "qty": q, "entry_ts": et, "entry_c": ec, "exit_ts": xt, "exit_c": xc,
                   "status": st, "result": rs, "pnl_c": round(pl, 1)}
                  for a, b, s, q, et, ec, xt, xc, st, rs, pl in c.execute(
                      f"""SELECT id, ticker, side, qty, entry_ts, entry_c, exit_ts, exit_c, status, result, {pnl}
                          FROM {PAPER_TABLE} WHERE status IN ('closed', 'settled') ORDER BY id DESC LIMIT 20""")]
    now = time.time()
    rows = {}
    if opens:
        try:
            ms = (_kalshi("/markets?tickers=" + ",".join(sorted({o[1] for o in opens}))) or {}).get("markets") or []
            for m in ms:
                coin = next((o[2] for o in opens if o[1] == m.get("ticker")), None)
                px = proxy(coin)
                rows[m.get("ticker")] = price_row(_quote(m, coin), px.get("price"), realised_vol(coin), now)
        except Exception as e:
            _note("CRYPTO-paper-quote", e)
    out = []
    live = {o[1] for o in opens}
    for k in [k for k in _POSHIST if k not in live]:
        _POSHIST.pop(k, None)                    # bounded: only open positions' tickers are kept
    for pid, tk, coin, side, qty, close_ts, ets, ec, ef, pe in opens:
        r = rows.get(tk)
        ev = evaluate(r, side, qty, ec, ef) if r else None
        try:
            vh = position_value(tk, side, qty, ets, ec, ef, ev)
        except Exception as e:
            _note("CRYPTO-posvalue", e, path=tk)
            vh = None
        out.append({"id": pid, "ticker": tk, "coin": coin, "side": side, "qty": qty, "close_ts": close_ts,
                    "entry_ts": ets, "entry_c": ec, "entry_fee_c": ef, "p_entry": pe, "held_s": round(now - ets),
                    "tau_s": round(close_ts - now, 1), "eval": ev, "value": vh})
    m = (tot or 0.0) / n if n else None
    return {"open": out, "recent": recent, "paper_only": True,
            "record": {"positions": n or 0, "pnl_c": round(tot or 0.0, 1), "per_position_c": round(m, 2) if n else None,
                       "se_c": round(math.sqrt(max(0.0, s2 / n - m * m) / n), 2) if n and n > 1 else None,
                       "win_rate": round(wins / n, 3) if n else None, "fees_c": round(fees or 0.0, 1)}}


_POSHIST = {}


def position_value(ticker, side, qty, entry_ts, entry_c, entry_fee_c, ev=None):
    """The paper position's estimated CASH-OUT value over time, in cents for the whole position: at each minute
    since entry, what selling at that minute's BID would have returned after Kalshi's per-order fee (NO bid =
    100 - YES ask), from Kalshi's own one-minute candlesticks; the live point from the current bid. Beside it:
    the cost (spent, fee in), the break-even, the high and low since entry, the payout if right, and the
    remaining upside and downside of selling now. Cached a minute per open ticker (bounded by MAX_OPEN)."""
    series = ticker.split("-")[0]
    now = int(time.time())

    def fetch():
        d = _kalshi(f"/series/{series}/markets/{ticker}/candlesticks?start_ts={int(entry_ts) - 60}"
                    f"&end_ts={now // 60 * 60 + 60}&period_interval=1") or {}
        return [(k.get("end_period_ts"), _cents((k.get("yes_bid") or {}).get("close_dollars")),
                 _cents((k.get("yes_ask") or {}).get("close_dollars"))) for k in (d.get("candlesticks") or [])[-1440:]]
    hit = _POSHIST.get(ticker)
    if not hit or now - hit[0] > 60:
        hit = (now, fetch())
        _POSHIST[ticker] = hit
    pts = []
    for t, yb, ya in hit[1]:
        if not t or t < entry_ts:
            continue
        bid = yb if side == "yes" else (100.0 - ya if ya is not None else None)
        if bid is None or bid <= 0:
            continue
        pts.append([int(t), round(bid * qty - order_fee_c(bid, qty), 1)])
    cur = (ev or {}).get("close_value_c")
    if cur is not None:
        pts.append([now, cur])
    cost = entry_c * qty + entry_fee_c
    vals = [v for _t, v in pts]
    return {"points": pts[-240:], "cost_c": cost, "payout_c": 100.0 * qty,
            "high_c": max(vals) if vals else None, "low_c": min(vals) if vals else None,
            "now_c": cur, "upside_c": round(100.0 * qty - cur, 1) if cur is not None else None,
            "downside_c": cur, "entry_ts": entry_ts,
            "basis": "Kalshi's one-minute bids since entry, sold at the bid after the per-order fee; a real cash-out "
                     "fills seconds later at whatever the book then shows"}


@_recorder
def settle_paper(now=None):
    """Open positions past their close settle at Kalshi's result (no fee); the table is held to
    MAX_PAPER_ROWS by dropping the oldest closed or settled rows."""
    if _paper_ready != _db_path():
        _ensure_paper()
    now = now or time.time()
    with contextlib.closing(_conn()) as c:
        due = [x for x in c.execute(f"""SELECT DISTINCT ticker FROM {PAPER_TABLE} WHERE status = 'open' AND close_ts < ?
                                        LIMIT 20""", (now - 90,))]
    if due:
        ms = (_kalshi("/markets?tickers=" + ",".join(t for (t,) in due)) or {}).get("markets") or []
        with _db_lock, contextlib.closing(_conn()) as c, c:
            for m in ms:
                res = str(m.get("result") or "").lower()
                if res in ("yes", "no"):
                    c.execute(f"""UPDATE {PAPER_TABLE} SET status = 'settled', exit_ts = ?,
                                  result = CASE side WHEN ? THEN 1 ELSE 0 END WHERE ticker = ? AND status = 'open'""",
                              (now, res, m.get("ticker")))
    with _db_lock, contextlib.closing(_conn()) as c, c:
        c.execute(f"""DELETE FROM {PAPER_TABLE} WHERE status != 'open' AND id NOT IN
                      (SELECT id FROM {PAPER_TABLE} WHERE status != 'open' ORDER BY id DESC LIMIT {MAX_PAPER_ROWS})""")


def contract_history(coin, ticker):
    """Kalshi's own one-minute candlesticks for one open crypto market: [[t, yes_bid, yes_ask, volume]],
    at most 60 (an hourly market's hour). NO's book is the mirror: NO bid = 100 - YES ask. Cached 20 s on
    the coin alone (a ticker-keyed cache would gain a key every fifteen minutes, forever)."""
    if not _series_ok(ticker, coin):
        raise ValueError("ticker is not this coin's 15-minute or hourly series")
    series = ticker.split("-")[0]

    def fetch():
        # the minute, not the second: one-minute candles, and a URL with the second in it is a new URL every
        # call -- Kalshi's edge never served it, so each cost its 50 tokens
        now = int(time.time()) // 60 * 60
        d = _kalshi(f"/series/{series}/markets/{ticker}/candlesticks?start_ts={now - 3600}&end_ts={now + 60}"
                    "&period_interval=1") or {}
        out = []
        for k in (d.get("candlesticks") or [])[-60:]:
            out.append([k.get("end_period_ts"), _cents((k.get("yes_bid") or {}).get("close_dollars")),
                        _cents((k.get("yes_ask") or {}).get("close_dollars")), _f(k.get("volume_fp"))])
        return {"ticker": ticker, "candles": out}
    return _kcached(("contract", coin), 30, fetch, ok=lambda v: v.get("ticker") == ticker, shared=True)


# The record a page reads is computed by the BACKGROUND OWNER after each
# grading pass and kept as a small JSON file beside the record; a web worker
# only reads that file. Measured: record() + record_by() over 200,000 rows take
# ~2 s of SQLite time, and the tab refreshes every 15 s -- on a one-core quota
# that scan belongs nowhere near a request.
SUMMARY_TTL = 240


def _summary_path():
    return _db_path() + ".summary.json"


def write_summary():
    data = {"ts": time.time(), "record": record(), "by": record_by(), "extra": record_extra(),
            "preds": record_preds(), "scen": record_scen(), "book": book_status(), "lean": lean_test()}
    path = _summary_path()
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)
    return data


def summary():
    """The latest record summary: the background owner's file when it is under
    two hours old, else one computation cached SUMMARY_TTL in this process
    (one key, so it cannot grow)."""
    try:
        path = _summary_path()
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < 7200:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError) as e:
        errlog.note("CRYPTO-summary-read", e)
    return _cached(("summary",), SUMMARY_TTL, lambda: {"ts": time.time(), "record": record(), "by": record_by(),
                                                        "preds": record_preds(), "scen": record_scen(),
                                                        "book": book_status(),
                                                        "extra": record_extra()})


def record_cached(coin=None, kind=None, look=None):
    """A filtered record (the route's coin / kind / look), cached SUMMARY_TTL
    on its bounded key (6 coins-or-none x 3 kinds-or-none x 5 looks-or-none)."""
    return _cached(("record", coin, kind, look), SUMMARY_TTL, lambda: record(coin=coin, kind=kind, look=look))


def record_summary():
    try:
        return summary().get("record")
    except Exception as e:
        errlog.note("CRYPTO-record", e)
        return None


# ---- v2 stage 3: the LIVE record of the direction and final-reversal predictions, and the book recorder ----
# Predicting another dip and trading on it are separate achievements (the owner): cx_preds holds the forecasts
# alone, logged at the 15-minute looks before the outcome from the last COMPLETE minute, graded off Coinbase's
# candles after the close (the same source the forecasts read); cx_book holds Kalshi's best bid / ask for the
# open 15-minute markets every ~5 s so the strategies can be re-scored at 5 / 15 / 30 / 60 s delays
# (research/crypto_regimes.py R4b, read once after 14 days).
PRED_TABLE = "cx_preds"
PRED_KEEP_DAYS = 180
PRED_MAX_ROWS = 300_000          # 1,920 rows a day (5 coins x 96 windows x 4 looks): 156 days, under the keep
BOOK_TABLE = "cx_book"
# OFF on the server unless VIGIL_CRYPTO_BOOK=on (2026-11-28): ~720 Kalshi reads an hour shares the app's Kalshi
# budget with every board -- the NFL / college indexes keep their last good copy on a refused page, the
# Matchups grader stops at its first refusal, predlog grades off Kalshi -- so a climbing 429 rate here costs
# real features, and the owner is away and cannot flip a variable. The PC records instead, on its own IP
# (pc_worker.py --book, pc_loop's book lane), and uploads through its token door into this table
# (book_ingest); with the PC off nothing is recorded, and the tab says so.
def _book_on(env):
    return str(env.get("VIGIL_CRYPTO_BOOK", "off")).strip().lower() in ("on", "1", "true", "yes")


BOOK_ON = _book_on(os.environ)
# Pacing, measured 2026-11-27 from this sandbox's egress: one batched read of the five open markets came back
# 429 on about one call in ten at every spacing tried (5 s, 1 s, 0.2 s) -- the shared IP's budget, not the
# rate -- and the best bid / ask moved every 5-15 s. So: one call per pass, every 5 s, doubled on each 429 up
# to 60 s and eased back by a fifth per success; a row only when the book moved, or a minute's heartbeat.
BOOK_EVERY_S = 5.0
BOOK_MAX_EVERY_S = 60.0
BOOK_HEARTBEAT_S = 60
BOOK_KEEP_DAYS = 10
BOOK_MAX_ROWS = 500_000
_book = {"every": BOOK_EVERY_S, "last": {}, "calls": 0, "r429": 0, "rows": 0}


def _create_v3(c):
    c.execute(f"""CREATE TABLE IF NOT EXISTS {PRED_TABLE} (
        coin TEXT NOT NULL, close_ts REAL NOT NULL, look_s INTEGER NOT NULL, as_of REAL NOT NULL,
        logged_ts REAL NOT NULL, level REAL, low REAL, high REAL, strike REAL, trail INTEGER,
        p1 REAL, p3 REAL, p5 REAL, fl_null REAL, fl_model REAL, fh_null REAL, fh_model REAL, tc_null REAL,
        tc_model REAL, y1 INTEGER, y3 INTEGER, y5 INTEGER, y_fl INTEGER, y_fh INTEGER, y_tc INTEGER, graded INTEGER,
        PRIMARY KEY (coin, close_ts, look_s)) WITHOUT ROWID""")
    c.execute(f"CREATE INDEX IF NOT EXISTS cx_preds_open ON {PRED_TABLE} (close_ts) WHERE graded IS NULL")
    # the scenario columns (2026-12-02): added to the forecast's OWN row, so the table gains no row and the cap
    # (PRED_MAX_ROWS) bounds them too. PRAGMA table_info is one row a column (a few dozen, fixed).
    have = {r[1] for r in c.execute(f"PRAGMA table_info({PRED_TABLE})")}
    for col, typ in SCEN_COLS:
        if col not in have:
            c.execute(f"ALTER TABLE {PRED_TABLE} ADD COLUMN {col} {typ}")
    c.execute(f"""CREATE TABLE IF NOT EXISTS {BOOK_TABLE} (
        coin INTEGER NOT NULL, ts INTEGER NOT NULL, close_ts INTEGER NOT NULL, yb INTEGER, ya INTEGER,
        ybs INTEGER, yas INTEGER, PRIMARY KEY (coin, ts)) WITHOUT ROWID""")


def _prune_v3(c, now):
    c.execute(f"DELETE FROM {PRED_TABLE} WHERE close_ts < ?", (now - PRED_KEEP_DAYS * 86400,))
    over = c.execute(f"SELECT COUNT(*) FROM {PRED_TABLE}").fetchone()[0] - PRED_MAX_ROWS
    if over > 0:
        c.execute(f"""DELETE FROM {PRED_TABLE} WHERE (coin, close_ts, look_s) IN
                      (SELECT coin, close_ts, look_s FROM {PRED_TABLE} ORDER BY close_ts LIMIT ?)""", (over,))
    c.execute(f"DELETE FROM {BOOK_TABLE} WHERE ts < ?", (now - BOOK_KEEP_DAYS * 86400,))
    over = c.execute(f"SELECT COUNT(*) FROM {BOOK_TABLE}").fetchone()[0] - BOOK_MAX_ROWS
    if over > 0:
        c.execute(f"""DELETE FROM {BOOK_TABLE} WHERE (coin, ts) IN
                      (SELECT coin, ts FROM {BOOK_TABLE} ORDER BY ts LIMIT ?)""", (over,))


def log_pred(c, coin, look, row, direction, final, now):
    """One forecast row: refused unless its minute is complete before `now` and the market is at least a
    settlement window from its close."""
    if not direction or not final or row is None or direction.get("as_of") is None:
        return False
    if direction["as_of"] > now or row["close_ts"] - now < WINDOW_S:
        return False
    H = direction.get("horizons") or {}
    pu = lambda h: (H.get(h) or {}).get("p_up")                                  # noqa: E731
    nl, md = final.get("null") or {}, final.get("model") or {}
    c.execute(f"""INSERT OR IGNORE INTO {PRED_TABLE} (coin, close_ts, look_s, as_of, logged_ts, level, low, high,
                  strike, trail, p1, p3, p5, fl_null, fl_model, fh_null, fh_model, tc_null, tc_model)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (coin, row["close_ts"], look, direction["as_of"], now, final["level"], final["window_low"],
               final["window_high"], row["rule"]["strike"], direction.get("trailing_5m"), pu("1"), pu("3"), pu("5"),
               nl.get("final_low"), md.get("final_low"), nl.get("final_high"), md.get("final_high"),
               nl.get("touch"), md.get("touch")))
    return True


# ---- the scenarios' live record (2026-12-02): up / sideways / down, logged beside the direction forecasts -------
# The Up / sideways / down card passed its held-out test (crypto_scenarios.md A), on the same fortnight the
# direction test read: not independent evidence. So the card's own figures are logged at the same looks, on the
# forecast's own row, under the same refusals (a complete minute, a settlement window or more before the close),
# and graded off the same Coinbase candles by the research's definition: with d = 2 x the EWMA one-minute SD at the
# forecast's minute and r = ln(close h minutes on / level), UP if r >= d, DOWN if r <= -d, else SIDEWAYS. What is
# logged is what the page SHOWS (at 3 and 5 minutes the moved mass split evenly: only how far was validated), the
# close horizon counted from the forecast's minute as the research counted it. Scored against the walk's null on
# the same row, as SQL sums clustered by 15-minute window across coins. A record of forecasts, never of money.
SCEN_COLS = (("band", "REAL"), ("s3u", "REAL"), ("s3d", "REAL"), ("s5u", "REAL"), ("s5d", "REAL"), ("scu", "REAL"),
             ("scd", "REAL"), ("sc_h", "INTEGER"), ("ys3", "INTEGER"), ("ys5", "INTEGER"), ("ysc", "INTEGER"))
SCEN_KEYS = (("3", "s3u", "s3d", "ys3"), ("5", "s5u", "s5d", "ys5"), ("close", "scu", "scd", "ysc"))
# Every bar a label reads must have ENDED before it is read: the latest is the 5-minute bar of the 60-second look,
# which starts 180 s after the close and ends at 240 s (Coinbase answers the minute in progress with its price so
# far). 45 s on top for the candle to be final. The loop's first wake after a close is its +300 s look.
PRED_GRADE_AFTER_S = 285


def scen_null_up(h):
    """The walk's P(up) = P(down) for a horizon of h minutes (the band is 2 SDs, so h alone sets it)."""
    return 1 - _phi(2.0 / (VOL_MULT * math.sqrt(h)))


def scen_row(direction, close_ts):
    """The scenario figures the page would show for this forecast, with the close horizon counted from the
    forecast's own minute: {band, s3u, s3d, s5u, s5d, scu, scd, sc_h}, or None without features."""
    f = (direction or {}).get("feat") or {}
    as_of = (direction or {}).get("as_of")
    if as_of is None or not f.get("sig"):
        return None
    by = {x["key"]: x for x in outlook(direction, {"tau_s": close_ts - as_of})["scenarios"]}
    out = {"band": 2 * f["sig"], "sc_h": None}
    for key, u, d, _y in SCEN_KEYS:
        x = by.get(key)
        out[u], out[d] = (x["up"], x["down"]) if x else (None, None)
        if x and key == "close":
            out["sc_h"] = x["h_s"] // 60
    return out


def log_scen(c, coin, look, row, direction, scen, now):
    """The scenario figures onto the forecast's own row (log_pred wrote it this pass): refused, like the forecast,
    unless its minute is complete before `now` and the close is a settlement window or more away; written once."""
    if not scen or not direction or direction.get("as_of") is None:
        return False
    if direction["as_of"] > now or row["close_ts"] - now < WINDOW_S:
        return False
    cur = c.execute(f"""UPDATE {PRED_TABLE} SET band = ?, s3u = ?, s3d = ?, s5u = ?, s5d = ?, scu = ?, scd = ?, sc_h = ?
                        WHERE coin = ? AND close_ts = ? AND look_s = ? AND band IS NULL AND graded IS NULL""",
                    (scen["band"], scen["s3u"], scen["s3d"], scen["s5u"], scen["s5d"], scen["scu"], scen["scd"],
                     scen["sc_h"], coin, row["close_ts"], look))
    return cur.rowcount == 1


def label_scen(bars, as_of, level, band, sc_h):
    """The scenario outcomes from the bars after the forecast: 2 up, 1 sideways, 0 down at 3 and 5 minutes and at
    the window's close (sc_h minutes on); None where the bar is missing or the row carries no band."""
    out = {}
    for key, h in (("ys3", 3), ("ys5", 5), ("ysc", sc_h)):
        b = bars.get(int(as_of + 60 * (h - 1))) if h and band and level else None
        if not b:
            out[key] = None
            continue
        r = math.log(b[2] / level)
        out[key] = 2 if r >= band else (0 if r <= -band else 1)
    return out


def _candles_between(coin, t0, t1):
    """Coinbase one-minute candles with start in [t0, t1] (at most 300): {start: (high, low, close)}."""
    sym = COINS[coin]["coinbase"]
    rows = _get(f"https://api.exchange.coinbase.com/products/{sym}/candles?granularity=60"
                f"&start={datetime.fromtimestamp(t0, timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
                f"&end={datetime.fromtimestamp(t1, timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
    return {int(r[0]): (float(r[2]), float(r[1]), float(r[4])) for r in rows}


def label_pred(bars, as_of, level, low, high, strike, close_ts):
    """The outcomes of one forecast from the bars AFTER it (start >= as_of): direction at 1/3/5 minutes from
    the close of the bar ending at as_of + 60h against the level; final low / high / touch over the rest of
    the window. None where a needed bar is missing."""
    out = {}
    for h in (1, 3, 5):
        b = bars.get(int(as_of + 60 * (h - 1)))
        out[f"y{h}"] = None if not b or b[2] == level else int(b[2] > level)
    rest = [bars.get(int(t)) for t in range(int(as_of), int(close_ts), 60)]
    if not rest or any(b is None for b in rest):
        out.update(y_fl=None, y_fh=None, y_tc=None)
    else:
        out.update(y_fl=int(min(b[1] for b in rest) >= low), y_fh=int(max(b[0] for b in rest) <= high),
                   y_tc=int(any(b[1] <= strike <= b[0] for b in rest)))
    return out


def grade_preds(now=None, limit=200):
    """Grade forecasts whose window has closed AND whose last bar has ended (PRED_GRADE_AFTER_S): one candle
    read per coin per pass covering the oldest due rows; a row whose bars never arrive is void after DEAD_S
    (graded -1, never scored)."""
    now = now or time.time()
    with _db_lock, contextlib.closing(_conn()) as c:
        due = [r for r in c.execute(
            f"""SELECT coin, close_ts, look_s, as_of, level, low, high, strike, band, sc_h FROM {PRED_TABLE}
                WHERE graded IS NULL AND close_ts < ? ORDER BY close_ts LIMIT ?""", (now - PRED_GRADE_AFTER_S, limit))]
    graded = 0
    for coin in sorted({r[0] for r in due}):
        rs = [r for r in due if r[0] == coin]
        t0 = int(min(r[3] for r in rs))
        try:
            bars = _candles_between(coin, t0, t0 + 299 * 60)
        except Exception as e:
            errlog.note("CRYPTO-pred-grade", e, path=coin)
            continue
        with _db_lock, contextlib.closing(_conn()) as c, c:
            for _c, close_ts, look, as_of, level, low, high, strike, band, sc_h in rs:
                lab = label_pred(bars, as_of, level, low, high, strike, close_ts)
                if lab["y_fl"] is None and close_ts > now - DEAD_S:
                    continue
                sl = label_scen(bars, as_of, level, band, sc_h)
                c.execute(f"""UPDATE {PRED_TABLE} SET y1 = ?, y3 = ?, y5 = ?, y_fl = ?, y_fh = ?, y_tc = ?, graded = ?,
                              ys3 = ?, ys5 = ?, ysc = ? WHERE coin = ? AND close_ts = ? AND look_s = ?""",
                          (lab["y1"], lab["y3"], lab["y5"], lab["y_fl"], lab["y_fh"], lab["y_tc"],
                           1 if lab["y_fl"] is not None else -1, sl["ys3"], sl["ys5"], sl["ysc"], coin, close_ts, look))
                graded += 1
    return graded


def _ll_sql(p, y):
    q = f"MIN(MAX({p}, 0.0001), 0.9999)"
    return f"(-({y} * LN({q}) + (1 - {y}) * LN(1 - {q})))"


def record_preds():
    """The live record of the forecasts, as SQL sums: each direction horizon against the coin flip, each
    final-reversal question model against the walk's null, on the same rows; SE of the paired mean (rows of
    one window share a path, so it is optimistic -- the panel flags small samples)."""
    parts, keys = [], []
    for h in ("1", "3", "5"):
        p, y = f"p{h}", f"y{h}"
        d = f"({_ll_sql(p, y)} - LN(2.0))"
        w = f"{p} IS NOT NULL AND {y} IS NOT NULL"
        parts += [f"SUM(CASE WHEN {w} THEN 1 ELSE 0 END)", f"SUM(CASE WHEN {w} THEN {d} END)",
                  f"SUM(CASE WHEN {w} THEN {d} * {d} END)"]
        keys.append(("direction_" + h, "vs a coin flip"))
    for lab, a, b, y in (("final_low", "fl_model", "fl_null", "y_fl"), ("final_high", "fh_model", "fh_null", "y_fh"),
                         ("touch", "tc_model", "tc_null", "y_tc")):
        d = f"({_ll_sql(a, y)} - {_ll_sql(b, y)})"
        w = f"{a} IS NOT NULL AND {b} IS NOT NULL AND {y} IS NOT NULL"
        parts += [f"SUM(CASE WHEN {w} THEN 1 ELSE 0 END)", f"SUM(CASE WHEN {w} THEN {d} END)",
                  f"SUM(CASE WHEN {w} THEN {d} * {d} END)"]
        keys.append((lab, "model vs the walk's null"))
    q = f"SELECT COUNT(*), {', '.join(parts)} FROM {PRED_TABLE} WHERE graded = 1"
    try:
        with contextlib.closing(_conn()) as c:
            r = c.execute(q).fetchone()
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return {"graded": 0}
        raise
    out = {"graded": r[0] or 0}
    for i, (k, vs) in enumerate(keys):
        n, s1, s2 = r[1 + 3 * i], r[2 + 3 * i], r[3 + 3 * i]
        if not n:
            out[k] = {"n": 0, "vs": vs}
            continue
        m = s1 / n
        se = math.sqrt(max(0.0, s2 / n - m * m) / n) if n > 1 else None
        out[k] = {"n": n, "vs": vs, "diff_nats": round(m, 5), "se": round(se, 5) if se else None,
                  "better": bool(se and m < -2 * se), "worse": bool(se and m > 2 * se)}
    return out


# ---- the registered direction-lean test (2026-12-02, research/data/crypto_lean/prereg.json) -----------------
# The direction bars read "Direction uncertain" because the first rule asked every lean size above a threshold to
# beat a coin flip and the rare largest leans failed (crypto_scenarios.md B). The registered question: does a lean
# inside a CAPPED band pick the side more often than a coin, on forecasts logged after the registration? The
# rule is the file's (band, horizons, window, minimum counts, 2 SE clustered by 15-minute window ACROSS coins --
# five coins' rows of one window are one draw of the market); this module holds only the sums it is read from,
# as SQL over cx_preds: one row a horizon, never a row of the table in Python. Before the read date the outcome
# sums are not computed at all -- counts only -- so nothing the tab or a pulled record shows can be peeked at.
_LEAN_REG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research", "data", "crypto_lean", "prereg.json")
_LEAN_FNS = ("move_grid", "move_features", "direction_now", "log_pred", "label_pred", "lean_sql", "lean_sums",
             "lean_window")


def lean_reg():
    """The registration as committed, or None (cached per process: it changes only with a deploy)."""
    def load():
        try:
            with open(_LEAN_REG, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError) as e:
            errlog.note("CRYPTO-lean-reg", e)
            return None
    return _cached(("leanreg",), 3600, load)


def lean_path_sig():
    """sha256 over the source of every function a logged direction forecast, its label and this read pass through
    (the registration pins it: a change to any of them inside the window is a different test)."""
    import hashlib
    import inspect
    g = globals()
    return hashlib.sha256("\n".join(inspect.getsource(g[n]) for n in _LEAN_FNS).encode("utf-8")).hexdigest()


def lean_sql(h, lo, hi, outcomes, coin=None):
    """The one statement a horizon is read by. A forecast counts when its window OPENED at or after :start and it
    was logged after :start, its window closed by :end, and |p - 0.5| in 1/10,000ths is in [lo, hi) -- whole
    numbers, because 0.6 - 0.5 is 0.09999999999999998 in floating point and the cap must exclude it. Per
    15-minute window (close_ts, every coin together): n forecasts with an outcome and k that picked the side;
    out: windows, sum n, sum k, sum n^2, sum nk, sum k^2 -- all a clustered ratio needs. With outcomes off the
    statement names no outcome column: forecasts and windows only."""
    p, y = f"p{int(h)}", f"y{int(h)}"
    gap = f"CAST(ROUND(ABS({p} - 0.5) * 10000) AS INTEGER)"
    where = (f"{p} IS NOT NULL AND logged_ts > :start AND close_ts - 900 >= :start AND close_ts <= :end "
             f"AND {gap} >= {int(lo)} AND {gap} < {int(hi)}" + (" AND coin = :coin" if coin else ""))
    if not outcomes:
        return f"SELECT COUNT(DISTINCT close_ts), COUNT(*) FROM {PRED_TABLE} WHERE {where}"
    return f"""SELECT COUNT(*), SUM(n), SUM(k), SUM(n * n), SUM(n * k), SUM(k * k) FROM (
               SELECT COUNT(*) AS n, SUM(CASE WHEN ({p} > 0.5) = ({y} = 1) THEN 1 ELSE 0 END) AS k
               FROM {PRED_TABLE} WHERE {where} AND graded = 1 AND {y} IS NOT NULL GROUP BY close_ts)"""


def lean_sums(c, reg, end_ts, outcomes):
    """Every horizon's sums over [start, end_ts] on connection `c`. Counts only unless `outcomes`."""
    out = {}
    a = {"start": reg["window"]["start_ts"], "end": end_ts}
    lo, hi = reg["band_bp"]
    for h in reg["horizons_min"]:
        if not outcomes:
            g, n = c.execute(lean_sql(h, lo, hi, False), a).fetchone()
            out[str(h)] = {"windows": g or 0, "forecasts": n or 0}
            continue
        row = {}
        for lab, (b0, b1) in (("band", (lo, hi)), ("below", (0, lo)), ("above", (hi, 10001))):
            row[lab] = [x or 0 for x in c.execute(lean_sql(h, b0, b1, True), a).fetchone()]
        row["by_coin"] = {coin: [x or 0 for x in c.execute(lean_sql(h, lo, hi, True, coin), dict(a, coin=coin)).fetchone()]
                          for coin in COINS}
        out[str(h)] = row
    return out


def lean_window(c, reg):
    """The window's end, fixed by COUNTS alone: the registered length, extended in the registered steps while any
    horizon is short of its minimum forecasts or windows, to the registered maximum."""
    w, m = reg["window"], reg["minimum"]
    for days in w["days_steps"]:
        end = w["start_ts"] + days * 86400
        cnt = lean_sums(c, reg, end, False)
        if all(v["forecasts"] >= m["forecasts"] and v["windows"] >= m["windows"] for v in cnt.values()):
            break
    return end, cnt


def lean_test(now=None):
    """What the background owner files in the record summary: sealed (counts) until the read date, then the sums
    the registered read script turns into the verdict. A forecast still ungraded inside the window keeps it sealed."""
    reg = lean_reg()
    if not reg:
        return None
    now = now or time.time()
    try:
        with contextlib.closing(_conn()) as c:
            end, cnt = lean_window(c, reg)
            pending = c.execute(f"""SELECT COUNT(*) FROM {PRED_TABLE} WHERE graded IS NULL AND logged_ts > ?
                                    AND close_ts <= ?""", (reg["window"]["start_ts"], end)).fetchone()[0]
            not_before = end + reg["window"]["read_after_end_s"]
            sig = lean_path_sig()
            out = {"id": reg["id"], "start_ts": reg["window"]["start_ts"], "end_ts": end, "not_before_ts": not_before,
                   "band_bp": reg["band_bp"], "counts": cnt, "pending": pending, "as_of": now,
                   "path_sig": sig, "path_sig_ok": sig == reg["path_sig"],
                   "sealed": bool(now < not_before or pending)}
            if not out["sealed"]:
                out["sums"] = lean_sums(c, reg, end, True)
            return out
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return {"id": reg["id"], "sealed": True, "counts": {}, "start_ts": reg["window"]["start_ts"]}
        raise


def record_scen():
    """The scenarios' live record, as SQL sums: per horizon the three-class log loss of the page's figures minus
    the walk's null's on the same row (negative is better), its SE clustered by 15-minute window across coins
    (the ratio estimator: five coins and four looks of one window are one draw), and what was said against what
    happened. One row a horizon; the inner GROUP BY is one row a window and never leaves SQLite."""
    out = {}
    clip = lambda x: f"MIN(MAX({x}, 0.0001), 0.9999)"                         # noqa: E731
    for key, u, d, y in SCEN_KEYS:
        nu = "sc_nu.p" if key == "close" else repr(round(scen_null_up(int(key)), 6))
        if key == "close":
            # the walk's null at the close depends on the minutes left: a 14-row table of constants, joined
            nulls = " UNION ALL ".join(f"SELECT {h} AS h, {round(scen_null_up(h), 6)!r} AS p" for h in range(1, 15))
            src = f"{PRED_TABLE} JOIN ({nulls}) AS sc_nu ON sc_nu.h = sc_h"
        else:
            src = PRED_TABLE
        ll = lambda pu, pd: (f"(-LN(CASE {y} WHEN 2 THEN {clip(pu)} WHEN 0 THEN {clip(pd)} "      # noqa: E731
                             f"ELSE {clip(f'1 - ({pu}) - ({pd})')} END))")
        diff = f"({ll(u, d)} - {ll(nu, nu)})"
        q = f"""SELECT COUNT(*), SUM(n), SUM(dd), SUM(n * n), SUM(n * dd), SUM(dd * dd), SUM(su), SUM(sd), SUM(yu), SUM(yd)
                FROM (SELECT COUNT(*) AS n, SUM({diff}) AS dd, SUM({u}) AS su, SUM({d}) AS sd,
                             SUM({y} = 2) AS yu, SUM({y} = 0) AS yd
                      FROM {src} WHERE graded = 1 AND {u} IS NOT NULL AND {d} IS NOT NULL AND {y} IS NOT NULL
                      GROUP BY close_ts)"""
        try:
            with contextlib.closing(_conn()) as c:
                g, n, sd_, snn, snd, sdd, su, sdn, yu, yd = c.execute(q).fetchone()
        except sqlite3.OperationalError as e:
            if "no such table" in str(e) or "no such column" in str(e):
                return {}
            raise
        row = {"n": n or 0, "windows": g or 0, "vs": "the page's figures vs the walk's null"}
        if n:
            m = sd_ / n
            se = math.sqrt(g / (g - 1.0) * max(0.0, sdd - 2 * m * snd + m * m * snn)) / n if g > 1 else None
            row.update(diff_nats=round(m, 5), se=round(se, 5) if se else None,
                       better=bool(se and m < -2 * se), worse=bool(se and m > 2 * se),
                       said=[round(su / n, 4), round(1 - (su + sdn) / n, 4), round(sdn / n, 4)],
                       happened=[round(yu / n, 4), round(1 - (yu + yd) / n, 4), round(yd / n, 4)])
        out[key] = row
    return out


def m15_ticker(series, close_ts):
    """Kalshi's 15-minute ticker from its close: <series>-YYMONDDHHMM-MM in Eastern time
    (KXBTC15M-26NOV270445-45 closes 04:45 EST = 09:45 UTC on 2026-11-27, read live)."""
    et = datetime.fromtimestamp(close_ts, timezone.utc).astimezone(_et())
    return f"{series}-{et:%y}{et.strftime('%b').upper()}{et:%d}{et:%H}{et:%M}-{et:%M}"


def book_tick(now=None):
    """One paced read of the five open 15-minute markets' best bid / ask (GET, no retry: a 429 backs off the
    whole recorder instead). A row per market only when its book moved, or on the minute's heartbeat."""
    import urllib.error
    import kalshi
    now = now or time.time()
    close = next_close(now, 900)
    tickers = {m15_ticker(COINS[c]["m15"], close): i for i, c in enumerate(COINS)}
    _book["calls"] += 1
    try:
        d = _get(kalshi.BASE + "/markets?tickers=" + ",".join(tickers), timeout=8)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            _book["r429"] += 1
            _book["every"] = min(BOOK_MAX_EVERY_S, _book["every"] * 2)
            return 0
        raise
    _book["every"] = max(BOOK_EVERY_S, _book["every"] * 0.8)
    rows = []
    for m in (d or {}).get("markets") or []:
        ci = tickers.get(m.get("ticker"))
        if ci is None:
            continue
        yb, ya = _cents(m.get("yes_bid_dollars")), _cents(m.get("yes_ask_dollars"))
        key = (int(close), yb, ya)
        last = _book["last"].get(ci)
        if last and last[0] == key and now - last[1] < BOOK_HEARTBEAT_S:
            continue
        _book["last"][ci] = (key, now)
        rows.append((ci, int(now), int(close), int(round(yb * 10)) if yb is not None else None,
                     int(round(ya * 10)) if ya is not None else None,
                     int(_f(m.get("yes_bid_size_fp")) or 0), int(_f(m.get("yes_ask_size_fp")) or 0)))
    if rows:
        with _db_lock, contextlib.closing(_conn()) as c, c:
            c.executemany(f"INSERT OR IGNORE INTO {BOOK_TABLE} VALUES (?,?,?,?,?,?,?)", rows)
        _book["rows"] += len(rows)
    return len(rows)


BOOK_UPLOAD_MAX_ROWS = 5000      # one upload: ~200 KB of JSON; a day is ~40,000 rows, so a few minutes' batch is ~100
BOOK_UPLOAD_S = 180              # the PC uploads every three minutes


def book_export(after_ts, limit=BOOK_UPLOAD_MAX_ROWS):
    """The PC's side: the local snapshots newer than `after_ts`, oldest first, at most `limit` (bounded)."""
    with contextlib.closing(_conn()) as c:
        return [list(r) for r in c.execute(
            f"SELECT coin, ts, close_ts, yb, ya, ybs, yas FROM {BOOK_TABLE} WHERE ts > ? ORDER BY ts, coin LIMIT ?",
            (int(after_ts), int(limit)))]


def book_ingest(rows, now=None):
    """The server's side of the PC's upload: every row checked (a known coin, a snapshot no more than a day old
    nor a minute ahead, inside its own 15-minute window, prices 0-100c in tenths, sizes whole), the rest dropped;
    at most BOOK_UPLOAD_MAX_ROWS a call (the route refuses more). Returns (inserted, dropped)."""
    now = now or time.time()
    ok = []
    for r in rows[:BOOK_UPLOAD_MAX_ROWS]:
        try:
            ci, ts, close, yb, ya, ybs, yas = (None if v is None else int(v) for v in r)
        except (TypeError, ValueError):
            continue
        if not (0 <= (ci if ci is not None else -1) < len(COINS)) or ts is None or close is None:
            continue
        if not (now - 86400 <= ts <= now + 60) or close % 900 or not (close - 900 <= ts <= close):
            continue
        if any(v is not None and not 0 <= v <= 1000 for v in (yb, ya)) or any(v is None or v < 0 for v in (ybs, yas)):
            continue
        ok.append((ci, ts, close, yb, ya, ybs, yas))
    if ok:
        init_db()
        with _db_lock, contextlib.closing(_conn()) as c, c:
            before = c.total_changes
            c.executemany(f"INSERT OR IGNORE INTO {BOOK_TABLE} VALUES (?,?,?,?,?,?,?)", ok)
            ins = c.total_changes - before
    else:
        ins = 0
    return ins, len(rows) - len(ok)


def book_status():
    try:
        with contextlib.closing(_conn()) as c:
            n, lo, hi = c.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM {BOOK_TABLE}").fetchone()
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return {"rows": 0}
        raise
    return {"rows": n, "first_ts": lo, "last_ts": hi, "days": round(((hi or 0) - (lo or 0)) / 86400, 2),
            "every_s": round(_book["every"], 1), "calls": _book["calls"], "r429": _book["r429"],
            "rescore_after_days": 14, "on_server": BOOK_ON, "recorded_on": "server" if BOOK_ON else "pc"}


def _book_loop():
    while True:
        try:
            time.sleep(_book["every"])
            if ENABLED and BOOK_ON:
                book_tick()
        except Exception as e:
            errlog.note("CRYPTO-book", e)
            time.sleep(30)


# ---- the background loop (the app's background owner only) -----------------
_started = False


def next_wake(now):
    """The next second any look falls on (all looks are whole seconds before a
    quarter-hour or an hour, so the loop sleeps between them instead of
    polling: eighteen wakes an hour, where the removed recorder polled every
    90 s)."""
    best = None
    for period, looks in ((900, CHECKPOINTS["m15"]), (3600, CHECKPOINTS["hourly"])):
        base = math.floor(now / period) * period
        for k in (1, 2):
            close = base + k * period
            for cp in looks:
                t = close - cp
                if t > now and (best is None or t < best):
                    best = t
    return best


def _loop():
    last_grade = last_prune = 0.0
    while True:
        try:
            now = time.time()
            wake = next_wake(now)
            time.sleep(max(0.5, min(300.0, wake - now + 1.0)))
            if not ENABLED:
                continue
            now = time.time()
            if due_look(next_close(now, 900) - now, CHECKPOINTS["m15"]) or \
                    due_look(next_close(now, 3600) - now, CHECKPOINTS["hourly"]):
                log_tick(now)
            if now - last_grade > 240:
                last_grade = now
                # the summary is ~2 s of SQLite at steady state (231k rows): only
                # when something was graded, or the file is an hour old
                sp = _summary_path()
                gp = grade_preds(now)
                if grade_tick(now) or gp or not os.path.exists(sp) or now - os.path.getmtime(sp) > 3600:
                    write_summary()
                settle_paper(now)
            if now - last_prune > 6 * 3600:
                last_prune = now
                prune(now)
        except Exception as e:
            errlog.note("CRYPTO-loop", e)
            time.sleep(30)


def next_close(now, period):
    return (math.floor(now / period) + 1) * period


def start_background():
    global _started
    if _started or not ENABLED:
        return
    _started = True
    init_db()
    threading.Thread(target=_loop, daemon=True, name="crypto-record").start()
    if BOOK_ON:
        threading.Thread(target=_book_loop, daemon=True, name="crypto-book").start()
