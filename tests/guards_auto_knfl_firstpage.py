"""Guards for the football Kalshi indexes when a series' FIRST page fails (2026-12-02).

kalshi_nfl._fetch never returned part of a series -- but a series whose first page failed (429 after every
retry) came back EMPTY, and _build went on: an index with every moneyline and no spread at all (or no
receiving-yards rung) was published as whole to every worker for its 120 s, the legs read as unpriced. The
ledger for 2026-10-22..28 holds 17 pages that failed for good and only 5 failed builds: the other 12 were first
pages. Now any page that fails for good fails the build and index() keeps the last good index.

    python3 tests/guards_auto_knfl_firstpage.py      # exits 1 on any failed check
"""
import os
import sys

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_ML = [{"ticker": "KXNFLGAME-26DEC06ATLPIT-PIT", "event_ticker": "KXNFLGAME-26DEC06ATLPIT",
        "yes_ask_dollars": "0.60", "no_ask_dollars": "0.42", "close_time": "2026-12-08T17:00:00Z"},
       {"ticker": "KXNFLGAME-26DEC06ATLPIT-ATL", "event_ticker": "KXNFLGAME-26DEC06ATLPIT",
        "yes_ask_dollars": "0.42", "no_ask_dollars": "0.60", "close_time": "2026-12-08T17:00:00Z"}]


def run(ck):
    import boardshare
    import errlog
    import kalshi
    import kalshi_cfb as C
    import kalshi_nfl as K

    notes, puts, calls = [], [], []
    state = {"fail": None, "mode": 429}

    def get(url, timeout=None):
        series = url.split("series_ticker=")[1].split("&")[0]
        calls.append(series)
        if series == state["fail"]:
            raise RuntimeError(f"HTTP Error {state['mode']}")
        if series in (K._ML_SERIES, C._ML_SERIES):
            return {"markets": [dict(m) for m in _ML], "cursor": None}
        return {"markets": [], "cursor": None}           # a series that ANSWERS with nothing listed

    saved = (kalshi._get_json, K._RETRY_WAITS, errlog.note, boardshare.put, boardshare.get,
             dict(K._cache), dict(C._cache), dict(K._extra_cache))
    try:
        kalshi._get_json = get
        K._RETRY_WAITS = (0.0, 0.0)
        errlog.note = lambda code, *a, **kw: notes.append(code)
        boardshare.put = lambda name, val, *a, **kw: puts.append(name)
        boardshare.get = lambda name, max_age, *a, **kw: (None, None)

        # 1) every series answers: the moneylines make an index, the empty series are simply empty
        idx_ok = K._build()
        ck("KF1 a series whose first page ANSWERS with no markets is an empty series (a prop series Kalshi has not "
           "listed yet): the build stands on the series that are listed",
           list(idx_ok) == ["26DEC06ATLPIT"] and idx_ok["26DEC06ATLPIT"]["ml"] == {"PIT": 60, "ATL": 42}
           and notes == [], f"{idx_ok} {notes}")

        # 2) the spread series' first page fails for good
        state["fail"] = K._SPREAD_SERIES
        del calls[:]
        try:
            K._fetch(K._SPREAD_SERIES)
            got = "returned"
        except RuntimeError as e:
            got = str(e)
        ck("KF2 a series whose FIRST page fails after every retry raises -- it used to come back as an empty series",
           "page 1 failed after 0 markets" in got and calls == [K._SPREAD_SERIES] * 3
           and "KNFL-markets-fetch" in notes, f"{got} {calls} {notes}")
        try:
            K._build()
            built = "built"
        except RuntimeError:
            built = "raised"
        ck("KF3 the NFL build fails with it: an index holding every moneyline and NO spread is never handed back as "
           "the whole index (12 of the 17 dead pages of 2026-10-22..28 were first pages, none failed its build)",
           built == "raised")

        # 3) index(): the last good index stays, nothing is published, the failure is ledgered
        good = {"26NOV29LASTGOOD": {"pair": frozenset({"A", "B"})}}
        K._cache.update(data=good, ts=0.0)
        del notes[:], puts[:]
        out = K.index()
        ck("KF4 index() keeps the last good index over a build that lost a series' first page, publishes nothing to "
           "the other workers, and ledgers KNFL-index-build",
           out is good and puts == [] and "KNFL-index-build" in notes, f"{list(out)} {puts} {notes}")
        state["fail"] = None
        K._cache.update(ts=0.0)
        out2 = K.index()
        ck("KF5 the next build, with every page answered, replaces it and is published",
           list(out2) == ["26DEC06ATLPIT"] and puts == ["kalshi_nfl_idx"], f"{list(out2)} {puts}")

        # 4) the extras (the Matchups board's own series) leave a failed series out whole and say so
        first_extra = next(iter(K.EXTRA_PROP_SERIES))
        state["fail"] = first_extra
        K._extra_cache.update(ts=0.0, data=None)
        del notes[:]
        ex = K.extra_props()
        ck("KF6 the extra prop series ledger a first-page failure per series (KNFL-extra), never silently",
           ex == {} and "KNFL-extra" in notes and "KNFL-markets-fetch" in notes, f"{ex} {notes}")

        # 4b) a series Kalshi refuses outright (a 4xx that is not a throttle) is left out, never a failed build
        import urllib.error
        state["fail"] = None
        real_get = kalshi._get_json

        def gone(url, timeout=None):
            if K._TOTAL_SERIES in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
            return real_get(url)
        kalshi._get_json = gone
        del notes[:]
        try:
            idx_gone = K._build()
        except RuntimeError as e:
            idx_gone = str(e)
        finally:
            kalshi._get_json = real_get
        ck("KF6b a first page Kalshi answers 404/400 (a series it does not serve; no retry changes that) leaves "
           "that series out, ledgered, and the build stands -- a permanent refusal must not pin the last good "
           "index forever; a 429 or a 5xx is the failure above",
           isinstance(idx_gone, dict) and list(idx_gone) == ["26DEC06ATLPIT"] and "KNFL-markets-fetch" in notes,
           f"{idx_gone} {notes}")

        # 5) college reads the same walk
        state["fail"] = C._SPREAD_SERIES
        C._cache.update(data=good, ts=0.0)
        del notes[:], puts[:]
        outc = C.index()
        ck("KF7 the college index (the same walk) keeps its last good index too when a series' first page fails",
           outc is good and puts == [] and "KCFB-index-build" in notes, f"{list(outc)} {puts} {notes}")
    finally:
        (kalshi._get_json, K._RETRY_WAITS, errlog.note, boardshare.put, boardshare.get) = saved[:5]
        K._cache.clear()
        K._cache.update(saved[5])
        C._cache.clear()
        C._cache.update(saved[6])
        K._extra_cache.clear()
        K._extra_cache.update(saved[7])

    src = open(os.path.join(_ROOT, "kalshi_nfl.py")).read()
    body = src[src.index("def _fetch(series"):src.index("def _quote(")]
    ck("KF8 the walk has one way out of a dead page (raise), the retry pauses are the measured ones, and no pause "
       "was added between pages (a build runs where a request waits for it)",
       body.count("raise RuntimeError") == 1 and "if out:" not in body and body.count("break\n") == 3 and K._RETRY_WAITS == (1.5, 4.0)
       and body.count("time.sleep(") == 1, "")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
