"""Vigil Stocks: the Alpaca PAPER door, read-only (S0 of research/reports/stocks_plan.md, 2026-12-08).

The owner wants a stock-trading research system INSIDE Vigil. Its keys live in vigil-pc.cfg on his PC (the "alpaca"
block, gitignored) and nowhere else, so this module runs on the PC only: the Render server never holds them and never
calls Alpaca.

Three rules are built into this file rather than configured:
  1. PAPER ONLY. One trading host (paper-api.alpaca.markets) and the market-data host; anything else -- the live
     host, plain http, a look-alike, credentials or a port in the URL -- is refused before a socket opens, and a
     redirect is NEVER followed (urllib's default handler copies every header, the keys included, to wherever a 3xx
     points: an Opus review reproduced it on 2026-12-08). There is no live adapter and no switch for one.
  2. READ ONLY in this release. The door sends GET and nothing else, and only to an allowlisted set of paths. There
     is no order call here; S4 adds one, behind stocks_risk and the operating mode, with the owner's yes.
  3. THE KEYS NEVER LEAVE THE CONFIG. Every error text this module keeps or returns is redacted first, and the
     config's repr shows neither value.

`doctor()` is the guide's read-only connectivity check: what it finds is printed by `pc_worker.py --stocks-doctor`.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))

PAPER_URL = "https://paper-api.alpaca.markets"
DATA_URL = "https://data.alpaca.markets"
LIVE_HOST = "api.alpaca.markets"           # named so a guard can prove it is refused; never called
ALLOWED_HOSTS = frozenset({"paper-api.alpaca.markets", "data.alpaca.markets"})
OLLAMA_URL = "http://127.0.0.1:11434"      # the optional local model (doctor only); never sent a key

# The GET paths this release may read, per host. Anything else -- an order endpoint included -- is refused.
_READ_PATHS = {
    "paper-api.alpaca.markets": (r"/v2/account", r"/v2/clock", r"/v2/calendar", r"/v2/assets/[A-Z0-9][A-Z0-9.]{0,11}",
                                 r"/v2/positions", r"/v2/orders", r"/v2/account/activities"),
    "data.alpaca.markets": (r"/v2/stocks/[A-Z0-9][A-Z0-9.]{0,11}/(bars|trades/latest|quotes/latest|bars/latest)",
                            r"/v2/stocks/(bars|trades/latest|quotes/latest|bars/latest|snapshots)",
                            r"/v1beta1/news"),
}
TIMEOUT_S = 10.0


class Refused(Exception):
    """A request this door will not send (a non-paper host, a write, a path off the allowlist, no config)."""


class Keys:
    """The paper key pair. Its repr names neither value."""
    __slots__ = ("key_id", "secret")

    def __init__(self, key_id, secret):
        self.key_id, self.secret = key_id, secret

    def __repr__(self):
        return "Keys(<redacted>)"

    __str__ = __repr__


def config(cfg=None):
    """(Keys, None) from vigil-pc.cfg's "alpaca" block, or (None, why). With no `cfg` given it is read only inside the
    PC worker (VIGIL_PC_WORKER), never in a test run or on the server. A block that names any base URL other than
    the paper one is refused whole: there is no way to point this door at real money."""
    if cfg is None:
        if os.environ.get("VIGIL_PC_WORKER") != "1" or os.environ.get("VIGIL_NO_BG"):
            return None, "the Alpaca keys are read on the PC only"
        try:
            with open(os.path.join(_HERE, "vigil-pc.cfg")) as fh:
                cfg = (json.load(fh) or {}).get("alpaca")
        except (OSError, ValueError, AttributeError):
            return None, "vigil-pc.cfg could not be read"
    if not isinstance(cfg, dict):
        return None, 'no "alpaca" block in vigil-pc.cfg (see vigil-pc.cfg.example)'
    base = str(cfg.get("base_url") or PAPER_URL).rstrip("/")
    if base != PAPER_URL:
        return None, "the alpaca block names a base URL other than the paper one: refused (paper trading only)"
    kid, sec = str(cfg.get("key_id") or "").strip(), str(cfg.get("secret") or "").strip()
    if not kid or not sec or "PASTE" in kid.upper() or "PASTE" in sec.upper():
        return None, 'the alpaca block needs "key_id" and "secret" (the PAPER pair from Alpaca\'s dashboard)'
    return Keys(kid, sec), None


def redact(text, keys):
    """`text` with both key values (and any long run of key-like characters) replaced."""
    s = str(text)
    if keys is not None:
        for v in (keys.key_id, keys.secret):
            if v:
                s = s.replace(v, "<redacted>")
    return re.sub(r"[A-Za-z0-9/+]{32,}", "<redacted>", s)


def check_url(url):
    """The parsed URL, or Refused: https, an allowed host, no credentials, no port, an allowlisted path."""
    try:
        p = urllib.parse.urlsplit(url)
        host = (p.hostname or "").lower()
    except ValueError:
        raise Refused("a malformed URL") from None
    if p.scheme != "https":
        raise Refused("https only")
    try:
        port = p.port
    except ValueError:
        raise Refused("a malformed port in the URL") from None
    if "@" in p.netloc or port is not None:          # any user or secret in a URL needs an "@"
        raise Refused("no credentials or port in the URL")
    if host not in ALLOWED_HOSTS:
        raise Refused(f"host {host or '?'} is not the paper or data host (paper trading only)")
    if not any(re.fullmatch(rx, p.path) for rx in _READ_PATHS[host]):
        raise Refused(f"path {p.path} is not on the read-only allowlist")
    return p


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A 3xx comes back as its own status (an HTTPError), never followed with the keys."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _fetch(url, headers, timeout):
    """One GET; (status, body bytes). Separate so the guards can stand in for the network."""
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def get(keys, url, params=None, fetch=None, timeout=TIMEOUT_S):
    """GET an allowlisted Alpaca URL with the paper keys: (status, parsed JSON or None, error text or None). The
    error text is redacted. Raises Refused for anything this door will not send."""
    if keys is None:
        raise Refused("no paper keys")
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    check_url(url)
    headers = {"APCA-API-KEY-ID": keys.key_id, "APCA-API-SECRET-KEY": keys.secret, "Accept": "application/json"}
    try:
        status, body = (fetch or _fetch)(url, headers, timeout)
    except Exception as e:                   # a network failure is an answer here, never a crash
        return None, None, redact(f"{type(e).__name__}: {e}", keys)
    try:
        data = json.loads(body.decode("utf-8")) if body else None
    except (ValueError, UnicodeDecodeError):
        data = None
    if status != 200:
        msg = data.get("message") if isinstance(data, dict) else (body[:200] if body else b"")
        return status, data, redact(f"HTTP {status}: {msg}", keys)
    return status, data, None


def _mt(iso):
    """Alpaca's clock times (RFC 3339 with an offset) in Mountain time, for the owner."""
    try:
        import datetime
        from zoneinfo import ZoneInfo
        d = datetime.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(ZoneInfo("America/Denver"))
        # built by hand: strftime's %-d / %-I are glibc's and raise on Windows, where this runs
        return f"{d:%a %b} {d.day} {d.hour % 12 or 12}:{d:%M} {'AM' if d.hour < 12 else 'PM'} MT"
    except (ValueError, TypeError):
        return str(iso)


def _money(v):
    try:
        return f"${float(v):,.2f}"
    except (TypeError, ValueError):
        return "unreadable"


def doctor(cfg=None, fetch=None, ollama_fetch=None):
    """The read-only checks, as [(check, "PASS" | "FAIL" | "SKIP" | "NOTE", detail)]. Places nothing: every request
    is a GET through `get` (or the local Ollama tags list), and no key value appears in any detail."""
    out = []
    keys, why = config(cfg)
    if keys is None:
        out.append(("paper keys", "FAIL", why))
        return out
    out.append(("paper keys", "PASS", "found in vigil-pc.cfg (not shown); paper endpoint only"))
    st, acct, err = get(keys, PAPER_URL + "/v2/account", fetch=fetch)
    if err or not isinstance(acct, dict):
        out.append(("paper account", "FAIL", (err or "no account answer")
                    + (" -- check the key pair is the PAPER one" if st in (401, 403) else "")))
        return out
    blocked = [k for k in ("trading_blocked", "account_blocked", "transfers_blocked") if acct.get(k)]
    out.append(("paper account", "FAIL" if blocked or acct.get("status") != "ACTIVE" else "PASS",
                f"status {acct.get('status')}, paper cash {_money(acct.get('cash'))}"
                + (f"; blocked: {', '.join(blocked)}" if blocked else "")))
    st, clk, err = get(keys, PAPER_URL + "/v2/clock", fetch=fetch)
    if err or not isinstance(clk, dict):
        out.append(("market clock", "FAIL", err or "no clock answer"))
    else:
        out.append(("market clock", "PASS", ("open now" if clk.get("is_open") else "closed now")
                    + f"; next open {_mt(clk.get('next_open'))}, next close {_mt(clk.get('next_close'))}"))
    st, bar, err = get(keys, DATA_URL + "/v2/stocks/SPY/bars/latest", {"feed": "iex"}, fetch=fetch)
    out.append(("market data (IEX)", "FAIL" if err else "PASS",
                err or f"SPY latest bar at {_mt((bar.get('bar') or {}).get('t') if isinstance(bar, dict) else None)}"))
    st, _sip, err = get(keys, DATA_URL + "/v2/stocks/SPY/bars/latest", {"feed": "sip"}, fetch=fetch)
    # the full consolidated feed is a paid plan's: a refusal here is the free plan working as sold, not a failure
    out.append(("full SIP feed", "PASS" if not err else "NOTE",
                "entitled" if not err else "not entitled on this plan (IEX only: its quotes are not the national best)"))
    try:
        st, body = (ollama_fetch or _fetch)(OLLAMA_URL + "/api/tags", {"Accept": "application/json"}, 2.0)
        names = [m.get("name") for m in (json.loads(body.decode("utf-8")) or {}).get("models") or []] if st == 200 else []
        out.append(("local model (Ollama, optional)", "PASS" if names else "SKIP",
                    ", ".join(n for n in names if n)[:120] if names else "not running (only the news reader and the assistant need it)"))
    except Exception as e:
        out.append(("local model (Ollama, optional)", "SKIP", f"not running ({type(e).__name__})"))
    out.append(("orders", "NOTE", "this release cannot place an order (read-only; paper only)"))
    return out


def print_doctor(rows):
    """The doctor's lines on the PC's console; True when nothing failed."""
    for name, status, detail in rows:
        print(f"[stocks] {status:<4} {name}: {detail}")
    ok = not any(s == "FAIL" for _n, s, _d in rows)
    print(f"[stocks] {'all checks passed' if ok else 'a check failed (above)'} at {time.strftime('%H:%M:%S')}")
    return ok
