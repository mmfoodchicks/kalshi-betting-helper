"""Shared plumbing for the UFC deep-dive scripts (research/ufc_dd_*.py).

A URL-keyed disk cache (sqlite, zlib bodies) placed under racing._get_json, so
the PRODUCTION functions (ufc_backtest.bouts / predict, ufc_data.fighter_rating)
run unmodified against a frozen copy of what ESPN answered. A refused or failed
URL (404 / 400) is cached as a failure too, so a re-run replays the same
answers; a throttle (429) or a network blink is never cached.

The cache lives OUTSIDE the repo (VIGIL_UFC_DD_CACHE, default
~/.cache/vigil_ufc_dd/http.sqlite): it is raw third-party data and is never
committed. Only the compact derived tables under research/data/ufc_dd/ are.

Generic User-Agent, no personal information, a global concurrency cap.
"""
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")

DATA = os.path.join(ROOT, "research", "data", "ufc_dd")
CACHE = os.environ.get("VIGIL_UFC_DD_CACHE") or os.path.join(
    os.path.expanduser("~"), ".cache", "vigil_ufc_dd", "http.sqlite")
UA = "research-client/1.0"
_sem = threading.Semaphore(int(os.environ.get("UFC_DD_CONC", "10")))
_lock = threading.Lock()
_db = None
stats = {"hit": 0, "miss": 0, "fail": 0}
OFFLINE = bool(os.environ.get("UFC_DD_OFFLINE"))


def _conn():
    global _db
    if _db is None:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        _db = sqlite3.connect(CACHE, check_same_thread=False, timeout=60)
        _db.execute("PRAGMA journal_mode=WAL")
        _db.execute("PRAGMA synchronous=OFF")      # a cache: a lost write is a refetch
        _db.execute("CREATE TABLE IF NOT EXISTS http (url TEXT PRIMARY KEY, ts REAL, ok INTEGER, body BLOB)")
        _db.commit()
    return _db


def _key(url):
    return url.replace("https://", "http://")


def get_json(url, timeout=20, headers=None, refresh=False):
    """Cached GET -> parsed JSON. Raises on a (cached) failure, as racing._get_json does."""
    k = _key(url)
    if not refresh:
        with _lock:
            row = _conn().execute("SELECT ok, body FROM http WHERE url=?", (k,)).fetchone()
        if row:
            stats["hit"] += 1
            if not row[0]:
                raise urllib.error.URLError("cached failure: " + (row[1] or b"").decode()[:80])
            return json.loads(zlib.decompress(row[1]).decode())
    if OFFLINE:
        raise urllib.error.URLError("offline and not cached: " + url)
    err = None
    with _sem:
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    raw = r.read()
                json.loads(raw.decode())
                with _lock:
                    _conn().execute("INSERT OR REPLACE INTO http VALUES (?,?,1,?)", (k, time.time(), zlib.compress(raw)))
                    _conn().commit()
                stats["miss"] += 1
                return json.loads(raw.decode())
            except urllib.error.HTTPError as e:
                err = f"HTTP {e.code}"
                if e.code in (404, 400):
                    break
                time.sleep(1.5 * (attempt + 1) * (3 if e.code == 429 else 1))
            except Exception as e:                       # network blink: retry
                err = type(e).__name__
                time.sleep(1.0 * (attempt + 1))
    stats["fail"] += 1
    if err in ("HTTP 404", "HTTP 400"):              # a real "no such thing": replay it. A throttle or a blink is retried next run.
        with _lock:
            _conn().execute("INSERT OR REPLACE INTO http VALUES (?,?,0,?)", (k, time.time(), err.encode()))
            _conn().commit()
    raise urllib.error.URLError(err or "failed")


def install():
    """Route the production ESPN reads through the cache. Returns (racing, ufc_data, ufc_backtest, ufc_sim)."""
    import racing
    racing._get_json = lambda url, timeout=12, headers=None: get_json(url, timeout=max(timeout, 20), headers=headers)
    import ufc_data
    import ufc_backtest
    import ufc_sim
    return racing, ufc_data, ufc_backtest, ufc_sim


def load(name):
    with open(os.path.join(DATA, name)) as f:
        return json.load(f)


def save(name, obj):
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, name), "w") as f:
        json.dump(obj, f, separators=(",", ":"), sort_keys=True)
        f.write("\n")
