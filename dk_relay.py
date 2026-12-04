"""DraftKings' api.draftkings.com answers the PC when it refuses the server (2026-11-28).

From 05:42 UTC that day every draftables read the server made came back HTTP 403 (FIELDCAP-dk, every 30
minutes), while the lobby on www.draftkings.com still answered it and both answered the PC and a session.
dk.players swallowed the refusal, so the tab's player picker and the sheet's pool load said "no DraftKings
slate posted for nfl right now" over a slate DraftKings was showing the owner, and a Build with picks could
not be queued (nfl_dfs.pick_resolve checks the picks against that pool).

The relay, demand-driven and narrow:
  * the server: a refused read of an ALLOWED url (dk._get) is recorded as wanted (`want`), and a copy the PC
    relayed no more than MAX_AGE_S ago is served in its place (`get`);
  * the PC's boards pass (pc_worker._task_dk_relay, every 5 minutes) asks for the wanted list, fetches each
    url ITSELF -- only urls matching _PATTERNS, whatever the list says -- and posts the JSON gzipped through
    the token door (/api/dk/relay);
  * the server checks the url against the same patterns, the body's size before and after inflating, and
    that it parses to an object, then keeps it gzipped on the shared disk (all workers read one copy).

A relayed copy is never newer than the moment the server received it (the file's mtime, the server's own
clock), so a reader that needs "as of before X" -- dfs_field_capture freezes each game 5 minutes before its
kickoff -- is never handed information from after its own read; it can be up to MAX_AGE_S older, which a
late status move inside that window would miss. Nothing here runs on the PC's side of dk._get (the PC reads
DraftKings directly; VIGIL_PC_WORKER turns the relay off there).
"""
import gzip
import hashlib
import json
import os
import re
import tempfile
import time
import zlib

import errlog

_DIR = os.path.join(os.environ.get("VIGIL_SIM_CACHE_DIR") or os.environ.get("DEEP_CACHE_DIR") or "/tmp",
                    "dkrelay")
# The only DraftKings reads the server makes off api.draftkings.com (dk._DRAFTABLES, dk._CONTEST), with
# numeric ids: the PC fetches nothing else, whatever the wanted list holds.
_PATTERNS = (re.compile(r"^https://api\.draftkings\.com/draftgroups/v1/draftgroups/\d{1,9}/draftables\?format=json$"),
             re.compile(r"^https://api\.draftkings\.com/contests/v1/contests/\d{1,12}\?format=json$"))
# A url refused in the last WANT_TTL_S is relayed every boards pass. Was 6 h: on 2026-11-30 draft group 157120,
# refused at 23:50 and not asked for again for 9.5 h, had dropped off the PC's list, so the owner's next read
# was refused outright and waited for the next pass. A slate once refused now stays fresh for two days
# (at most MAX_WANTED urls, re-fetched every REFRESH_S: a few DraftKings reads a minute from the PC).
WANT_TTL_S = 48 * 3600
MAX_AGE_S = 1800          # a relayed copy older than this is not served (statuses move before lock)
REFRESH_S = 240           # the PC re-fetches a wanted url whose copy is older than this (its pass is 300 s)
MAX_WANTED = 12           # urls handed to the PC per pass
MAX_BODY = 4 * 1024 ** 2  # gzipped upload (the 9-game main slate's draftables: 47 KB gzipped)
MAX_JSON = 24 * 1024 ** 2  # inflated (the same slate: 1.2 MB)
# While DraftKings is refusing the server (a real refusal inside WANT_TTL_S), the slates the lobby lists are
# asked for BEFORE their first read (dk.slates -> prewant). The relay was demand-driven only: the first read
# of every new draft group was refused outright and waited for the PC's next pass -- week 14's main slate cost
# dfs_field_capture its 2026-12-02 05:18 UTC pass (DK-refused and FIELDCAP-dk, draft group 157298), the Monday
# showdown the owner's first look (12-01 16:06, 157397). At most PRE_MAX a call; a real refusal always ranks
# above an advance request in the PC's list, and advance requests alone never keep the relay going.
PRE_MAX = 4


def allowed(url):
    return isinstance(url, str) and any(p.match(url) for p in _PATTERNS)


def enabled():
    """Off on the PC: it reads DraftKings directly and must never want from itself."""
    return not os.environ.get("VIGIL_PC_WORKER")


def _name(url):
    return hashlib.sha256(url.encode()).hexdigest()[:32]


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _copy_path(url):
    return os.path.join(_DIR, _name(url) + ".json.gz")


def _want_path(url):
    return os.path.join(_DIR, "want", _name(url) + ".json")


def want(url, now=None):
    """Record that the server could not read `url` itself (refreshes the request's time)."""
    if not (enabled() and allowed(url)):
        return False
    _write(_want_path(url), json.dumps({"url": url, "ts": time.time() if now is None else now}).encode())
    return True


def _read_want(url):
    try:
        with open(_want_path(url)) as fh:
            w = json.load(fh)
        return w if isinstance(w, dict) else None
    except (OSError, ValueError):
        return None


def prewant(urls, now=None):
    """Ask the PC for `urls` ahead of their first read. Only while a REAL refusal stands inside WANT_TTL_S (so
    this stops by itself once DraftKings answers the server again), at most PRE_MAX urls, and never over a
    real refusal's own record. Returns how many advance requests were written."""
    if not enabled():
        return 0
    now = time.time() if now is None else now
    if not any(not w["pre"] for w in wanted(now)):
        return 0
    n = 0
    for url in [u for u in urls if allowed(u)][:PRE_MAX]:
        cur = _read_want(url)
        if cur and not cur.get("pre") and now - float(cur.get("ts") or 0) <= WANT_TTL_S:
            continue
        _write(_want_path(url), json.dumps({"url": url, "ts": now, "pre": True}).encode())
        n += 1
    return n


def age(url, now=None):
    """Seconds since the PC's copy of `url` reached this server, or None."""
    try:
        return (time.time() if now is None else now) - os.path.getmtime(_copy_path(url))
    except OSError:
        return None


def get_aged(url, now=None):
    """(the PC's copy of `url`, seconds since THAT copy reached this server) when one arrived within
    MAX_AGE_S, else (None, None). The age is read off the very file the JSON came from (fstat on the open
    handle: a copy the PC replaces mid-read is another file), so a reader that stamps its record with the
    arrival -- dfs_field_capture's frozen rows -- never dates the data later than it arrived."""
    if not (enabled() and allowed(url)):
        return None, None
    now = time.time() if now is None else now
    try:
        with open(_copy_path(url), "rb") as fh:
            a = now - os.fstat(fh.fileno()).st_mtime
            if a > MAX_AGE_S or a < -60:
                return None, None
            d = json.loads(gzip.decompress(fh.read()).decode("utf-8"))
        return (d, max(0.0, a)) if isinstance(d, dict) else (None, None)
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError, EOFError, zlib.error) as e:
        errlog.note("DK-relay-read", e, path=_name(url))
        return None, None


def get(url, now=None):
    """The PC's copy of `url` when one arrived within MAX_AGE_S, else None."""
    return get_aged(url, now)[0]


def wanted(now=None):
    """The urls refused in the last WANT_TTL_S (and the advance requests, `pre`), each with its copy's age:
    real refusals first, then the most recent first; older requests are removed."""
    now = time.time() if now is None else now
    out = []
    d = os.path.join(_DIR, "want")
    try:
        names = os.listdir(d)
    except OSError:
        return []
    for nm in names:
        p = os.path.join(d, nm)
        try:
            with open(p) as fh:
                w = json.load(fh)
        except (OSError, ValueError):
            continue
        if not allowed(w.get("url")) or now - float(w.get("ts") or 0) > WANT_TTL_S:
            try:
                os.unlink(p)
            except OSError:
                pass
            continue
        out.append({"url": w["url"], "want_ts": float(w["ts"]), "relay_age": age(w["url"], now),
                    "pre": bool(w.get("pre"))})
    out.sort(key=lambda w: (w["pre"], -w["want_ts"]))
    return out[:MAX_WANTED]


def put(url, body, now=None):
    """Keep the PC's gzipped JSON for `url`. Returns (ok, why)."""
    if not allowed(url):
        return False, "url not allowed"
    if not body or len(body) > MAX_BODY:
        return False, "body size"
    try:
        z = zlib.decompressobj(16 + zlib.MAX_WBITS)
        raw = z.decompress(body, MAX_JSON + 1)
        if len(raw) > MAX_JSON or z.unconsumed_tail:
            return False, "inflated size"
        d = json.loads(raw.decode("utf-8"))
    except (zlib.error, ValueError, UnicodeDecodeError):
        return False, "not gzipped JSON"
    if not isinstance(d, dict):
        return False, "not an object"
    _write(_copy_path(url), body)
    if now is not None:
        os.utime(_copy_path(url), (now, now))
    return True, "ok"


def refused(url, window_s=900, now=None):
    """Whether THIS url was refused in the last `window_s` with no usable copy: the contest route's honest
    message (2026-12-04: the UFC picker said "DraftKings has no such contest (or it has closed)" for an open
    $300K Throwdown the owner was looking at, because DraftKings had refused the server's read)."""
    now = time.time() if now is None else now
    return any(w["url"] == url and not w["pre"] and now - w["want_ts"] <= window_s
               and (w["relay_age"] is None or w["relay_age"] > MAX_AGE_S) for w in wanted(now))


def refused_recently(window_s=900, now=None):
    """Whether the server was refused in the last `window_s` and holds no usable copy for that url: the
    route's honest message instead of "no slate posted"."""
    now = time.time() if now is None else now
    return any(not w["pre"] and now - w["want_ts"] <= window_s
               and (w["relay_age"] is None or w["relay_age"] > MAX_AGE_S) for w in wanted(now))
