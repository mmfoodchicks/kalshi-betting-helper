"""Guards for Vigil Stocks S0 (2026-12-08, section ST; research/reports/stocks_plan.md). The owner: build the stock
research system INSIDE Vigil. S0 is the safety core every later phase stands on, so these guards hold its rules, not
its features:

  ST1  paper only: the config refuses any base URL but the paper one (the live host by name), placeholder or empty
       keys, and is never read outside the PC worker; check_url refuses the live host, http, look-alike hosts,
       credentials or a port in the URL, a malformed port, and paths off the read-only allowlist (order endpoints too)
  ST2  read only: the door sends GET and nothing else -- the module's source holds no other method and no order call;
       every request the doctor makes is a GET to an allowlisted URL with the paper keys in Alpaca's headers
  ST3  the keys never leave: the Keys repr, every error text the door returns (a network error that echoes them, an
       HTTP error body that echoes them) and every doctor line are free of both values
  ST4  the doctor reads what it is given: an active account PASSes, a blocked one FAILs, a 401 says to check the paper
       pair, the SIP refusal is a NOTE (the free plan as sold), Ollama absent is a SKIP, and it always says orders are
       impossible in this release; times are Mountain time and built without glibc-only strftime codes
  ST5  the risk manager refuses every rule by name (observe mode, shorts, the position, exposure and budget limits
       with pending orders counted, the entries cap, the daily loss and drawdown lockouts, the emergency stop, a stale,
       one-sided or wide quote) and passes a clean entry; an exit passes through a lockout but never in OBSERVE, and
       never sells more than is held
  ST6  overrides only tighten: a looser limit sent from anywhere is ignored; the risk module imports no model,
       strategy or broker code

    python3 tests/guards_auto_stocks.py      # exits 1 on any failed check
"""
import json
import os
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

KID, SEC = "PKTESTKEYID0123456789", "sEcReTvAlUe0123456789abcdefghijklmnopqrst"
CFG = {"key_id": KID, "secret": SEC}


def _answers(table):
    """A stand-in for the network: {url prefix: (status, body dict)}; records every call."""
    calls = []

    def fetch(url, headers, timeout):
        calls.append((url, dict(headers)))
        for pre, (st, body) in table.items():
            if url.startswith(pre):
                return st, json.dumps(body).encode()
        return 404, b"{}"
    return fetch, calls


def _redirect_check(B):
    """A local server answers 302 to a second one; the door must return the 3xx and the second must see nothing (the
    default urllib handler would follow it carrying both key headers -- reproduced by the review, 2026-12-08)."""
    import http.server
    import threading
    hits = []

    class Target(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(dict(self.headers))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass
    tgt = http.server.HTTPServer(("127.0.0.1", 0), Target)

    class Hop(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{tgt.server_port}/v2/orders")
            self.end_headers()

        def log_message(self, *a):
            pass
    hop = http.server.HTTPServer(("127.0.0.1", 0), Hop)
    for srv in (tgt, hop):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        st, _body = B._fetch(f"http://127.0.0.1:{hop.server_port}/v2/clock", {"APCA-API-KEY-ID": "K"}, 3)
    finally:
        for srv in (tgt, hop):
            srv.shutdown()
            srv.server_close()
    return {"status": st, "target_hits": len(hits)}


def run(ck):
    import stocks_broker as B
    import stocks_risk as R

    # ---- ST1 --------------------------------------------------------------------------------------------------------
    live = B.config({"key_id": KID, "secret": SEC, "base_url": "https://" + B.LIVE_HOST})
    lookalike = B.config({"key_id": KID, "secret": SEC, "base_url": "https://paper-api.alpaca.markets.evil.com"})
    ok_cfg = B.config(dict(CFG))
    ok_trail = B.config(dict(CFG, base_url=B.PAPER_URL + "/"))
    placeholder = B.config({"key_id": "PASTE-YOUR-PAPER-KEY-ID-HERE", "secret": "PASTE-YOUR-PAPER-SECRET-HERE"})
    empty = B.config({"key_id": KID})
    saved = os.environ.get("VIGIL_PC_WORKER")
    os.environ["VIGIL_PC_WORKER"] = "1"                 # the suite still sets VIGIL_NO_BG: never read the real file
    try:
        not_here = B.config()
    finally:
        if saved is None:
            os.environ.pop("VIGIL_PC_WORKER", None)
        else:
            os.environ["VIGIL_PC_WORKER"] = saved

    def refused(url):
        try:
            B.check_url(url)
            return False
        except B.Refused:
            return True
    bad_urls = ["https://" + B.LIVE_HOST + "/v2/account", "http://paper-api.alpaca.markets/v2/account",
                "https://paper-api.alpaca.markets.evil.com/v2/account", "https://evil.com/v2/account",
                "https://user:pw@paper-api.alpaca.markets/v2/account", "https://paper-api.alpaca.markets:443/v2/account",
                "https://paper-api.alpaca.markets:abc/v2/account", "https://evil.com@paper-api.alpaca.markets/v2/clock",
                "https://paper-api.alpaca.markets/v2/orders/abc", "https://paper-api.alpaca.markets/v2/positions/SPY",
                "https://paper-api.alpaca.markets/v2/account/configurations", "https://data.alpaca.markets/v2/account",
                "https://paper-api.alpaca.markets/v2/orders:cancel", "https://[paper-api.alpaca.markets]/v2/account",
                "https://paper-api.alpaca.markets/v2/assets/..", "https://data.alpaca.markets/v2/stocks/../bars"]
    good_urls = ["https://paper-api.alpaca.markets/v2/account", "https://paper-api.alpaca.markets/v2/clock",
                 "https://paper-api.alpaca.markets/v2/orders?status=open", "https://paper-api.alpaca.markets/v2/assets/BRK.B",
                 "https://data.alpaca.markets/v2/stocks/SPY/bars/latest?feed=iex",
                 "https://data.alpaca.markets/v2/stocks/bars?symbols=SPY,QQQ&timeframe=1Min"]
    ck("ST1 paper only: the config refuses a live or look-alike base URL, placeholder and missing keys, and is never "
       "read outside the PC worker; the door refuses the live host, http, look-alikes, credentials or a port, a "
       "malformed port and every path off the read-only allowlist (order and position endpoints by id too)",
       live[0] is None and "paper trading only" in live[1] and lookalike[0] is None and ok_cfg[0] is not None
       and ok_trail[0] is not None and placeholder[0] is None and empty[0] is None
       and not_here[0] is None and "PC only" in not_here[1]
       and all(refused(u) for u in bad_urls) and not any(refused(u) for u in good_urls),
       str((live, lookalike, placeholder, empty, not_here, [u for u in bad_urls if not refused(u)],
            [u for u in good_urls if refused(u)])))

    # ---- ST2 --------------------------------------------------------------------------------------------------------
    src = open(os.path.join(_ROOT, "stocks_broker.py")).read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("#"))
    methods = {m for m in ("POST", "DELETE", "PATCH", "PUT") if f'"{m}"' in code or f"'{m}'" in code}
    table = {B.PAPER_URL + "/v2/account": (200, {"status": "ACTIVE", "cash": "100000"}),
             B.PAPER_URL + "/v2/clock": (200, {"is_open": False, "next_open": "2026-12-08T09:30:00-05:00",
                                              "next_close": "2026-12-08T16:00:00-05:00"}),
             B.DATA_URL + "/v2/stocks/SPY/bars/latest?feed=iex": (200, {"bar": {"t": "2026-12-07T20:59:00Z"}}),
             B.DATA_URL + "/v2/stocks/SPY/bars/latest?feed=sip": (403, {"message": "subscription does not permit"})}
    fetch, calls = _answers(table)
    rows = B.doctor(dict(CFG), fetch=fetch, ollama_fetch=lambda u, h, t: (_ for _ in ()).throw(OSError("refused")))
    all_get_ok = all(not refused(u) for u, _h in calls) and calls
    # what the opener is actually handed: a GET with no body (a source scan alone passes an evasive mutant)
    sent = []

    class _Stub:
        def open(self, req, timeout=None):
            sent.append((req.get_method(), req.data))
            raise OSError("stub")
    saved_opener, B._OPENER = B._OPENER, _Stub()
    try:
        B._fetch("https://paper-api.alpaca.markets/v2/clock", {}, 1)
    except OSError:
        pass
    finally:
        B._OPENER = saved_opener
    redirect = _redirect_check(B)
    keyed = all(h.get("APCA-API-KEY-ID") == KID and h.get("APCA-API-SECRET-KEY") == SEC for _u, h in calls)
    ck("ST2 read only: the door's source sends GET and holds no other HTTP method and no order call, and the opener "
       "is handed a GET with no body; a REDIRECT is never followed (a 302 comes back as a 302 and the host it points "
       "at sees nothing, so the keys never travel); every request the doctor makes is a GET to an allowlisted URL "
       "carrying the paper keys in Alpaca's headers",
       not methods and code.count("method=") == 1 and 'method="GET"' in code and "_OPENER.open(req" in code
       and sent == [("GET", None)] and redirect["status"] in (301, 302, 307, 308) and redirect["target_hits"] == 0
       and not refused("https://paper-api.alpaca.markets/v2/orders") and all_get_ok and keyed and len(calls) == 4,
       str((methods, calls[:5])))

    # ---- ST3 --------------------------------------------------------------------------------------------------------
    keys = ok_cfg[0]

    def echo_err(url, headers, timeout):
        raise OSError(f"failed with headers {headers}")

    def echo_body(url, headers, timeout):
        return 401, json.dumps({"message": f"bad key {KID} / {SEC}"}).encode()
    _s1, _d1, e1 = B.get(keys, B.PAPER_URL + "/v2/account", fetch=echo_err)
    _s2, _d2, e2 = B.get(keys, B.PAPER_URL + "/v2/account", fetch=echo_body)
    rows401 = B.doctor(dict(CFG), fetch=echo_body, ollama_fetch=lambda u, h, t: (404, b""))
    texts = [repr(keys), str(keys), e1, e2] + [d for _n, _s, d in rows + rows401]
    ck("ST3 the keys never leave: the Keys repr, a network error that echoes the headers, an HTTP error body that "
       "echoes the keys, and every doctor line carry neither value",
       all(KID not in t and SEC not in t for t in texts) and e1 and e2 and "<redacted>" in e2,
       str([t for t in texts if KID in t or SEC in t][:2]))

    # ---- ST4 --------------------------------------------------------------------------------------------------------
    st = {n: (s, d) for n, s, d in rows}
    blocked_rows = B.doctor(dict(CFG), fetch=_answers(dict(table, **{
        B.PAPER_URL + "/v2/account": (200, {"status": "ACTIVE", "cash": "5", "trading_blocked": True})}))[0],
        ollama_fetch=lambda u, h, t: (200, json.dumps({"models": [{"name": "qwen3:8b"}]}).encode()))
    bst = {n: (s, d) for n, s, d in blocked_rows}
    st401 = {n: (s, d) for n, s, d in rows401}
    ck("ST4 the doctor reads what it is given: an active account PASSes with its paper cash, a blocked one FAILs "
       "naming the block, a 401 says to check the PAPER pair and stops, the SIP refusal is a NOTE, Ollama absent is a "
       "SKIP and present a PASS naming the model, orders are said to be impossible; the clock reads Mountain time "
       "built without %-d / %-I (Windows has neither)",
       st["paper keys"][0] == "PASS" and st["paper account"][0] == "PASS" and "$100,000.00" in st["paper account"][1]
       and st["market clock"][0] == "PASS" and "Tue Dec 8 7:30 AM MT" in st["market clock"][1]
       and st["market data (IEX)"][0] == "PASS" and st["full SIP feed"][0] == "NOTE"
       and st["local model (Ollama, optional)"][0] == "SKIP" and st["orders"][0] == "NOTE"
       and bst["paper account"][0] == "FAIL" and "trading_blocked" in bst["paper account"][1]
       and bst["local model (Ollama, optional)"] == ("PASS", "qwen3:8b")
       and st401["paper account"][0] == "FAIL" and "PAPER" in st401["paper account"][1] and len(rows401) == 2
       and "%-" not in code and B.doctor({"key_id": KID})[0][1] == "FAIL",
       str((rows, blocked_rows, rows401)))

    # ---- ST5 --------------------------------------------------------------------------------------------------------
    now = 1_800_000_000.0
    q = {"bid": 99.99, "ask": 100.01, "ts": now - 2}
    base = {"mode": "PAPER_MANUAL", "positions": {}, "pending": {}, "entries_today": 0, "pnl_today": 0.0,
            "drawdown": 0.0, "emergency_stop": False, "quote": q}
    buy = {"symbol": "SPY", "side": "buy", "notional": 50.0}

    def why(order, **st_over):
        return R.check_entry(order, dict(base, **st_over), now=now)
    clean = why(buy)
    cases = {
        "OBSERVE mode": why(buy, mode="OBSERVE"),
        "long-only": why(dict(buy, side="sell")),
        "position limit": why(buy, positions={"SPY": 40.0}, pending={"SPY": 20.0}),
        "exposure limit": why(buy, positions={"AAPL": 100.0, "MSFT": 100.0}, pending={"NVDA": 60.0}),
        "entries already": why(buy, entries_today=5),
        "daily limit": why(buy, pnl_today=-10.0),
        "suspension": why(buy, drawdown=50.0),
        "emergency stop": why(buy, emergency_stop=True),
        "older than": why(buy, quote=dict(q, ts=now - 60)),
        "spread is": why(buy, quote={"bid": 99.0, "ask": 101.0, "ts": now}),
        "two-sided": why(buy, quote={"bid": None, "ask": 100.0, "ts": now}),
        "positive dollar": why(dict(buy, notional=0)),
        "unknown operating": why(buy, mode="LIVE"),
        # fail closed (the review: NaN compares False and let a $90 buy through every rule)
        "P/L is not a usable": why(buy, pnl_today=float("nan")),
        "drawdown is not a usable": why(buy, drawdown=float("nan")),
        "position data not usable": why(buy, positions={"SPY": float("nan"), "AAPL": 1e6}),
        "data not usable": why(buy, positions={"AAPL": -500.0, "MSFT": 250.0}),
        "entry count is not usable": why(buy, entries_today=float("nan")),
        "time is not usable": why(buy, quote=dict(q, ts=float("nan"))),
        "or its time": why(buy, quote=dict(q, ts=now * 1000)),
        "s or its": why(buy, quote=dict(q, ts=now + 3600)),
        "would pass the $100 position": why(dict(buy, symbol="spy", notional=90.0), positions={"SPY": 90.0}),
    }
    named = {k: (not v[0]) and any(k in r for r in v[1]) for k, v in cases.items()}
    ex_state = dict(base, held_qty={"SPY": 1.5}, emergency_stop=True)
    ex_ok = R.check_exit({"symbol": "SPY", "side": "sell", "qty": 1.5}, ex_state)
    ex_short = R.check_exit({"symbol": "SPY", "side": "sell", "qty": 2}, ex_state)
    ex_obs = R.check_exit({"symbol": "SPY", "side": "sell", "qty": 1}, dict(ex_state, mode="OBSERVE"))
    ex_pend = R.check_exit({"symbol": "SPY", "side": "sell", "qty": 1.5}, dict(ex_state, pending_sell_qty={"SPY": 1.5}))
    ex_nan = R.check_exit({"symbol": "SPY", "side": "sell", "qty": 1}, dict(ex_state, held_qty={"SPY": float("nan")}))
    ck("ST5 the risk manager refuses each rule by name -- OBSERVE, shorts, the $100 position and $300 exposure limits "
       "with pending orders counted, five entries a day, the $10 daily loss and $50 drawdown lockouts, the emergency "
       "stop, a stale, wide or one-sided quote, a zero size, an unknown mode -- and FAILS CLOSED on a NaN P/L, "
       "drawdown, position or entry count, a negative position, a NaN / millisecond / future quote time; symbols "
       "match in any case; a clean entry passes; an exit passes through a lockout, never in OBSERVE, never past what "
       "is held less open sells, never on a NaN holding",
       clean == (True, []) and all(named.values()) and ex_ok == (True, []) and not ex_short[0]
       and "short sale" in ex_short[1][0] and not ex_obs[0] and not ex_pend[0] and "short sale" in ex_pend[1][0]
       and not ex_nan[0] and "not usable" in ex_nan[1][0],
       str(([k for k, v in named.items() if not v], clean, ex_ok, ex_short, ex_obs, ex_pend, ex_nan)))

    # ---- ST6 --------------------------------------------------------------------------------------------------------
    tight = R.limits({"max_position": 50, "max_exposure": 1e9, "max_daily_loss": "x", "budget": -5, "nope": 1,
                      "max_entries_day": True, "max_drawdown": float("nan")})
    rsrc = open(os.path.join(_ROOT, "stocks_risk.py")).read()
    imports = [ln.strip() for ln in rsrc.splitlines() if ln.strip().startswith(("import ", "from "))]
    ck("ST6 overrides only tighten (a looser, malformed, negative, bool or NaN value and an unknown key are ignored); "
       "the risk manager imports nothing but the standard library's time and math -- no model, strategy or broker code",
       tight["max_position"] == 50 and tight["max_exposure"] == R.DEFAULTS["max_exposure"]
       and tight["max_daily_loss"] == R.DEFAULTS["max_daily_loss"] and tight["budget"] == R.DEFAULTS["budget"]
       and "nope" not in tight and tight["max_entries_day"] == R.DEFAULTS["max_entries_day"]
       and tight["max_drawdown"] == R.DEFAULTS["max_drawdown"] and sorted(imports) == ["import math", "import time"],
       str((tight, imports)))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
