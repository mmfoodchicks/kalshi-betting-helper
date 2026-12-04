"""Live Kalshi NFL game-market prices for the weekly slate (kalshi_mlb's twin).

Kalshi lists NFL moneylines under KXNFLGAME with the same suffix convention as
MLB (KXNFLGAME-26AUG15DALSEA-SEA). The spread and total series NOW EXIST and are
parsed here -- this file used to carry a probe stub for them ("schema unknown
until they exist") that never did anything, so every spread and total leg the
engine built went unpriced:

    KXNFLSPREAD-26AUG06CARARI-ARI10   "Arizona wins by over 9.5 points?"
    KXNFLTOTAL-26AUG06CARARI-34       "Will there be over 33.5 points scored?"

Both follow the MLB convention: the trailing integer N means "N-0.5", i.e. the
spread market is "wins by N+" and the total is "N+ points". Kalshi books a deep
ladder per game (24 spread markets and 19 totals on the Hall of Fame game), which
is what lets a combo walk to the line that lands in a confidence band.

PLAYER PROPS EXIST IN THE PRESEASON, which is the opposite of what you would
guess and is the single most useful thing on this board:

    KXNFLPASSYDS-26AUG06CARARI-ARICBECKQB-150   "Carson Beck: 150+ passing yards"
    KXNFLRSHYDS-26AUG06CARARI-ARIJLOVE4-25      "Jeremiyah Love: 25+ rushing yards"
    KXNFLTD-26AUG06CARARI-CARTETIENNE23-1       "Trevor Etienne: 1+ touchdowns"

Note WHO those are: a rookie quarterback, a rookie running back, and a
fourth-string back. Kalshi books the players who will actually be on the field in
an exhibition, not the stars -- which is the preseason usage inversion showing up
in the market's own choice of what to list, and it means the market's player list
is a better "who is playing" signal than any depth chart.

The player leg is parsed off the TITLE and `floor_strike` rather than the ticker.
The middle segment is an opaque code (CARKPICKETT12, ARICBECKQB) with no stable
shape to match on, while "Carson Beck: 150+ passing yards" and floor_strike=149.5
are exactly the name and the line.

Games are matched by the PAIR of team abbreviations in the event suffix AND the
date the suffix leads with (Kalshi's Eastern game date, 26NOV29). This said "so
no date math is needed" until 2026-12-04: a pair is not a game, because division
rivals meet twice. The week-11 board, rebuilt 2026-11-19 after the 11-15 meeting
of the two clubs had been played and had settled out of the index, found the
11-29 TEN @ JAX rematch by its pair and logged the first meeting's simulation
(home field reversed) to predlog under KXNFLGAME-26NOV29TENJAC -- write-once,
so it stuck. A lookup with no date, or a date with no listed event, is unpriced:
None, never a guess. All lookups degrade gracefully to None.
"""
import datetime
import re
import time
import unicodedata

import kalshi
import errlog

_ML_SERIES = "KXNFLGAME"
_SPREAD_SERIES = "KXNFLSPREAD"
_TOTAL_SERIES = "KXNFLTOTAL"

# Kalshi player-prop series -> the stat key the game engine simulates.
_PROP_SERIES = {"KXNFLPASSYDS": "pass_yd", "KXNFLRSHYDS": "rush_yd",
                "KXNFLRECYDS": "rec_yd", "KXNFLREC": "rec", "KXNFLTD": "td"}
PROP_LABEL = {"pass_yd": "pass yds", "rush_yd": "rush yds",
              "rec_yd": "rec yds", "rec": "receptions", "td": "TD"}

_TTL = 120
_cache = {"ts": 0.0, "data": None}

# Kalshi <-> app abbreviation canon.
_CANON = {"WAS": "WSH", "JAC": "JAX", "LA": "LAR"}


def _canon(ab):
    return _CANON.get((ab or "").upper(), (ab or "").upper())


def _norm(name):
    """Player match key -- same normalization nfl_adp uses, so a Kalshi title and
    a Sleeper roster name land on the same string."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", " ", s.lower())
    s = re.sub(r"[^a-z ]", " ", s)
    return " ".join(s.split())


# Pages of 200 a series may run to before the walk stops. This was FOUR --
# 800 markets -- and a regular-season week is bigger than that: measured on
# the 2026 week-1 board (16 games), KXNFLRECYDS listed 956 open markets and
# KXNFLREC 824, so the last 156 receiving-yard rungs and 24 reception rungs
# were never fetched. Kalshi pages in listing order, and the tail was the
# THURSDAY game (NE@SEA: 75 rec-yard rungs, 24 reception rungs) plus most of
# SF@LAR -- the games nearest kickoff, with the deepest books, silently
# unpriced. Fifteen pages is 3,000 markets, about three weeks of the widest
# series; a walk that still has a cursor at the end is logged, not ignored.
_MAX_PAGES = 15
# A page that fails is asked for again after these pauses. Kalshi answers a
# burst with 429, and a failed page used to END the walk with the pages
# already read -- returned as if it were the whole series. On 2026-10-17 the
# college index was rebuilt from 400 of 552 moneyline markets (one 429 on
# page 3). Kalshi pages the newest listings first, so the 76 games cut were
# that weekend's own -- the partial index held two games dated the 17th and
# the next two weeks in full -- and every board, maker and quick pick read
# them as unpriced for the index's lifetime. A page that still fails now fails the BUILD, and
# index() keeps the last good one (it already did for an empty build).
#
# The FIRST page too (2026-12-02). It used to end the walk as an empty series, "the empty walk index()
# already handles" -- true only of the moneylines (no pair, no index). A spread, total or prop series whose
# first page failed was simply left out, and the index was published as whole: every spread, or every
# receiving-yards rung, unpriced on every worker for the index's lifetime. The ledger, 10-22 to 10-28: 17
# pages failed for good (15 x 429, 2 x 503) and only 5 of them failed a build -- the other 12 were first
# pages, an index missing a series twice a day. A first page that ANSWERS with no markets is still an empty
# series (a prop series Kalshi has not listed yet); kalshi_nba_props._fetch has always raised on both.
# One exception: a first page Kalshi refuses with a 4xx other than 429 is a series it will not serve at all.
#
# Why no pause between pages: a page is only given up after kalshi._get_json's three tries (Retry-After
# honoured) inside each of this loop's three, nine requests over ten seconds or more. A 429 that outlasts
# that is the address's whole budget being spent elsewhere (the same days' KAL-candles and MXR-grade-fetch
# 429s), not this walk's burst, and a build runs where a request waits for it. Since 11-08 the ledger holds
# one failed build a week; the cost of one is an index two minutes older.
_RETRY_WAITS = (1.5, 4.0)


def _fetch(series, max_pages=_MAX_PAGES):
    out, cursor = [], None
    for page in range(max_pages):
        url = f"{kalshi.BASE}/markets?series_ticker={series}&status=open&limit=200"
        if cursor:
            url += f"&cursor={cursor}"
        d, err = None, None
        for wait in (0.0,) + tuple(_RETRY_WAITS):
            if wait:
                time.sleep(wait)
            try:
                d = kalshi._get_json(url)
                break
            except Exception as _e:
                err = _e
        if d is None:
            errlog.note("KNFL-markets-fetch", err)
            code = getattr(err, "code", None)
            if not out and isinstance(code, int) and 400 <= code < 500 and code != 429:
                # Kalshi itself says the series cannot be read as asked (not a throttle, not an outage): no
                # retry will change it, and failing every build over it would pin the last good index for
                # as long as it lasts. The series is left out, ledgered above, as before 2026-12-02.
                break
            raise RuntimeError(f"{series}: page {page + 1} failed after {len(out)} markets "
                               "-- a partial series is not an index")
        out.extend(d.get("markets") or [])
        cursor = d.get("cursor")
        if not cursor:
            break
    else:
        errlog.note("KNFL-markets-truncated",
                    msg=f"{series}: {len(out)} markets over {max_pages} pages "
                        "and the cursor is still open")
    return out


def _quote(c):
    """A quote at or beyond the bounds is Kalshi's "no offer" sentinel, not a
    price -- a contract costing 100c to win 100c is not a bet."""
    return c if (c is not None and 0 < c < 100) else None


def _f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _q(m, side):
    """Full quote for one side: ask, bid, mid, spread and depth -- the shape
    combo_engine.tradeable() and blend_prob() expect.

    Without this the NFL board had no depth feed at all, so every leg came back
    untradeable and was charged at FAIR value: a whole slate of live Kalshi asks
    reported priced_frac 0.0 and EV 0, and the objective had nothing to rank on.

    Kalshi does not publish `no_ask_size_fp` on any market in either sport, so
    the NO side's depth is read off the YES BID -- buying NO at the ask lifts the
    same resting orders as selling YES at the bid, so it is the same size, not a
    missing one."""
    ask = kalshi._cents(m.get(f"{side}_ask_dollars"))
    bid = kalshi._cents(m.get(f"{side}_bid_dollars"))
    if ask is None or not (0 < ask < 100):
        return None
    if bid is None or not (0 <= bid <= 100) or bid > ask:
        bid = None
    size = m.get(f"{side}_ask_size_fp")
    if size is None and side == "no":
        size = m.get("yes_bid_size_fp")
    return {"ask": ask, "bid": bid,
            "mid": ((bid + ask) / 2.0) if bid is not None else ask,
            "spread": (ask - bid) if bid is not None else None,
            "size": _f(size), "vol": _f(m.get("volume_fp")),
            "oi": _f(m.get("open_interest_fp"))}


_SPREAD_RE = re.compile(r"^KXNFLSPREAD-([0-9A-Z]+)-([A-Z]+?)(\d+)$")
_TOTAL_RE = re.compile(r"^KXNFLTOTAL-([0-9A-Z]+)-(\d+)$")


def _add_props(ent, markets, stat):
    """File one player-prop series' markets under their events (`ent(suffix)`
    gives the event's entry): yes / no asks, full quotes, ticker and close, the
    display name. Shared by the index and extra_props, so the Matchups board's
    extra series read exactly as the index's."""
    for m in markets:
        suffix = (m.get("event_ticker") or "").split("-", 1)[-1]
        title = m.get("title") or ""
        if not suffix or ":" not in title:
            continue
        name = title.split(":", 1)[0].strip()
        line = m.get("floor_strike")
        if not name or line is None:
            continue
        # "ATL Falcons D/ST: 1+ touchdowns" is a TEAM market in a player
        # series. It parsed as a player called "atl falcons d st" -- never
        # matched a roster, so harmless to the sim, but it sat in every
        # game's player index and name map as if it were a person.
        if "D/ST" in name.upper():
            continue
        e = ent(suffix)
        key = (stat, _norm(name), float(line))
        e["players"][key] = _quote(kalshi._cents(m.get("yes_ask_dollars")))
        e["no"]["players"][key] = _quote(kalshi._cents(m.get("no_ask_dollars")))
        e["q"][("prop",) + key + (False,)] = _q(m, "yes")
        e["q"][("prop",) + key + (True,)] = _q(m, "no")
        e["tick"][("prop",) + key] = (m.get("ticker"),
                                      kalshi._parse_time(m.get("close_time")))
        e["names"][_norm(name)] = name       # display name, as Kalshi writes it


# The player series only the Matchups board prices (the rushing model's markets:
# research/reports/rush_data_sources.md section 9). Kept OUT of index(): that
# index feeds the combo maker and the props recorder through _PROP_SERIES, and
# three more series on its every-120 s rebuild would cost each of them markets
# none reads. The board reads them in its niced build child, once a build.
EXTRA_PROP_SERIES = {"KXNFLRSHATT": "rush_att", "KXNFLRRYDS": "rush_rec_yd", "KXNFLLONGRSH": "long_rush"}
_extra_cache = {"ts": 0.0, "data": None}


def extra_props():
    """{suffix: {"players", "no", "q", "tick", "names"}} for EXTRA_PROP_SERIES,
    in index()'s shape, cached _TTL. A series whose pages fail is left out whole
    (ledgered KNFL-extra) -- never part of a series, the index's own rule."""
    now = time.time()
    if _extra_cache["data"] is not None and now - _extra_cache["ts"] < _TTL:
        return _extra_cache["data"]
    idx = {}

    def ent(suffix):
        return idx.setdefault(suffix, {"players": {}, "names": {}, "q": {}, "tick": {}, "no": {"players": {}}})

    for series, stat in EXTRA_PROP_SERIES.items():
        try:
            markets = _fetch(series)
        except Exception as e:
            errlog.note("KNFL-extra", e, path=series)
            continue
        _add_props(ent, markets, stat)
    _extra_cache.update(ts=now, data=idx)
    return idx


def _build():
    """{suffix: {ml, spread, total, ticker, close, no}} for every open NFL game.

    Keyed by the event suffix (26AUG06CARARI) rather than by team pair, because
    the spread and total series carry no team pair of their own -- and a suffix
    is what a leg's kref is resolved against anyway. `pair` is what
    match_suffix reads beside the suffix's own date (a pair alone is not a game)."""
    idx = {}

    def ent(suffix):
        # "q" holds the FULL quote for every leg key, keyed exactly as _qkey
        # resolves them. The flat ml/spread/total maps stay as they are because
        # the board UI and game_prices read cents off them directly.
        # "tick" maps a leg's base key (its q key minus the yes/no flag) to
        # (ticker, close) so a parlay's legs can be LOGGED and GRADED; both
        # sides of a market share one ticker, exactly as in kalshi_mlb.
        return idx.setdefault(suffix, {"ml": {}, "spread": {}, "total": {},
                                       "ticker": {}, "close": None, "q": {},
                                       "tick": {},
                                       "players": {}, "names": {},
                                       "no": {"ml": {}, "spread": {},
                                              "players": {}}})

    for m in _fetch(_ML_SERIES):
        tk = m.get("ticker") or ""
        suffix = (m.get("event_ticker") or "").split("-", 1)[-1]
        if not suffix:
            continue
        team = _canon(tk.rsplit("-", 1)[-1])
        e = ent(suffix)
        e["ml"][team] = _quote(kalshi._cents(m.get("yes_ask_dollars")))
        e["no"]["ml"][team] = _quote(kalshi._cents(m.get("no_ask_dollars")))
        e["q"][("ml", team, False)] = _q(m, "yes")
        e["q"][("ml", team, True)] = _q(m, "no")
        e["ticker"][team] = tk
        e["close"] = kalshi._parse_time(m.get("close_time")) or e["close"]
        e["tick"][("ml", team)] = (tk, kalshi._parse_time(m.get("close_time")))

    for m in _fetch(_SPREAD_SERIES):
        mt = _SPREAD_RE.match(m.get("ticker") or "")
        if not mt:
            continue
        suffix, team, by = mt.group(1), _canon(mt.group(2)), int(mt.group(3))
        e = ent(suffix)
        e["spread"][(team, by)] = _quote(kalshi._cents(m.get("yes_ask_dollars")))
        e["no"]["spread"][(team, by)] = _quote(kalshi._cents(m.get("no_ask_dollars")))
        e["q"][("spread", team, by, False)] = _q(m, "yes")
        e["q"][("spread", team, by, True)] = _q(m, "no")
        e["tick"][("spread", team, by)] = (m.get("ticker"),
                                           kalshi._parse_time(m.get("close_time")))

    for m in _fetch(_TOTAL_SERIES):
        mt = _TOTAL_RE.match(m.get("ticker") or "")
        if not mt:
            continue
        suffix, n = mt.group(1), int(mt.group(2))
        e = ent(suffix)
        # One market, two sides: YES is the over, NO is the under.
        e["total"][n] = {"over": _quote(kalshi._cents(m.get("yes_ask_dollars"))),
                         "under": _quote(kalshi._cents(m.get("no_ask_dollars")))}
        e["q"][("total", n, True)] = _q(m, "yes")
        e["q"][("total", n, False)] = _q(m, "no")
        e["tick"][("total", n)] = (m.get("ticker"),
                                   kalshi._parse_time(m.get("close_time")))

    for series, stat in _PROP_SERIES.items():
        _add_props(ent, _fetch(series), stat)

    for suffix, e in idx.items():
        if len(e["ml"]) >= 2:
            e["pair"] = frozenset(e["ml"].keys())
    return {k: v for k, v in idx.items() if v.get("pair")}


def price_leg(idx, suffix, kref):
    """Live Kalshi ask (cents) for one NFL leg, or None. Mirrors kalshi_mlb so a
    candidate built by nfl_game_sim prices through the same combo engine."""
    if not suffix or not kref:
        return None
    g = idx.get(suffix)
    if not g:
        return None
    t, no = kref.get("t"), bool(kref.get("no"))
    src = g.get("no") if no else g
    if t == "ml":
        return _quote((src.get("ml") or {}).get(kref.get("team")))
    if t == "spread":
        return _quote((src.get("spread") or {}).get(
            (_canon(kref.get("team")), kref.get("by"))))
    if t == "total":
        tot = (g.get("total") or {}).get(kref.get("n"))
        over = bool(kref.get("over")) != no
        return _quote(tot.get("over" if over else "under")) if tot else None
    if t == "prop":
        return _quote((src.get("players") or {}).get(
            (kref.get("stat"), _norm(kref.get("player")), kref.get("line"))))
    return None


def _qkey(kref):
    """The `q` index key for a leg, or None if the leg has no structured key."""
    if not kref:
        return None
    t, no = kref.get("t"), bool(kref.get("no"))
    if t == "ml":
        return ("ml", _canon(kref.get("team")), no)
    if t == "spread":
        return ("spread", _canon(kref.get("team")), kref.get("by"), no)
    if t == "total":
        # Over and Under are the two sides of one market, so a NO on Over is an
        # Under and resolves to that side's own quote.
        return ("total", kref.get("n"), bool(kref.get("over")) != no)
    if t == "prop":
        return ("prop", kref.get("stat"), _norm(kref.get("player")),
                kref.get("line"), no)
    return None


def ticker_leg(idx, suffix, kref):
    """(kalshi ticker, close_time epoch) for one leg's market, or (None, None).
    Both sides share one ticker, so the yes/no flag is ignored -- the slip
    ledger records which side was bought. Mirrors kalshi_mlb.ticker_leg."""
    if not suffix or not kref:
        return None, None
    g = idx.get(suffix)
    key = _qkey(kref)
    if not g or not key:
        return None, None
    base = key[:-1]
    if kref.get("t") == "total":
        base = ("total", kref.get("n"))
    got = (g.get("tick") or {}).get(base)
    return got if got else (None, None)


def quote_leg(idx, suffix, kref):
    """Full quote dict for one leg (ask/bid/mid/spread/size/vol/oi), or None.

    price_leg answers "what does this cost"; this answers "what does the market
    think, and how much is that opinion worth" -- which is what the combo engine
    needs to tell a real edge from a quote nobody is trading."""
    if not suffix or not kref:
        return None
    g = idx.get(suffix)
    key = _qkey(kref)
    if not g or not key:
        return None
    return (g.get("q") or {}).get(key)


def ladders(suffix):
    """{'spread': {team: [by, ...]}, 'total': [n, ...]} actually booked for a
    game, so the engine offers the lines Kalshi trades rather than inventing
    them."""
    g = index().get(suffix) or {}
    sp = {}
    for (team, by) in (g.get("spread") or {}):
        sp.setdefault(team, []).append(by)
    for v in sp.values():
        v.sort()
    return {"spread": sp, "total": sorted(g.get("total") or {}),
            "props": prop_ladders(suffix)}


# A listed market is not a quoted one. Kalshi opens a prop the moment the game is
# announced, and until someone trades it the book sits at 5c/92c with no volume:
#
#     Haynes King: 100+ passing yards   bid 0.05  ask 0.92  vol 0  oi 0
#     Haynes King:  50+ passing yards   bid 0.05  ask 0.92  vol 0  oi 0
#
# Both rungs de-vig to 0.49, so an empty book claims Carolina's third-string
# quarterback is a coin flip to throw for a hundred yards AND the same coin flip
# at fifty -- a shape no distribution can have. That number is worse than no
# number, because prop_ladders feeds the MODEL and not just the pricing, so these
# are dropped here rather than downstream.
_MAX_PROP_SPREAD = 20.0    # cents between bid and ask before a book is an opinion


def believable(q, max_spread=_MAX_PROP_SPREAD):
    """Is this quote an opinion, or just a listing?

    The same trap that empties a prop ladder empties a TEAM ladder, and it bites
    harder there. Kalshi lists a game's spread and total series weeks out and
    they sit untouched until the game is close:

        26SEP13DALNYG  NYG by 7+   bid 3c  ask 97c   vol 0  oi 0
        26AUG06CARARI  CAR by 7+   bid 31c ask 34c   vol 51 oi 48

    Every September rung de-vigs to 0.50, and interpolating a 50%-crossing
    through that flat noise produced "NYG by 9.5" on a game whose MONEYLINE has
    Dallas favoured -- a fabricated spread, on the wrong team, that every leg on
    the board would then have been anchored to."""
    if not q:
        return False
    if q.get("spread") is None or q["spread"] > max_spread:
        return False
    return ((q.get("vol") or 0) + (q.get("oi") or 0)) > 0


def prop_ladders(suffix):
    """{(stat, norm_name): {'name', 'rungs': [(line, p_over), ...]}} for a game.

    Rungs are de-vigged off the two MIDS, not the two asks: an ask carries half
    the spread in it, and both sides carrying it is what makes a pair of asks sum
    past 100c. Mids on a tight book already sum to about 1.00, which is the check
    that the de-vig is doing arithmetic rather than repair work."""
    g = index().get(suffix) or {}
    names, q = g.get("names") or {}, g.get("q") or {}
    out = {}
    for (stat, nm, line) in (g.get("players") or {}):
        yq = q.get(("prop", stat, nm, line, False))
        nq = q.get(("prop", stat, nm, line, True))
        if not yq or not nq:
            continue
        if not believable(yq):
            continue
        tot = yq["mid"] + nq["mid"]
        if tot <= 0:
            continue
        e = out.setdefault((stat, nm), {"name": names.get(nm, nm), "rungs": []})
        e["rungs"].append((float(line), yq["mid"] / tot))
    for e in out.values():
        e["rungs"].sort()
    return {k: v for k, v in out.items() if v["rungs"]}


# How stale a shared last-good index may be before an empty answer is more
# honest than an old one. Same figure the MLB index uses.
_IDX_STALE_MAX = 45 * 60


def index():
    """The Kalshi NFL index, shared across workers with a last-good fallback.

    Three failure modes previously collapsed into "the board has no prices":
    a raised build kept {} forever if it was the first, an EMPTY build (the
    throttled window returns no markets, not an error) was cached as if it
    were good, and each worker paid its own build. The preseason board is
    ANCHORED to this ladder, so an empty index doesn't just lose edges there --
    it changes the projections. Now: fresh build -> publish; failed or empty
    build -> keep memory, else a sibling's disk copy up to 45 minutes old."""
    import boardshare
    now = time.time()
    if _cache["data"] and now - _cache["ts"] <= _TTL:
        return _cache["data"]
    disk, age = boardshare.get("kalshi_nfl_idx", _TTL)
    if disk:                                  # a sibling built one recently
        _cache["data"], _cache["ts"] = disk, now - age
        return disk
    try:
        built = _build()
    except Exception as _e:
        errlog.note("KNFL-index-build", _e)
        built = None
    if built:
        _cache["data"], _cache["ts"] = built, now
        boardshare.put("kalshi_nfl_idx", built)
    elif not _cache["data"]:
        stale, _sa = boardshare.get("kalshi_nfl_idx", _IDX_STALE_MAX)
        _cache["data"], _cache["ts"] = (stale or {}), now
        if not _cache["data"]:
            errlog.note("KNFL-index-empty",
                        msg="index build failed/empty with no usable fallback")
    else:
        _cache["ts"] = now                    # keep last-good memory; retry later
    return _cache["data"]


# The date a suffix leads with: "26NOV29TENJAC" -> 2026-11-29. Months by name, so the parse never depends on
# the process's locale (strptime's %b does).
_SUFFIX_DATE_RE = re.compile(r"^(\d{2})([A-Z]{3})(\d{2})")
_MONTHS = {m: i + 1 for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN",
                                          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"))}
# How far a suffix's date may sit from the game's own Eastern date and still be that game. Kalshi writes the
# Eastern date, so 0 is the normal case; one day of slack covers a game moved a day after Kalshi listed it (a
# week-18 Saturday flex, a weather postponement) and any reading of a midnight-crossing kickoff. Two meetings
# of one pair are never within three days of each other (a division rematch is weeks later; the closest pair
# is week 18 then a wild-card game, six days), so the slack can never reach the other meeting.
DAY_SLACK = 1


def suffix_date(suffix):
    """The Eastern game date an event suffix leads with, as a datetime.date, or None."""
    m = _SUFFIX_DATE_RE.match(suffix or "")
    if not m or m.group(2) not in _MONTHS:
        return None
    try:
        return datetime.date(2000 + int(m.group(1)), _MONTHS[m.group(2)], int(m.group(3)))
    except ValueError:
        return None


def kick_date(kickoff):
    """The EASTERN calendar date of a kickoff, or None when it cannot be read.

    Takes what the callers hold: ESPN's UTC ISO string ('2026-11-29T18:00Z'), an epoch, a datetime (naive is
    read as UTC, as ESPN's strings are), a date, or a bare 'YYYY-MM-DD' (Sleeper's game date, already a day).
    Eastern because Kalshi's suffix is: Monday night's 8:15 pm ET kickoff is 01:15Z Tuesday."""
    import clock
    if kickoff is None or kickoff == "" or isinstance(kickoff, bool):
        return None
    try:
        if isinstance(kickoff, datetime.datetime):
            dt = kickoff if kickoff.tzinfo else kickoff.replace(tzinfo=datetime.timezone.utc)
            return dt.astimezone(clock.ET).date()
        if isinstance(kickoff, datetime.date):
            return kickoff
        if isinstance(kickoff, (int, float)):
            return datetime.datetime.fromtimestamp(float(kickoff), clock.ET).date()
        s = str(kickoff).strip()
        if len(s) == 10:
            return datetime.date.fromisoformat(s)
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(clock.ET).date()
    except (ValueError, OverflowError, OSError, TypeError):
        return None


def same_game_day(suffix, kickoff):
    """Is `suffix`'s own date within DAY_SLACK of this kickoff's Eastern date? False when either is unreadable."""
    sd, kd = suffix_date(suffix), kick_date(kickoff)
    return sd is not None and kd is not None and abs((sd - kd).days) <= DAY_SLACK


def match_suffix(idx, home, away, kickoff):
    """The event suffix for THIS game: the two teams' pair AND the kickoff's date (the nearest within
    DAY_SLACK). None when the kickoff is unknown or no listed event of the pair sits on its date -- a rematch
    two weeks on is another game, and an unpriced card beats the wrong game's price (the module note)."""
    d = kick_date(kickoff)
    if d is None:
        return None
    want = frozenset({_canon(home), _canon(away)})
    best = None
    for suffix, e in (idx or {}).items():
        if e.get("pair") != want:
            continue
        sd = suffix_date(suffix)
        if sd is None:
            continue
        gap = abs((sd - d).days)
        if gap <= DAY_SLACK and (best is None or gap < best[0]):
            best = (gap, suffix)
    return best[1] if best else None


def unique_suffix(idx, home, away):
    """The suffix of the ONLY listed event between these two teams, for a caller that holds no date (frozen
    code: nfl_dfs_sim's preseason pool); None when the pair is listed twice. Weaker than match_suffix -- a
    lone listing can still be the other meeting -- so every caller that holds a kickoff uses that instead."""
    want = frozenset({_canon(home), _canon(away)})
    hits = [k for k, e in (idx or {}).items() if e.get("pair") == want]
    return hits[0] if len(hits) == 1 else None


def game_prices(home_ab, away_ab, kickoff):
    """{'home_cents', 'away_cents', 'home_ticker', 'away_ticker', 'close', 'suffix'} for THIS game -- the pair
    on the kickoff's Eastern date (match_suffix) -- or None when Kalshi has not listed it or the kickoff is
    unknown. The kickoff is required: the pair alone priced a played game off its rematch's ticker."""
    idx = index()
    suffix = match_suffix(idx, home_ab, away_ab, kickoff)
    e = (idx or {}).get(suffix) if suffix else None
    if not e:
        return None
    h, a = _canon(home_ab), _canon(away_ab)
    return {"home_cents": e["ml"].get(h), "away_cents": e["ml"].get(a),
            "home_ticker": e["ticker"].get(h), "away_ticker": e["ticker"].get(a),
            "close": e["close"], "suffix": suffix}


def implied(suffix):
    """The market's own expected total and margin for a game, de-vigged.

    A preseason exhibition has no usable team profile -- Sleeper projects nothing
    in August -- but Kalshi books a deep ladder on it, and the ladder IS an
    estimate of the score. Read the median off it and the drive engine can be
    anchored to the market's level while still supplying the JOINT structure a
    parlay needs, which no single market price carries.

    NOT EVERY GAME HAS A LADDER. Kalshi opens the moneyline as soon as a game is
    scheduled and adds the spread and total series only as the game approaches:
    two days out, the Panthers game had 24 spreads and 19 totals, while all
    SIXTEEN games of the following week were moneyline-only. So a ladder read is
    the good case, and a moneyline read has to be the fallback rather than the
    whole thing returning None -- which silently emptied next week's board.

    Returns {'total', 'margin', 'favourite', 'p_win', 'source'} or None. `total`
    and `margin` are None when only a moneyline exists; `p_win` carries the
    de-vigged win probability per team, which is what the market actually said,
    and the model converts that into points using its own measured margin
    distribution rather than having this file guess at one."""
    g = index().get(suffix)
    if not g:
        return None

    def devig(yes, no):
        if yes is None or no is None:
            return None if yes is None else yes / 100.0
        t = yes + no
        return (yes / t) if t > 0 else None

    q = g.get("q") or {}

    # Total: the ladder is P(over N-0.5) falling as N rises. Interpolate to .50.
    # Only rungs with a real book count -- see believable().
    pts = []
    for n, side in sorted((g.get("total") or {}).items()):
        if not believable(q.get(("total", n, True))):
            continue
        p_over = devig(side.get("over"), side.get("under"))
        if p_over is not None:
            pts.append((n - 0.5, p_over))
    total = None
    for (l1, p1), (l2, p2) in zip(pts, pts[1:]):
        if p1 >= 0.5 >= p2 and p1 != p2:
            total = l1 + (p1 - 0.5) * (l2 - l1) / (p1 - p2)
            break
    if total is None and pts:
        total = min(pts, key=lambda x: abs(x[1] - 0.5))[0]

    # Margin: same read on each team's "wins by N+" ladder, taking whichever
    # side is favoured so the interpolation runs through the middle of its curve.
    by_team = {}
    for (team, n), c in (g.get("spread") or {}).items():
        if not believable(q.get(("spread", team, n, False))):
            continue
        by_team.setdefault(team, []).append((n - 0.5, c))
    margin, who = None, None
    for team, rows in by_team.items():
        rows.sort()
        no_rows = {n: c for (t, n), c in (g.get("no", {}).get("spread") or {}).items()
                   if t == team}
        cur = []
        for line, yes in rows:
            p = devig(yes, no_rows.get(int(line + 0.5)))
            if p is not None:
                cur.append((line, p))
        for (l1, p1), (l2, p2) in zip(cur, cur[1:]):
            if p1 >= 0.5 >= p2 and p1 != p2:
                m = l1 + (p1 - 0.5) * (l2 - l1) / (p1 - p2)
                if margin is None or m > margin:
                    margin, who = m, team
                break
    # The moneyline, de-vigged against its own NO side and then normalized so the
    # pair sums to one. Both are needed: each side carries its own spread, so one
    # de-vigged ask is not yet a probability the other side agrees with.
    no_ml = (g.get("no") or {}).get("ml") or {}
    p_win = {}
    for team, yes in (g.get("ml") or {}).items():
        p = devig(yes, no_ml.get(team))
        if p is not None:
            p_win[team] = p
    if len(p_win) == 2:
        s = sum(p_win.values())
        if s > 0:
            p_win = {k: v / s for k, v in p_win.items()}
    else:
        p_win = {}
    if margin is None and p_win:
        # No spread ladder. Name the favourite and leave the MARGIN to the model:
        # turning a win probability into points needs the margin distribution,
        # which is a measured model constant and not something this file knows.
        who = max(p_win, key=p_win.get)
    if total is None and not p_win:
        return None
    return {"total": round(total, 2) if total is not None else None,
            "margin": round(margin, 2) if margin is not None else None,
            "favourite": who,
            "p_win": {k: round(v, 4) for k, v in p_win.items()},
            "source": "ladder" if total is not None else "moneyline"}
