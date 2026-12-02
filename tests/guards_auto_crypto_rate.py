"""Guards for the crypto terminal's Kalshi budget (2026-12-02; crypto_terminal._kalshi and its lanes,
research/crypto_kalshi_rate.py). The server's Kalshi budget is shared with every board and counted per IP; the
ledger showed crypto's own 429s (CRYPTO-log 25, CRYPTO-grade 12, CRYPTO-prev15 1 in seven days). What each proves:

  RL1  the replay's counts: the recorder's reads an hour and in one look, a fully throttled look, an open tab
       served by three workers -- each at the figure the old code missed (108 / 10 / 15 / 16.2 a minute / 6);
  RL2  the door: a page read is one attempt, a 429 starts a cooldown in which nothing is sent, a held answer is
       served only while it is still the right market; the recorder has its own lane, spaced retries, a breaker;
  RL3  the buckets: a burst of page reads sends four, fifteen a minute, and cannot spend the recorder's;
  RL4  throttling is ledgered as itself, once per ten minutes, and a read not sent is never ledgered;
  RL5  the URLs are ones Kalshi's edge can serve: one batched fifteen-minute read for every coin, candlestick
       reads aligned to the minute;
  RL6  the workers share the longer-lived answers through a bounded set of small files;
  RL7  the tab asks for its own tab's ladder, says when Kalshi's prices are a held read, and stays paper only.

    python3 tests/guards_auto_crypto_rate.py      # exits 1 on any failed check
"""
import contextlib
import inspect
import os
import shutil
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "research"))
_SRC = os.path.join(_ROOT, "crypto_terminal.py")


def _read(*p):
    with open(os.path.join(_ROOT, *p), encoding="utf-8") as f:
        return f.read()


@contextlib.contextmanager
def _world(KR, shared=True):
    """A fresh module instance on the replay's counting transport and clock."""
    tmp = tempfile.mkdtemp(prefix="cx-rl-")
    old = {k: os.environ.get(k) for k in ("CRYPTO_DB", "CRYPTO_CACHE_DIR")}
    os.environ["CRYPTO_DB"] = os.path.join(tmp, "crypto_record.db")
    if shared:
        os.environ["CRYPTO_CACHE_DIR"] = os.path.join(tmp, "shared")
    else:
        os.environ.pop("CRYPTO_CACHE_DIR", None)
    w = KR.World()
    try:
        with w.installed():
            CT = w.CT = KR.load(_SRC, "cx_rl_mod")
            CT._fee = lambda t, c: 7.0 * c / 100 * (1 - c / 100)
            yield w, CT, tmp
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)


def run(ck):
    import crypto_kalshi_rate as KR
    import crypto_terminal as CT0
    src = _read("crypto_terminal.py")

    # ---- RL1 ---------------------------------------------------------------------------------------------
    m = KR.measure(_SRC)
    r, t, tab = m["recorder"], m["throttled"], m["tab"]
    ck("RL1 the replay's counts (research/crypto_kalshi_rate.py, a counting transport on a simulated clock). The "
       "recorder: 18 wakes an hour, at most 34 Kalshi reads (16 batched fifteen-minute reads, 15 hourly ladders, "
       "grading) where the old loop sent 108, at most 6 in one look where it sent 10, and the hourly-only looks at "
       ":30 and :45 read the five ladders and no fifteen-minute market (the old loop read all five for nothing)",
       r["wakes"] == 18 and r["reads_an_hour"] <= 34 and r["log_reads"] == 31 and r["most_in_one_look"] <= 6
       and r["reads_at_hourly_only_looks"] == [5, 5] and r["tokens_an_hour"] <= 1700, str(r))
    ck("RL1b a look in which Kalshi answers 429 to everything sends 3 requests, 2.5 s or more apart, and stops (the "
       "old loop sent 15, each coin retried at once by the boards' getter: 250 tokens asked inside 3 s of an empty "
       "bucket)",
       t["requests_in_one_look"] == 3 and t["shortest_gap_s"] >= 2.5 and t["most_within_3_s"] <= 2, str(t))
    ck("RL1c one tab open for ten minutes, refreshed every 15 s and served by three workers in turn: under 8 Kalshi "
       "reads a minute and never more than 4 in one refresh (200 of the IP bucket's 600 tokens) where the old code "
       "sent 16.2 a minute and 6 in a refresh (300)",
       tab["reads_a_minute"] <= 8.0 and tab["most_in_one_refresh"] <= 4 and tab["tokens_a_minute"] <= 400, str(tab))

    # ---- RL2 the door ------------------------------------------------------------------------------------
    with _world(KR) as (w, CT, _tmp):
        w.now = KR.T0 + 100.0
        h1 = CT.hourly_markets("BTC", w.now)                       # held: this hour's ladder
        n0 = len(w.calls)
        w.all429 = True
        w.now += 20.0                                              # past the 15 s TTL
        h2 = CT.hourly_markets("BTC", w.now)                       # one attempt, 429 -> the held ladder
        sent_429 = len(w.calls) - n0
        cool1 = CT.kalshi_status()["cooldown_s"]
        w.now += 5.0
        h3 = CT.hourly_markets("BTC", w.now)                       # cooling down: nothing sent
        sent_cool = len(w.calls) - n0 - sent_429
        try:
            CT._settled_m15("ETH")                                 # nothing held: Paced, not an answer
            nothing = False
        except CT.Paced:
            nothing = True
        # the recorder is not held by the page's cooldown: its own lane, three spaced attempts, then the breaker
        n1 = len(w.calls)
        try:
            CT._in_lane("rec")(CT._kalshi)("/markets?tickers=X")
            rec_err = None
        except Exception as e:
            rec_err = type(e).__name__
        rec_ts = [x[0] for x in w.calls[n1:]]
        try:
            CT._in_lane("rec")(CT._kalshi)("/markets?tickers=Y")
            broke = False
        except CT.Paced:
            broke = True
        rec_after = len(w.calls) - n1
        # an hour on, still cooling down or throttled: last hour's ladder is NOT this hour's
        w.now = KR.T0 + 3600.0 + 5.0
        CT._kx["until"] = w.now + 60.0
        try:
            CT.hourly_markets("BTC", w.now)
            wrong_hour = True
        except CT.Paced:
            wrong_hour = False
        # the owner's click reads one market whatever the cooldown; a 429 there is said, not retried
        n2 = len(w.calls)
        try:
            CT._market_now("KXBTC15M-X", "BTC")
            act = None
        except Exception as e:
            act = type(e).__name__
        act_sent = len(w.calls) - n2
        # recovery: the cooldown over and Kalshi answering, the step halves away
        w.all429 = False
        CT._kx.update(until=w.now - 1.0, step=30.0)
        CT.hourly_markets("BTC", w.now)
        step_after = CT._kx["step"]
        st = CT.kalshi_status()
    ck("RL2 the door: a page read is ONE attempt (no retry into an empty bucket); a 429 starts a cooldown (15 s, "
       "doubling to 240) in which no page read is sent; the held answer is served meanwhile only while it is still "
       "the right market -- last hour's ladder is never served as this hour's, and a read with nothing held raises "
       "Paced; the owner's paper buy or sell reads its one market whatever the cooldown",
       sent_429 == 1 and h2 == h1 and h3 == h1 and sent_cool == 0 and 0 < cool1 <= 15.0 and nothing
       and not wrong_hour and act == "Paced" and act_sent == 1 and st["stale"] >= 2 and st["paced"] >= 3
       and step_after == 15.0 and (CT.KX_COOL_S, CT.KX_COOL_MAX_S) == (15.0, 240.0),
       f"{sent_429} {sent_cool} {cool1} {nothing} {wrong_hour} {act} {act_sent} {st} {step_after}")
    gaps = [round(b - a, 2) for a, b in zip(rec_ts, rec_ts[1:])]
    ck("RL2b the recorder's lane: not held by the page's cooldown, three attempts spaced 2.5 s and 5 s (Kalshi's "
       "bucket refills from empty in 3 s; its documentation asks for a backoff and charges no cooldown penalty), "
       "and a read refused through both retries ends the look's Kalshi reads for 30 s -- the next asks nothing",
       rec_err == "HTTPError" and len(rec_ts) == 3 and gaps[0] >= 2.5 and gaps[1] >= 5.0 and broke and rec_after == 3
       and CT.KX_REC_RETRY_S == (2.5, 5.0) and CT.KX_REC_BREAK_S == 30.0
       and all(getattr(CT0, f).__wrapped__ for f in ("log_tick", "grade_tick", "settle_paper")),
       f"{rec_err} {gaps} {broke} {rec_after}")

    # ---- RL3 the buckets ---------------------------------------------------------------------------------
    with _world(KR) as (w, CT, _tmp):
        w.now = KR.T0 + 50.0
        sent = held = 0
        for i in range(100):                                       # a hundred page reads in the same instant
            try:
                CT._kalshi(f"/markets?tickers=A{i}")
                sent += 1
            except CT.Paced:
                held += 1
        burst_calls = len(w.calls)
        rec_ok = CT._in_lane("rec")(CT._kalshi)("/markets?tickers=R") is not None      # the recorder's own bucket
        n0 = len(w.calls)
        for i in range(600):                                       # ten minutes of a page asking every second
            w.now = KR.T0 + 60.0 + i
            with contextlib.suppress(CT.Paced):
                CT._kalshi(f"/markets?tickers=B{i}")
        per_min = (len(w.calls) - n0) / 10.0
    ck("RL3 the buckets (per process): a hundred page reads in one instant send 4 -- 200 of the IP's 600 tokens, a "
       "list read costing 50 (x-ratelimit-cost, read 2026-12-02) -- and a page asking every second for ten minutes "
       "sends 15 a minute; a page that has spent its bucket has not spent the recorder's",
       sent == 4 and held == 96 and burst_calls <= 5 and rec_ok and 14.0 <= per_min <= 15.5
       and (CT.KX_PAGE_BURST, CT.KX_PAGE_EVERY_S, CT.KX_REC_BURST) == (4, 4.0, 8), f"{sent} {held} {per_min}")

    # ---- RL4 the ledger ----------------------------------------------------------------------------------
    with _world(KR) as (w, CT, _tmp):
        CT.init_db()
        w.now = KR.T0 + 100.0
        CT.board("BTC", "m15")
        w.all429 = True
        for i in range(8):                                         # two minutes of boards under a throttle
            w.now += 15.0
            b = CT.board("BTC", "m15")
        notes = [n for n in w.notes if n[0] and str(n[0]).startswith("CRYPTO")]
        w.now += CT.KX_NOTE_S + 300.0
        CT.board("BTC", "m15")
        again = [n for n in w.notes if n[0] == "CRYPTO-429"]
    ck("RL4 throttling is ledgered as itself: one CRYPTO-429 row per ten minutes a process, with how many reads "
       "were refused, and no CRYPTO-m15 / -hourly / -prev15 row for a read crypto chose not to send; the board "
       "still answers, with the last fifteen-minute market it held and its cooldown stated",
       [n[0] for n in notes] == ["CRYPTO-429"] and "429 to 1 of" in notes[0][1] and len(again) == 2
       and b.get("m15") is not None and b["kalshi"]["cooldown_s"] > 0 and b["kalshi"]["r429"] >= 2
       and "if not isinstance(e, Paced):" in inspect.getsource(CT0._note), f"{notes} {b.get('kalshi')}")

    # ---- RL5 the URLs ------------------------------------------------------------------------------------
    with _world(KR) as (w, CT, _tmp):
        w.now = KR.T0 + 61.0
        for coin in CT.COINS:
            CT.m15_market(coin)
        batch_urls = {u for _t, u in w.calls}
        n_batch = len(w.calls)
        tk = CT.m15_market("BTC")["ticker"]
        CT.contract_history("BTC", tk)
        CT._cache.clear()
        shutil.rmtree(os.environ["CRYPTO_CACHE_DIR"], ignore_errors=True)
        w.now += 40.0                                              # the same minute, another worker
        CT.contract_history("BTC", tk)
        cand = [u for _t, u in w.calls if "candlesticks" in u]
        # a coin the batch does not carry is read by its series, alone; a refused batch reads no series at all
        CT._cache.clear()
        w.drop = {"DOGE"}
        w.now += 30.0
        n0 = len(w.calls)
        got = {c: CT.m15_market(c, fresh=True, batch=CT.m15_batch(w.now, fresh=True)) for c in ("BTC", "DOGE")}
        fallback = [u for _t, u in w.calls[n0:] if "series_ticker=" in u]
        w.all429 = True
        w.now = KR.T0 + 900.0 - 300.0 + 1.0                        # a fifteen-minute look
        n1 = len(w.calls)
        CT.init_db()
        CT.log_tick(w.now)
        refused = [u for _t, u in w.calls[n1:]]
    ck("RL5 the reads are ones Kalshi's edge can serve to everyone for its 15 s (cache-control: public, max-age=15): "
       "the five coins' fifteen-minute markets are ONE URL (tickers=, built from the next quarter-hour), and a "
       "candlestick read is aligned to the minute -- a second in the URL made every call a new URL at 50 tokens; a "
       "coin the batch leaves out is read by its series, alone, and a refused batch is not followed by five series "
       "reads into the same throttle",
       n_batch == 1 and len(batch_urls) == 1 and all(CT.COINS[c]["m15"] in next(iter(batch_urls)) for c in CT.COINS)
       and len(cand) == 2 and cand[0] == cand[1] and "end_ts=" in cand[0]
       and int(cand[0].split("end_ts=")[1].split("&")[0]) % 60 == 0
       and got["BTC"]["ticker"] != got["DOGE"]["ticker"] and len(fallback) == 1 and "KXDOGE15M" in fallback[0]
       and len(refused) == 3 and not any("series_ticker=" in u for u in refused)
       and "now // 60 * 60 + 60" in inspect.getsource(CT0.position_value), f"{n_batch} {cand} {fallback} {len(refused)}")

    # ---- RL6 the shared files ----------------------------------------------------------------------------
    with _world(KR) as (w, CT, tmp):
        w.now = KR.T0 + 100.0
        a = CT.hourly_markets("BTC", w.now, ttl=60)
        CT._settled_m15("BTC")
        n0 = len(w.calls)
        CT._cache.clear()                                          # another worker: nothing in its own memory
        w.now += 30.0
        b = CT.hourly_markets("BTC", w.now, ttl=60)
        CT._settled_m15("BTC")
        from_file = len(w.calls) - n0
        for coin in CT.COINS:
            for k in range(3):
                w.now += 61.0
                CT._cache.clear()
                with contextlib.suppress(CT.Paced):
                    CT.hourly_markets(coin, w.now, ttl=60)
        files = sorted(os.listdir(os.environ["CRYPTO_CACHE_DIR"]))
        with open(os.path.join(os.environ["CRYPTO_CACHE_DIR"], "hourly-BTC.json"), "w") as fh:
            fh.write('{"ts": 1, "v"')                              # half-written: a miss, never an error
        CT._cache.clear()
        w.now += 300.0
        c = CT.hourly_markets("BTC", w.now, ttl=60)
    os.environ.pop("CRYPTO_CACHE_DIR", None)
    ck("RL6 three workers hold one copy of the answers kept longer than the edge's 15 s (a 60-second ladder was "
       "fetched by whichever worker had not seen it): a second worker reads the file, not Kalshi; the files are a "
       "fixed handful named by coin and kind (they cannot grow as windows roll); a half-written file is a miss; a "
       "hermetic test process shares nothing unless a directory is named",
       a == b and from_file == 0 and set(files) <= {f"{k}-{coin}.json" for coin in CT0.COINS
                                                    for k in ("hourly", "settled15", "prevhour", "dailyev", "dailywin", "contract")}
       and len(files) == 6 and c["event"] == a["event"] and CT0._shared_dir() is None, f"{from_file} {files}")

    # ---- RL7 the tab and the routes ----------------------------------------------------------------------
    js = _read("static", "crypto.js")
    appsrc = _read("app.py")
    bsrc = inspect.getsource(CT0.board)
    ksrc = inspect.getsource(CT0._kalshi)
    ck("RL7 the tab asks for the ladder of the tab on screen (the other tabs' ladders are read once a minute), says "
       "when Kalshi's prices are a held read and for how long, keeps the price history it has when that read is "
       "held back; the routes answer a held read without a ledger row; the door is GET only through the module's "
       "one request builder and no longer the boards' retrying getter (paper only: no key, no order)",
       '"&tab=" + encodeURIComponent(st.tab)' in js and "function kalshiNote()" in js and "K.cooldown_s > 0" in js
       and "k && k.paced ? st.contract : null" in js and "ttl=KX_CDN_S if tab in (None, \"hourly\") else 60" in bsrc
       and appsrc.count("except crypto_terminal.Paced:") == 3 and 'tab if tab in ("m15", "hourly", "daily") else None' in appsrc
       and "_get(kalshi.BASE + path" in ksrc and "_get_json" not in src and src.count("urllib.request.Request(") == 1
       and "KX_CDN_S = 15" in src and "x-ratelimit-cost: 50" in src)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
