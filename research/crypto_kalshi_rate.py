"""How many Kalshi reads does the crypto terminal make? A replay that counts them (2026-12-02).

The live ledger showed Kalshi 429s from crypto code on the server (CRYPTO-log 25, CRYPTO-grade 12, CRYPTO-prev15 1
in seven days), and the server's Kalshi budget is shared with every board. This replays the module -- any
revision of it -- against a counting transport on a simulated clock and reports what it sends:

  recorder   one hour of the background loop's wakes (log_tick at every look, grade_tick when 240 s have
             passed): reads an hour, and the most in any one look;
  throttled  the same :55 look (a fifteen-minute AND an hourly look) with Kalshi answering 429 to everything:
             requests sent, and the shortest gap between two of them;
  tab        one tab open on BTC's 15 Minute view for ten minutes, refreshed every 15 s as the page does
             (board + the contract's price history), served by THREE workers in turn (three module instances,
             three in-process caches, as gunicorn runs them): reads a minute, the most in one refresh, and the
             tokens they cost at Kalshi's origin.

Tokens: Kalshi's 429 headers (read 2026-12-02, unauthenticated) price every list read this module makes at 50
tokens (x-ratelimit-cost) against an IP bucket of 600 refilled 200 a second, and its edge serves any public GET
for 15 s (cache-control: public, max-age=15) -- so a URL already asked inside 15 s is counted as free here.

    python3 research/crypto_kalshi_rate.py                 # the working tree
    python3 research/crypto_kalshi_rate.py --rev b618e7e   # a revision (`git show <rev>:crypto_terminal.py`)

Nothing here touches the network: urllib's opener is replaced for the run.
"""
import contextlib
import datetime
import importlib.util
import inspect
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(_HERE, "..")
sys.path.insert(0, ROOT)
TOKENS, EDGE_S = 50, 15
T0 = 1796227200.0                 # 2026-12-02 16:00:00 UTC: an hour boundary


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class World:
    """The simulated clock and the counting transport."""

    def __init__(self):
        self.now = T0
        self.calls = []               # (t, url) of every Kalshi request sent
        self.all429 = False
        self.fail = None              # or a predicate on the URL: answer 429 to those
        self.drop = set()             # coins the batched fifteen-minute answer leaves out
        fx = json.load(open(os.path.join(_HERE, "data", "crypto", "rule_fixtures.json")))["markets"]
        self.t15 = next(m for m in fx if m["ticker"].startswith("KXBTC15M"))
        self.th = next(m for m in fx if m["ticker"].startswith("KXBTCD"))
        self.CT = None

    def iso(self, ts):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))

    def m15(self, series, close):
        coin = next(c for c, v in self.CT.COINS.items() if v["m15"] == series)
        return dict(self.t15, ticker=self.CT.m15_ticker(series, close), event_ticker=series,
                    rules_primary=self.t15["rules_primary"].replace("BRTI", self.CT.COINS[coin]["index"]),
                    open_time=self.iso(close - 900), close_time=self.iso(close), floor_strike=100003.5,
                    custom_strike={"round_digits": "2"}, yes_bid_dollars="0.4500", yes_ask_dollars="0.4700",
                    no_bid_dollars="0.5300", no_ask_dollars="0.5500", volume_fp="1000", result="", expiration_value="")

    def kalshi(self, url):
        CT, now = self.CT, self.now
        self.calls.append((now, url))
        if self.all429 or (self.fail and self.fail(url)):
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, io.BytesIO(b"{}"))
        path = url.split("/trade-api/v2", 1)[1]
        close15 = (math.floor(now / 900) + 1) * 900
        if "candlesticks" in path:
            return {"candlesticks": [{"end_period_ts": int(now) - 60 * i, "yes_bid": {"close_dollars": "0.45"},
                                      "yes_ask": {"close_dollars": "0.47"}, "volume_fp": "3"} for i in range(15, 0, -1)]}
        if path.startswith("/events?"):
            return {"events": []}
        if "status=settled" in path:
            series = path.split("series_ticker=")[1].split("&")[0]
            return {"markets": [dict(self.m15(series, close15 - 900), result="yes", expiration_value="100004.2")]}
        if "series_ticker=" in path:
            return {"markets": [self.m15(path.split("series_ticker=")[1].split("&")[0], close15)]}
        if "event_ticker=" in path:
            ev = path.split("event_ticker=")[1].split("&")[0]
            series = ev.split("-")[0]
            coin = next(c for c, v in CT.COINS.items() if v["hourly"] == series)
            closeh = (math.floor(now / 3600) + 1) * 3600
            settled = ev != CT.hourly_event_ticker(series, datetime.datetime.fromtimestamp(closeh, datetime.timezone.utc))
            out = []
            for k in range(188):          # bitcoin's hourly ladder: 188 strikes, ~360 KB raw
                s = 90000.0 + 250.0 * k - 0.01
                out.append(dict(self.th, ticker=f"{ev}-T{s:.2f}", event_ticker=ev, close_time=self.iso(closeh),
                                open_time=self.iso(closeh - 3600), floor_strike=s,
                                rules_primary=self.th["rules_primary"].replace("69799.99", f"{s:.2f}")
                                .replace("(BRTI)", f"({CT.COINS[coin]['index']})"),
                                yes_bid_dollars="0.3000", yes_ask_dollars="0.3200", no_ask_dollars="0.7000",
                                volume_fp="10", expiration_value="100004.2" if settled else ""))
            return {"markets": out}
        if "tickers=" in path:
            open15 = {CT.m15_ticker(v["m15"], close15): v["m15"] for v in CT.COINS.values()}
            gone = {CT.COINS[c]["m15"] for c in self.drop}
            return {"markets": [self.m15(open15[t], close15) if t in open15 else
                                {"ticker": t, "result": "yes", "expiration_value": "100004.2"}
                                for t in path.split("tickers=")[1].split(",") if open15.get(t) not in gone]}
        return {}

    def exchange(self, url):
        now = self.now
        if "candles" in url:
            t0 = int(now // 60 * 60)
            return [[t0 - 60 * i, 1.0e5, 1.0e5 + 50, 1.0e5 - 20 + i % 7, 1.0e5 + (i * 37) % 41, 3.0] for i in range(300)]
        if "kraken" in url:
            return {"result": {"XXBTZUSD": {"a": ["100010.0"], "b": ["100000.0"], "c": ["100005.0"]}}}
        if "gemini" in url:
            return {"bid": "100001", "ask": "100011", "last": "100006", "volume": {"timestamp": now * 1000}}
        if "bitstamp" in url:
            return {"bid": "100002", "ask": "100012", "last": "100007", "timestamp": str(int(now))}
        return {"bid": "100000", "ask": "100010", "price": "100005",
                "time": time.strftime("%Y-%m-%dT%H:%M:%S.000000Z", time.gmtime(now))}

    def urlopen(self, req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        self.now += 0.05                                   # a request takes a moment
        d = self.kalshi(url) if "kalshi.com" in url else self.exchange(url)
        return _Resp(json.dumps(d).encode("utf-8"))

    def sleep(self, s):
        self.now += max(0.0, float(s))

    @contextlib.contextmanager
    def installed(self):
        import errlog
        saved = (urllib.request.urlopen, time.time, time.sleep, errlog.note)
        urllib.request.urlopen, time.time, time.sleep = self.urlopen, (lambda: self.now), self.sleep
        self.notes = []
        errlog.note = lambda *a, **k: self.notes.append((a[0] if a else None, k.get("msg") or (a[1] if len(a) > 1 else None)))
        try:
            yield
        finally:
            urllib.request.urlopen, time.time, time.sleep, errlog.note = saved


def load(src_path, name):
    """One instance of the module (its own in-process cache, as one gunicorn worker has)."""
    spec = importlib.util.spec_from_file_location(name, src_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.__file__ = os.path.join(ROOT, "crypto_terminal.py")         # research() reads beside the real module
    return mod


def _tokens(calls):
    """Origin cost: 50 a list read, a URL already asked within the edge's 15 s free."""
    last, tok = {}, 0
    for t, url in calls:
        if url not in last or t - last[url] >= EDGE_S:
            tok += TOKENS
        last[url] = t
    return tok


def _max_within(calls, span):
    ts = [t for t, _u in calls]
    return max((sum(1 for u in ts if t <= u < t + span) for t in ts), default=0)


def measure(src_path):
    """{recorder, throttled, tab} for the module at `src_path`."""
    out = {}
    tmp = tempfile.mkdtemp(prefix="cx-rate-")
    old_env = {k: os.environ.get(k) for k in ("CRYPTO_DB", "CRYPTO_CACHE_DIR", "VIGIL_NO_BG")}
    os.environ.update(CRYPTO_DB=os.path.join(tmp, "crypto_record.db"), CRYPTO_CACHE_DIR=os.path.join(tmp, "shared"),
                      VIGIL_NO_BG="1")
    try:
        # ---- the recorder, one hour of the loop's own wakes -------------------------------------------------
        w = World()
        with w.installed():
            CT = w.CT = load(src_path, "cx_rate_rec")
            CT._fee = lambda t, c: 7.0 * c / 100 * (1 - c / 100)
            CT.init_db()
            w.now = T0 - 3600.0
            per_look, last_grade, end = [], 0.0, T0
            while True:
                wake = CT.next_wake(w.now)
                if wake >= end:
                    break
                w.now = wake + 1.0
                n0 = len(w.calls)
                if CT.due_look(CT.next_close(w.now, 900) - w.now, CT.CHECKPOINTS["m15"]) or \
                        CT.due_look(CT.next_close(w.now, 3600) - w.now, CT.CHECKPOINTS["hourly"]):
                    CT.log_tick(w.now)
                n1 = len(w.calls)
                if w.now - last_grade > 240:
                    last_grade = w.now
                    CT.grade_preds(w.now)
                    CT.grade_tick(w.now)
                per_look.append((wake - (T0 - 3600.0), n1 - n0, len(w.calls) - n1))
            out["recorder"] = {"wakes": len(per_look), "reads_an_hour": len(w.calls),
                               "log_reads": sum(x[1] for x in per_look), "grade_reads": sum(x[2] for x in per_look),
                               "most_in_one_look": max(x[1] + x[2] for x in per_look),
                               "reads_at_hourly_only_looks": [x[1] for x in per_look if x[0] % 3600 in (1800.0, 2700.0)],
                               "tokens_an_hour": _tokens(w.calls)}
            # ---- the :55 look with Kalshi answering 429 to everything ---------------------------------------
            w.calls, w.all429 = [], True
            if hasattr(CT, "_buckets"):
                for b in CT._buckets.values():
                    b.n = b.burst
            w.now = T0 - 300.0 + 1.0
            CT.log_tick(w.now)
            ts = [t for t, _u in w.calls]
            gaps = [b - a for a, b in zip(ts, ts[1:])]
            out["throttled"] = {"requests_in_one_look": len(w.calls), "shortest_gap_s": round(min(gaps), 2) if gaps else None,
                                "most_within_3_s": _max_within(w.calls, 3.0),
                                "tokens_asked_within_3_s": TOKENS * _max_within(w.calls, 3.0)}
        # ---- a tab open for ten minutes, three workers ------------------------------------------------------
        w = World()
        with w.installed():
            workers = [load(src_path, f"cx_rate_w{i}") for i in range(3)]
            for m in workers:
                m._fee = lambda t, c: 7.0 * c / 100 * (1 - c / 100)
            w.CT = workers[0]
            workers[0].init_db()
            w.now = T0 + 7.0
            per_refresh = []
            held = 0
            for i in range(40):
                m = workers[i % 3]
                n0 = len(w.calls)
                d = m.board("BTC", "m15") if "tab" in inspect.signature(m.board).parameters else m.board("BTC")
                tk = ((d.get("windows") or {}).get("m15") or {}).get("ticker")
                if tk:
                    try:
                        m.contract_history("BTC", tk)
                    except Exception as e:             # a held-back read is not a request sent
                        held += type(e).__name__ == "Paced"
                per_refresh.append(len(w.calls) - n0)
                w.now = T0 + 7.0 + 15.0 * (i + 1)
            out["tab"] = {"refreshes": len(per_refresh), "reads_a_minute": round(len(w.calls) / 10.0, 1),
                          "most_in_one_refresh": max(per_refresh), "tokens_a_minute": round(_tokens(w.calls) / 10.0),
                          "tokens_in_the_worst_refresh": TOKENS * max(per_refresh),
                          "held_back": sum(getattr(m, "_kx", {}).get("paced", 0) for m in workers),
                          "served_stale": sum(getattr(m, "_kx", {}).get("stale", 0) for m in workers),
                          "contract_reads_refused": held}
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def main(argv):
    path = os.path.join(ROOT, "crypto_terminal.py")
    tmp = None
    if "--rev" in argv:
        rev = argv[argv.index("--rev") + 1]
        tmp = tempfile.mkdtemp(prefix="cx-rev-")
        path = os.path.join(tmp, "crypto_terminal_rev.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(subprocess.run(["git", "show", f"{rev}:crypto_terminal.py"], cwd=ROOT, capture_output=True,
                                    text=True, check=True).stdout)
    try:
        print(json.dumps(measure(path), indent=1))
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
