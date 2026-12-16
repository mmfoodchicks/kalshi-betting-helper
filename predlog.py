"""Universal prediction logger — the missing piece for site-wide calibration.

MLB has graded prediction-vs-outcome history (game picks, prop log), so it
calibrates. Tennis, UFC, racing, NFL and LoL didn't, so they couldn't. This module fixes that: it captures each sim's Kalshi
prediction the first time it's priced, and when that market settles it reads the
real outcome and grades it. calibrate.py then reads pairs(model) and fits a
temperature exactly as it does for MLB — no new calibration code needed.

Design:
  - one row per (model, ticker), logged the first time we see it (INSERT OR
    IGNORE), storing the model's YES probability for that market;
  - a cheap background resolver reads each settled ticker's result and grades it;
  - harvesting piggybacks on the sims' already-cached boards, so it adds ~no
    compute (a warm board is a cache hit).

Nothing here changes a prediction — it only records and grades, so calibration
accrues honestly from real outcomes.
"""
import math
import os
import re as _re
import sqlite3
import threading
import time
import errlog

_DB = os.environ.get("PREDLOG_DB") or os.path.join(os.path.dirname(__file__), "predlog.db")
_lock = threading.Lock()

# ---- Corrections (2026-12-16, the owner's handoff 8.6: "Identify the affected record and append an auditable
# correction. Do not silently overwrite historical forecasts. Recompute dependent summaries.") ---------------------
# A forecast row is never edited or deleted: first write wins, forever. A row PROVEN not to be a pre-game forecast of
# the event it is graded on gets a correction appended here -- in git, so who added it, when and why is the commit's
# record -- and seeded into the `corrections` table at every boot (INSERT OR IGNORE: a correction is never removed).
# Every record summary (vs_market, pairs -> the calibrations, close_report, by_series, the blend fit, status) leaves a
# corrected row out; the row itself, its settlement and the market price logged beside it stay as they were. The
# paired export keeps the row and marks it (`corrected`), so a registered read that already ran on it is reproducible.
# models "*" = every bucket that logged the ticker (the owner's row and every shadow).
CORRECTIONS = (
    {"id": "C1", "added": "2026-12-16", "kind": "exclude", "models": "*",
     "tickers": ("KXNFLGAME-26NOV29TENJAC-JAC", "KXNFLGAME-26NOV29TENJAC-TEN"),
     "reason": "logged 2026-11-19 16:33 UTC with the event start 2026-11-15 18:00 UTC: a board still holding the "
               "PLAYED 11-15 TEN/JAC game matched it to the 11-29 rematch's ticker by the team pair alone "
               "(kalshi_nfl.game_prices), so the drive, deep-engine and book figures on these two rows are a "
               "post-game view of one game graded on another. Fixed for new rows on 2026-12-04 (kalshi_nfl."
               "match_suffix: the pair AND the date; nothing logged once a game has started).",
     "ref": "research/reports/nfl_deep_weight_rule.md section 9 (found by Fable's review of the read, 2026-12-04; the "
            "registered read ran on the row as logged and stands)"},
)


def _not_corrected(alias, model_expr):
    """SQL: the row of `alias` (a predictions or shadow alias) carries no correction for its own model."""
    return (f"NOT EXISTS (SELECT 1 FROM corrections k WHERE k.ticker = {alias}.ticker "
            f"AND (k.model = '*' OR k.model = {model_expr}))")


_MONTHS = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV",
                                       "DEC"), 1)}
_TKDATE = _re.compile(r"^[A-Z0-9]+-(\d\d)([A-Z]{3})(\d\d)")


def _tkdate_gap(ticker, event_ts):
    """Days between the date a ticker names (Kalshi's 26NOV29 token, the event's Eastern date) and the Eastern date
    of the event start the logger recorded; None where either is unreadable. More than 1 is a row filed on the
    wrong event -- the TEN/JAC misfile read 14."""
    import datetime as _dt
    if not ticker or not event_ts:
        return None
    m = _TKDATE.match(str(ticker))
    if not m or m.group(2) not in _MONTHS:
        return None
    try:
        tk = _dt.date(2000 + int(m.group(1)), _MONTHS[m.group(2)], int(m.group(3)))
        ev = (_dt.datetime.utcfromtimestamp(int(event_ts)) - _dt.timedelta(hours=5)).date()
    except (ValueError, OverflowError, OSError):
        return None
    return abs((tk - ev).days)


def _conn():
    c = sqlite3.connect(_DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")   # readers (calibrate) don't block the writer
    if _DB not in _seeded:                 # every reader filters on the corrections: the table must exist first
        _seed_corrections(c)
        _seeded.add(_DB)
    return c


_seeded = set()


def _seed_corrections(c):
    """CORRECTIONS into the table, once a process per database (init_db does it too). Never deletes."""
    c.execute("""CREATE TABLE IF NOT EXISTS corrections (
        cid TEXT, ticker TEXT, model TEXT, kind TEXT, reason TEXT, ref TEXT, added TEXT,
        PRIMARY KEY (cid, ticker, model))""")
    c.executemany("INSERT OR IGNORE INTO corrections (cid, ticker, model, kind, reason, ref, added) "
                  "VALUES (?,?,?,?,?,?,?)",
                  [(k["id"], t, k["models"], k["kind"], k["reason"], k["ref"], k["added"])
                   for k in CORRECTIONS for t in k["tickers"]])
    c.commit()


def init_db():
    with _lock, _conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS predictions (
            ticker TEXT PRIMARY KEY,
            model TEXT,
            prob REAL,
            close_time INTEGER,
            ts INTEGER,
            graded INTEGER DEFAULT 0,
            outcome INTEGER,
            resolved_ts INTEGER,
            mkt REAL)""")
        c.execute("CREATE INDEX IF NOT EXISTS ix_pred_model ON predictions(model, graded)")
        # `mkt` is the de-vigged market probability at the moment we logged our
        # own. Without it the graded record can only say whether WE were
        # calibrated, never whether we beat the price -- and for the ITF matches
        # that make up most of the tennis board there is no other benchmark:
        # bookmakers do not price ITF, and Kalshi's settled markets report a
        # post-resolution last price (0.99), so a close cannot be recovered after
        # the fact. It has to be captured live or not at all. Added later, so
        # tolerate an older table that predates it.
        cols = {r[1] for r in c.execute("PRAGMA table_info(predictions)")}
        if "settle_value" not in cols:          # scalar settlements (2026-09-10)
            try:
                c.execute("ALTER TABLE predictions ADD COLUMN settle_value REAL")
            except Exception as _e:
                errlog.note("PL-init-settle", _e)   # a sibling worker won the race
        # `event_ts`: the event start the LOGGER knew (an NFL kickoff from
        # the schedule). Day-only tickers resolve to midnight otherwise,
        # and the closing-line snapshot stopped a day early for football.
        if "event_ts" not in cols:
            try:                   # several workers migrate at once on boot
                c.execute("ALTER TABLE predictions ADD COLUMN event_ts INTEGER")
            except Exception as _e:
                errlog.note("PRED-init_db-evt", _e)  # a sibling just added it
        if "mkt" not in cols:
            try:                   # several workers migrate at once on boot
                c.execute("ALTER TABLE predictions ADD COLUMN mkt REAL")
            except Exception as _e:
                errlog.note("PRED-init_db", _e)  # a sibling worker just added it
        # `close_mkt` is the last PRE-EVENT market price (see snapshot_closes):
        # the closing line, the fastest honest benchmark a pick can be graded
        # against -- it accrues per event instead of waiting out settlement.
        if "close_mkt" not in cols:
            try:
                c.execute("ALTER TABLE predictions ADD COLUMN close_mkt REAL")
                c.execute("ALTER TABLE predictions ADD COLUMN close_mkt_ts INTEGER")
            except Exception as _e:
                errlog.note("PRED-init_db-2", _e)
        # Repair: NFL exhibitions logged before the nfl_pre split carried
        # model='nfl', and first-write-wins means the corrected router could
        # never re-file them — so August games would grade into the REGULAR
        # SEASON calibration bucket, the exact contamination the split exists
        # to prevent. An NFL game ticker with an AUG date is always an
        # exhibition (the regular season has never opened before September),
        # so the re-file is safe to run every boot; it's a no-op once clean.
        c.execute("UPDATE predictions SET model='nfl_pre' "
                  "WHERE model='nfl' AND ticker LIKE 'KXNFLGAME-%' "
                  "AND substr(ticker, 13, 3) = 'AUG'")
        # SHADOW predictions: a second model's forecast of a market another model
        # already owns. `predictions` is keyed on the ticker alone (first write
        # wins, which is what keeps a forecast honest), so a second model's
        # log_many on the same tickers was silently ignored -- the NFL deep
        # engine's "own graded record" (bucket nfl_deep, 2026-10-16) recorded
        # nothing at all. Keyed (ticker, model), first write wins per model,
        # graded off the OWNING row's settlement (resolve_due grades tickers,
        # not models), read by pairs() / vs_market() like any bucket.
        c.execute("""CREATE TABLE IF NOT EXISTS shadow (
            ticker TEXT, model TEXT, prob REAL, ts INTEGER, mkt REAL,
            PRIMARY KEY (ticker, model))""")
        # CORRECTIONS, seeded every boot; never deleted (a correction withdrawn would be a new correction).
        _seed_corrections(c)


def log_many(model, rows):
    """rows: iterable of (ticker, prob 0-1, close_time_epoch|None[, mkt 0-1
    [, event_ts_epoch]]). The optional fifth element is the event START as
    the logger knows it (an NFL kickoff); it anchors the closing-line
    snapshot where the ticker alone carries only the day.
    One row per ticker ever (the first, pre-settlement prediction) — later
    re-prices are ignored so we grade the genuine forecast, not a near-settled
    one. The optional fourth element is the market's own probability at that
    moment, which is what lets the record answer "did we beat the price"."""
    clean = []
    for row in rows:
        tk, p, ct = row[0], row[1], row[2]
        mk = row[3] if len(row) > 3 else None
        ev = row[4] if len(row) > 4 else None
        if not tk or p is None:
            continue
        try:
            p = float(p)
        except (TypeError, ValueError):
            continue
        if not (0.0 < p < 1.0):
            continue
        try:
            mk = float(mk) if mk is not None else None
        except (TypeError, ValueError):
            mk = None
        if mk is not None and not (0.0 < mk < 1.0):
            mk = None
        try:
            ev = int(ev) if ev else None
        except (TypeError, ValueError):
            ev = None
        clean.append((tk, model, p, int(ct) if ct else None, int(time.time()),
                      mk, ev))
    if not clean:
        return 0
    with _lock, _conn() as c:
        c.executemany(
            "INSERT OR IGNORE INTO predictions "
            "(ticker, model, prob, close_time, ts, mkt, event_ts) "
            "VALUES (?,?,?,?,?,?,?)", clean)
        # The PREDICTION is first-write-wins forever — that is the genuine
        # forecast, and later re-prices must never touch it. The market column
        # is a benchmark, not a forecast: a row logged before its book was
        # quoted (or before this column existed) carries NULL, and leaving it
        # NULL forever just means the sport can never answer "did we beat the
        # price". Backfill it once, while the prediction is still ungraded.
        c.executemany(
            "UPDATE predictions SET mkt=? WHERE ticker=? AND graded=0 AND mkt IS NULL",
            [(row[5], row[0]) for row in clean if row[5] is not None])
    return len(clean)


def log_shadow(model, rows):
    """Shadow forecasts for markets another model owns in `predictions` (see
    init_db). rows: (ticker, prob 0-1, close_time|None[, mkt 0-1[, event_ts]])
    -- log_many's shape. Returns how many rows were offered."""
    clean = []
    now = int(time.time())
    for row in rows:
        tk, p = row[0], row[1]
        mk = row[3] if len(row) > 3 else None
        try:
            p = float(p)
            mk = float(mk) if mk is not None else None
        except (TypeError, ValueError):
            continue
        if not tk or not (0.0 < p < 1.0):
            continue
        if mk is not None and not (0.0 < mk < 1.0):
            mk = None
        clean.append((tk, model, p, now, mk))
    if not clean:
        return 0
    with _lock, _conn() as c:
        c.executemany("INSERT OR IGNORE INTO shadow (ticker, model, prob, ts, mkt) VALUES (?,?,?,?,?)", clean)
    return len(clean)


def log(model, ticker, prob, close_time=None, mkt=None):
    return log_many(model, [(ticker, prob, close_time, mkt)])


def devig(own_cents, opp_cents):
    """The market's own probability for a side, with the overround stripped:
    own/(own+opp), as a 0-1 float, or None when either side is unquoted.

    This is the number to pass as `mkt`. The raw ask overstates both sides at
    once (a 106c book says every team is better than it is), so grading against
    it would flatter the model by exactly the vig. Grading against the de-vigged
    price asks the only question that matters: did we know something the market,
    fairly stated, did not."""
    try:
        a, b = float(own_cents), float(opp_cents)
    except (TypeError, ValueError):
        return None
    if a <= 0 or b <= 0:
        return None
    return a / (a + b)


def iso_ts(s):
    """ESPN's start time ('2026-10-29T23:30Z') as an epoch, or None."""
    import kalshi
    try:
        return kalshi._parse_time(s) if s else None
    except (ValueError, TypeError):
        return None


# ---- A sportsbook's line beside Kalshi's (shadow buckets *_book) ---------------
# research/reports/accuracy_gaps.md C1 / 13.1, agreed with a Fable agent: the
# closing book line beat every model and stack in both football codes
# (game_xref.md), and our NFL sim beats Kalshi's LOG-TIME price while losing to
# the close -- so which of the two is the better level to anchor to is a live
# question, read at 10 dates and 150 games a league (13.2). ESPN's scoreboard
# carries DraftKings' moneyline on every NFL, college, NBA and NHL game; on an
# upcoming game `close` is the LATEST line (it moves until the start; `open` is
# the opener). The schedules that read it are cached (5 min NBA/NHL, 30 college,
# 60 NFL), so the book can be older than the Kalshi price beside it: that only
# handicaps the book in the comparison.
_BOOKS = ("draftkings", "espnbet")


def _american(v):
    """An American moneyline ("-115", "+195", "EVEN") as its implied
    probability, vig still in it, or None."""
    if isinstance(v, str) and v.strip().upper() == "EVEN":
        return 0.5
    try:
        x = float(str(v).replace("+", "").strip())
    except (TypeError, ValueError):
        return None
    if x >= 100:
        return 100.0 / (x + 100.0)
    if x <= -100:
        return -x / (-x + 100.0)
    return None


def book_probs(comp):
    """The pre-game sportsbook moneyline on an ESPN scoreboard competition,
    de-vigged: {"home": p, "away": p, "book": provider} or None.

    Only a game ESPN still calls "pre", and only DraftKings or ESPN BET --
    never a "Live Odds" provider, whose numbers are in-game. A pair whose
    implied sum is under 1 or over 1.25 is not one book's two-way price."""
    if ((comp.get("status") or {}).get("type") or {}).get("state") != "pre":
        return None
    for o in comp.get("odds") or []:
        name = str((o.get("provider") or {}).get("name") or "")
        key = name.lower().replace(" ", "")
        if "live" in key or not any(b in key for b in _BOOKS):
            continue
        ml = o.get("moneyline") or {}
        ph = _american(((ml.get("home") or {}).get("close") or {}).get("odds"))
        pa = _american(((ml.get("away") or {}).get("close") or {}).get("odds"))
        if ph is None or pa is None or not (1.0 <= ph + pa <= 1.25):
            continue
        return {"home": ph / (ph + pa), "away": pa / (ph + pa), "book": name}
    return None


def book_row(ticker, book, side, close, mkt, start, now=None):
    """The book's de-vigged chance for `side` ("home"/"away") as a shadow row
    in log_many's shape, logged at the same moment as the model's row for the
    same ticker -- or None: no book line, no Kalshi price beside it (the 13.2
    read compares the two in the SAME row; vs_market would fall back to the
    model row's price, taken at another moment), or a start unknown or passed
    (the schedule is cached, so a game it still calls "pre" may have begun)."""
    p = (book or {}).get(side)
    now = time.time() if now is None else now
    if not ticker or p is None or mkt is None or not start or now >= start:
        return None
    return (ticker, p, close, mkt, start)


# ---- Carried predictions: the PC's builds reach the record ------------------
# Six boards log inside their builders (basket, hockey, nfl_game_sim, cfb_board,
# soccer; golf). When the PC builds them, log_many writes the PC's own
# predlog.db, which nothing grades -- predlog.start runs only in app.py -- and
# since 19cf29c the server serves the PC's copy instead of rebuilding, so the
# server's record for those sports grew only when it built as the fallback
# (found 2026-10-29, Fable's review agreed). Each builder now also CARRIES the
# rows it logs beside its board (`carry`), the boards sync ships them like any
# board, and the server logs them from the copy it holds (_harvest_carried):
# one mechanism, the boards' own door, no PC-side bookkeeping. First write wins
# as everywhere here, so a row the server already logged from its own build is
# a no-op. Only rows whose event START is known and still ahead are logged: the
# carry lands minutes after its build, and a forecast filed after kickoff is
# not a pre-game forecast. Golf joined 2026-10-29 (accuracy_gaps.md C2) with
# ESPN's event date as its start, midnight ET of round one's day.
CARRY_MODELS = {"nba": False, "wnba": False, "nba_deep": True, "nhl": False, "nhl_deep": True,
                "nfl": False, "nfl_pre": False, "nfl_deep": True, "cfb": False, "cfb_ats": False,
                "cfb_total": False, "soccer": False, "soccer_dk": True, "soccer_btts": False,
                "nba_book": True, "wnba_book": True, "nhl_book": True, "nfl_book": True,
                "cfb_book": True, "golf": False}   # model -> shadow?
CARRY_PREFIX = "plcarry_"
_TICKER_OK = _re.compile(r"^KX[A-Z0-9][A-Z0-9._-]{3,90}$")


def carry(key, groups):
    """Publish a builder's prediction rows beside its board for the server to
    log (see above). `groups`: [(model, rows)], rows in log_many's shape with
    the event start as the fifth element. Never raises; returns rows carried."""
    try:
        import boardshare
        g = [[m, [list(r) for r in rows]] for m, rows in groups if rows and m in CARRY_MODELS]
        if not g:
            return 0
        boardshare.put(CARRY_PREFIX + str(key), {"ts": time.time(), "groups": g})
        return sum(len(r) for _m, r in g)
    except Exception as e:
        errlog.note("PRED-carry", e, path=str(key))
        return 0


def _carry_row(r, now):
    """A carried row fit to log: a Kalshi ticker, 0 < p < 1, a known start
    still ahead. Returns log_many's 5-tuple or None."""
    if not isinstance(r, (list, tuple)) or len(r) < 5:
        return None
    tk, p, ct, mk, ev = r[0], r[1], r[2], r[3], r[4]
    if not isinstance(tk, str) or not _TICKER_OK.match(tk):
        return None
    try:
        p = float(p)
        ev = float(ev)
    except (TypeError, ValueError):
        return None
    if not (0.0 < p < 1.0) or ev <= now:
        return None
    return (tk, p, ct, mk, int(ev))


_carry_seen = {}          # carry name -> the file version already logged


def _harvest_carried():
    """Log every carried file version not yet logged (harvest() runs it with the
    other harvesters). A file that fails is ledgered and retried next pass."""
    import boardshare
    now = time.time()
    total = 0
    listed = boardshare.names(CARRY_PREFIX)
    for name in [n for n in _carry_seen if n not in dict(listed)]:
        _carry_seen.pop(name, None)            # swept from disk: the memo follows the listing
    for name, mt in listed:
        if _carry_seen.get(name) == mt:
            continue
        try:
            d, _age = boardshare.get(name, 3 * 86400)
            for model, rows in (d or {}).get("groups") or []:
                if model not in CARRY_MODELS:
                    continue
                ok = [x for x in (_carry_row(r, now) for r in rows or []) if x]
                if ok:
                    total += (log_shadow if CARRY_MODELS[model] else log_many)(model, ok)
        except Exception as e:
            errlog.note("PRED-carry-log", e, path=name)
            continue
        _carry_seen[name] = mt
    return total


_TICKER_MON = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
               "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
_EVT_RE = _re.compile(r"-(\d{2})([A-Z]{3})(\d{2})(\d{4})?")


def _event_ts(ticker):
    """Event START encoded in the ticker itself, as an epoch, or None.

    Kalshi's close_time CANNOT anchor anything pre-game: it is an
    administrative backstop set WEEKS after the event (a Sep 2 fight
    'closes' Sep 17) and trading runs in-game, so a price taken near
    close_time has the outcome inside it. The ticker is the honest source:
    KXUFCFIGHT-26SEP02RIVDAR encodes the event day, and game series
    (KXMLBGAME-26AUG312138NYYLAA) carry the start HHMM in ET. Day-only
    tickers resolve to MIDNIGHT ET of the event day -- snapshots stop the
    night before, trading a few hours of line movement for zero risk of
    in-game contamination."""
    m = _EVT_RE.search(ticker or "")
    if not m:
        return None
    yy, mon, dd, hhmm = m.groups()
    month = _TICKER_MON.get(mon)
    if not month:
        return None
    hour = minute = 0
    if hhmm and int(hhmm[:2]) < 24 and int(hhmm[2:]) < 60:
        hour, minute = int(hhmm[:2]), int(hhmm[2:])
    import datetime
    import zoneinfo
    try:
        dt = datetime.datetime(2000 + int(yy), month, int(dd), hour, minute,
                               tzinfo=zoneinfo.ZoneInfo("America/New_York"))
    except ValueError:
        return None
    return dt.timestamp()


def snapshot_closes(limit=40):
    """Refresh each open prediction's pre-event market price; the last write
    before the event starts IS the closing line.

    Runs every loop pass over ungraded rows whose event is inside the next
    36 hours, nearest first, capped per pass to be polite to Kalshi. The
    snapshot is the yes mid (the ask alone when nobody bids); the log-time
    `mkt` is a two-sided de-vig, so the two conventions differ by half the
    vig split -- fine for the movement question, which reads direction and
    size of the drift, not absolute level."""
    import kalshi
    now = time.time()
    with _lock, _conn() as c:
        rows = [(r["ticker"], r["event_ts"]) for r in c.execute(
            "SELECT ticker, event_ts FROM predictions WHERE graded=0").fetchall()]
    due = []
    for tk, logged_ev in rows:
        ev = logged_ev or _event_ts(tk)
        if ev and now < ev and ev - now < 36 * 3600:
            due.append((ev, tk))
    due.sort()
    n = 0
    for _ev, tk in due[:limit]:
        try:
            m = kalshi.get_market(tk)
        except Exception:
            continue                     # closed/404/blink -- next pass retries
        yb, ya = m.get("yes_bid"), m.get("yes_ask")
        px = (yb + ya) / 2.0 if yb and ya else ya
        if px and 0 < px < 100:
            with _lock, _conn() as c:
                c.execute("UPDATE predictions SET close_mkt=?, close_mkt_ts=? "
                          "WHERE ticker=? AND graded=0", (px / 100.0, int(now), tk))
            n += 1
    return n


def prices_for(tickers):
    """{ticker: P(YES)} as predlog last saw each ticker's market PRE-GAME: the
    closing snapshot (close_mkt, the YES mid before the start) when one was
    taken, else the de-vigged price at log time. Tickers without a row, or
    without a price, are absent. Chunked IN queries: a book's own tickers,
    never the table."""
    out = {}
    tks = [t for t in dict.fromkeys(tickers or ()) if isinstance(t, str) and t]
    with _lock, _conn() as c:
        for i in range(0, len(tks), 500):
            chunk = tks[i:i + 500]
            marks = ",".join("?" for _ in chunk)
            for r in c.execute(f"SELECT ticker, mkt, close_mkt FROM predictions WHERE ticker IN ({marks})", chunk):
                p = r["close_mkt"] if r["close_mkt"] is not None else r["mkt"]
                if p is not None and 0.0 < p < 1.0:
                    out[r["ticker"]] = float(p)
    return out


def close_report(model):
    """Does the CLOSING line move toward this model's numbers?

    The fastest honest verdict a model can earn: settlement grading needs
    weeks of coin flips, but every pick where we disagreed with the price
    gets a close-movement grade the moment its event starts. Read it like a
    sharp reads beat-the-close: toward_pct over 50 with positive capture
    means the market's own information flow keeps agreeing with us late;
    under 50 means our disagreements are noise the market never validates."""
    with _lock, _conn() as c:
        rows = [(r["prob"], r["mkt"], r["close_mkt"]) for r in c.execute(
            "SELECT prob, mkt, close_mkt FROM predictions p WHERE model=? "
            "AND mkt IS NOT NULL AND close_mkt IS NOT NULL AND " + _not_corrected("p", "p.model"),
            (model,)).fetchall()]
    live = [(p, m, cm) for p, m, cm in rows if abs(p - m) > 0.005]
    if len(live) < 10:
        return {"n": len(live), "ready": False}
    toward = sum(1 for p, m, cm in live if (cm - m) * (p - m) > 0)
    flat = sum(1 for p, m, cm in live if abs(cm - m) <= 0.002)
    cap = sum((cm - m) * (1 if p > m else -1) for p, m, cm in live) / len(live)
    return {"n": len(live), "ready": True,
            "toward_pct": round(100.0 * toward / len(live), 1),
            "flat_pct": round(100.0 * flat / len(live), 1),
            "avg_capture_c": round(cap * 100, 2)}


def pairs(model):
    """(prob, outcome 0/1, day) for every graded prediction of a model — the
    evidence calibrate.py fits its temperature on.

    The DAY (from the market's close time) rides along for calibrate's
    day-floor damping: rows that settle on one slate share that slate's
    conditions and are far from independent, so a correction has to be earned
    across days, not rows. calibrate._fit accepts bare (prob, outcome) too, so
    older callers are unaffected."""
    with _lock, _conn() as c:
        rows = c.execute(
            "SELECT prob, outcome, close_time FROM predictions p "
            "WHERE model=? AND graded=1 AND outcome IS NOT NULL AND " + _not_corrected("p", "p.model"),
            (model,)).fetchall()
        # a shadow bucket's rows, graded off the owning row's settlement
        rows += c.execute(
            "SELECT s.prob AS prob, p.outcome AS outcome, p.close_time AS close_time "
            "FROM shadow s JOIN predictions p ON p.ticker = s.ticker "
            "WHERE s.model=? AND p.graded=1 AND p.outcome IS NOT NULL AND " + _not_corrected("s", "s.model"),
            (model,)).fetchall()
        return [(r["prob"], float(r["outcome"]),
                 time.strftime("%Y-%m-%d", time.gmtime(r["close_time"]))
                 if r["close_time"] else None)
                for r in rows]


def vs_market(model):
    """Model against the price it was logged beside, on graded predictions.

    This is the benchmark ITF otherwise has no way to get. Returns None until
    enough has settled to say anything; `n` is small at first and grows daily.

    Read it the way the odds benchmark is read: `edge` positive means our number
    carried information the price did not.

    `mkt` is the market's own probability in the convention its bucket can
    read: the two-ask de-vig (`devig`) for two-sided markets (every game
    moneyline, the NBA/NHL rungs), the YES mid of a two-sided book for golf's
    one-market-a-player make-cut rows -- half a vig split apart."""
    import math
    with _lock, _conn() as c:
        rows = [(r["prob"], r["mkt"], float(r["outcome"])) for r in c.execute(
            "SELECT prob, mkt, outcome FROM predictions p "
            "WHERE model=? AND graded=1 AND outcome IS NOT NULL AND mkt IS NOT NULL AND "
            + _not_corrected("p", "p.model"), (model,)).fetchall()]
        rows += [(r["prob"], r["mkt"], float(r["outcome"])) for r in c.execute(
            "SELECT s.prob AS prob, COALESCE(s.mkt, p.mkt) AS mkt, p.outcome AS outcome "
            "FROM shadow s JOIN predictions p ON p.ticker = s.ticker "
            "WHERE s.model=? AND p.graded=1 AND p.outcome IS NOT NULL "
            "AND COALESCE(s.mkt, p.mkt) IS NOT NULL AND " + _not_corrected("s", "s.model"), (model,)).fetchall()]
    if len(rows) < 30:
        return {"n": len(rows), "ready": False}

    def ll(get):
        s = 0.0
        for p, m, y in rows:
            q = min(0.999, max(0.001, get(p, m)))
            s += -math.log(q if y else 1 - q)
        return s / len(rows)

    ours, mkt = ll(lambda p, m: p), ll(lambda p, m: m)
    return {"n": len(rows), "ready": True,
            "model_logloss": round(ours, 4), "market_logloss": round(mkt, 4),
            "edge": round(mkt - ours, 4),
            "model_brier": round(sum((p - y) ** 2 for p, m, y in rows) / len(rows), 4),
            "market_brier": round(sum((m - y) ** 2 for p, m, y in rows) / len(rows), 4),
            "beats_market": ours < mkt}


def _ll(q, y):
    q = min(0.999, max(0.001, float(q)))
    return -math.log(q if y else 1 - q)


# ---- The comparable record (handoff 9.4, 2026-12-16) -----------------------------------------------------------
# One table across every sport, each bucket's model against the market on the SAME graded rows (the price logged
# beside the prediction), with a standard error clustered by event day and each side's calibration. Buckets are
# different events and different populations: nothing here ranks one sport against another, and every row says so.
# Graded rows with no market price beside them are COUNTED and labelled, never scored on one side only. All of it
# is SQL sums per day and per calibration bin (sqlite functions for the log loss and the Eastern day), never a
# fetchall: the predictions table grows all season. Descriptive: a bucket under a registered test is read by its
# own rule (SEALED buckets show counts only).
CROSS_MIN_N = 30
CROSS_MIN_DAYS = 5
# Buckets a registered read decides (CLAUDE.md, "Registered reads, dates fixed" and the NFL deep weight's prospective
# test): the comparable record gives their descriptive figures -- /api/sharp already shows their log losses -- but NO
# standard error, z or verdict. A daily 2-SE verdict on them would be an unscheduled look at a test that fixed its
# looks in advance (Fable's review, 2026-12-16: a synthetic nba_book bucket read "model better ... (2 SE by day)").
# SEALED buckets (counts only) are stricter and stay apart.
REGISTERED = {
    "nfl_deep": "the NFL deep weight's prospective test (nfl_deep_weight_rule.md section 6: O'Brien-Fleming looks)",
    "nba_deep": "the NBA deep weight's registered read at 400 graded games (accuracy_gaps.md 13.2, B4)",
    "nhl_deep": "the NHL deep weight's registered read at 400 graded games (accuracy_gaps.md 13.2, H2)",
    "nba_book": "the book-as-level read at 10 dates and 150 games (accuracy_gaps.md 13.2, C1)",
    "nhl_book": "the book-as-level read at 10 dates and 150 games (accuracy_gaps.md 13.2, C1)",
    "nfl_book": "the book-as-level read at 10 dates and 150 games (accuracy_gaps.md 13.2, C1)",
    "cfb_book": "the book-as-level read at 10 dates and 150 games (accuracy_gaps.md 13.2, C1)",
    "tennis_model": "the tennis blend's registered read per series (accuracy_gaps.md 13.2)",
}
CROSS_NOTE = ("each bucket compares its model with the market on that bucket's OWN graded rows (the price logged "
              "beside the prediction); buckets are different events and populations, so these figures are never "
              "a ranking of one sport against another. Descriptive: a registered test is read by its own rule")


def _sql_ll(q, y):
    if q is None or y is None:
        return None
    return _ll(q, y)


def _sql_etday(ts):
    """The Eastern day of an epoch, or None for one no clock can read (a millisecond stamp, a corrupt value): an
    exception inside a sqlite function fails the WHOLE query, and one bad row had taken every bucket's record down
    (Fable's review, 2026-12-16; `_tkdate_gap` refuses the same rows the same way)."""
    if ts is None:
        return None
    import datetime as _dt
    import clock
    try:
        return _dt.datetime.fromtimestamp(int(ts), clock.ET).date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _graded_sql(model):
    """(sql, args): every graded row of `model` -- its own predictions and its shadow rows -- as
    (d: the event's Eastern day, prob, mkt, y), corrections left out."""
    return ("SELECT etday(COALESCE(p.event_ts, p.close_time, p.ts)) AS d, p.prob AS prob, p.mkt AS mkt, "
            "p.outcome AS y FROM predictions p WHERE p.model=? AND p.graded=1 AND p.outcome IS NOT NULL AND "
            + _not_corrected("p", "p.model") +
            " UNION ALL SELECT etday(COALESCE(p.event_ts, p.close_time, p.ts)), s.prob, COALESCE(s.mkt, p.mkt), "
            "p.outcome FROM shadow s JOIN predictions p ON p.ticker = s.ticker WHERE s.model=? AND p.graded=1 "
            "AND p.outcome IS NOT NULL AND " + _not_corrected("s", "s.model")), (model, model)


def comparable(model):
    """One bucket's comparable record: {graded, paired, no_market, days, model_logloss, market_logloss, edge,
    edge_se, z, model_brier, market_brier, model_ece, market_ece, bins, verdict}. `edge` is the market's log loss
    minus the model's on the paired rows (positive: the model carried information the price did not), its SE
    clustered by event day; `bins` the ten calibration bins, each side's own. A SEALED bucket answers counts only."""
    sub, args = _graded_sql(model)
    with _lock, _conn() as c:
        c.create_function("vll", 2, _sql_ll, deterministic=True)
        c.create_function("etday", 1, _sql_etday, deterministic=True)
        days = c.execute(
            "SELECT d, COUNT(*) n, SUM(mkt IS NULL) nm, SUM(CASE WHEN mkt IS NOT NULL THEN 1 ELSE 0 END) np, "
            "SUM(CASE WHEN mkt IS NOT NULL THEN vll(prob, y) END) lp, "
            "SUM(CASE WHEN mkt IS NOT NULL THEN vll(mkt, y) END) lm, "
            "SUM(CASE WHEN mkt IS NOT NULL THEN (prob - y) * (prob - y) END) bp, "
            "SUM(CASE WHEN mkt IS NOT NULL THEN (mkt - y) * (mkt - y) END) bm "
            f"FROM ({sub}) GROUP BY d", args).fetchall()
        bins = {}
        if model not in SEALED:
            for side in ("prob", "mkt"):
                bins[side] = [tuple(r) for r in c.execute(
                    f"SELECT MIN(9, MAX(0, CAST({side} * 10 AS INTEGER))) b, COUNT(*), SUM({side}), SUM(y) "
                    f"FROM ({sub}) WHERE mkt IS NOT NULL GROUP BY b ORDER BY b", args).fetchall()]
    graded = sum(int(r["n"]) for r in days)
    no_mkt = sum(int(r["nm"] or 0) for r in days)
    paired = graded - no_mkt
    out = {"graded": graded, "paired": paired, "no_market": no_mkt,
           "days": sum(1 for r in days if int(r["np"] or 0) > 0)}
    if no_mkt:
        out["missing"] = f"{no_mkt} graded row(s) had no market price logged beside them: counted, not scored"
    if model in SEALED:
        out["sealed"] = SEALED[model]
        return out
    if paired < CROSS_MIN_N or out["days"] < CROSS_MIN_DAYS:
        out["verdict"] = (f"too few to compare: {paired} paired rows over {out['days']} day(s) "
                          f"(needs {CROSS_MIN_N} rows and {CROSS_MIN_DAYS} days)")
        return out
    lp = sum(float(r["lp"] or 0) for r in days)
    lm = sum(float(r["lm"] or 0) for r in days)
    edge = (lm - lp) / paired
    G = out["days"]
    ss = sum(((float(r["lm"] or 0) - float(r["lp"] or 0)) - edge * int(r["np"] or 0)) ** 2
             for r in days if int(r["np"] or 0) > 0)
    se = math.sqrt(G / (G - 1) * ss) / paired if G > 1 else None

    def ece(rows):
        n = sum(int(b[1]) for b in rows)
        return round(sum(abs(float(b[2]) / int(b[1]) - float(b[3]) / int(b[1])) * int(b[1]) for b in rows) / n, 4) \
            if n else None
    z = (edge / se) if se else None
    if model in REGISTERED:
        # descriptive only: no standard error, z or verdict on a bucket a registered read decides
        se = z = None
    out.update({"model_logloss": round(lp / paired, 4), "market_logloss": round(lm / paired, 4),
                "edge": round(edge, 4), "edge_se": None if se is None else round(se, 4),
                "z": None if z is None else round(z, 2),
                "model_brier": round(sum(float(r["bp"] or 0) for r in days) / paired, 4),
                "market_brier": round(sum(float(r["bm"] or 0) for r in days) / paired, 4),
                "model_ece": ece(bins["prob"]), "market_ece": ece(bins["mkt"]),
                "bins": {side: [{"bin": f"{b[0] * 10}-{b[0] * 10 + 10}%", "n": int(b[1]),
                                 "mean": round(float(b[2]) / int(b[1]), 4), "hit": round(float(b[3]) / int(b[1]), 4)}
                                for b in rows] for side, rows in (("model", bins["prob"]), ("market", bins["mkt"]))},
                "verdict": (f"no verdict here: {REGISTERED[model]} decides this bucket" if model in REGISTERED
                            else "model better on these rows (2 SE by day)" if z is not None and z >= 2
                            else "market better on these rows (2 SE by day)" if z is not None and z <= -2
                            else "not separable on these rows")})
    if model in REGISTERED:
        out["registered"] = REGISTERED[model]
    return out


def cross_sport():
    """Every bucket's comparable record (`comparable`), with the note that they are not to be ranked."""
    return {"note": CROSS_NOTE, "min_n": CROSS_MIN_N, "min_days": CROSS_MIN_DAYS,
            "buckets": {m: comparable(m) for m in sorted(status() or {})}}


ROWS_EXPORT_MAX = 20000


def research_rows(model, limit=ROWS_EXPORT_MAX):
    """The graded rows of one bucket for research, newest first: [ticker, Eastern day, prob, mkt (None: no price
    logged), outcome, kind ("own" or "shadow")]. Corrections are left out; a SEALED bucket is refused (None)."""
    if model in SEALED:
        return None
    lim = max(1, min(int(limit), ROWS_EXPORT_MAX))
    with _lock, _conn() as c:
        c.create_function("etday", 1, _sql_etday, deterministic=True)
        rows = c.execute(
            "SELECT * FROM (SELECT p.ticker t, etday(COALESCE(p.event_ts, p.close_time, p.ts)) d, "
            "COALESCE(p.event_ts, p.close_time, p.ts) o, p.prob prob, p.mkt mkt, p.outcome y, 'own' k "
            "FROM predictions p WHERE p.model=? AND p.graded=1 AND p.outcome IS NOT NULL AND "
            + _not_corrected("p", "p.model") +
            " UNION ALL SELECT s.ticker, etday(COALESCE(p.event_ts, p.close_time, p.ts)), "
            "COALESCE(p.event_ts, p.close_time, p.ts), s.prob, COALESCE(s.mkt, p.mkt), p.outcome, 'shadow' "
            "FROM shadow s JOIN predictions p ON p.ticker = s.ticker WHERE s.model=? AND p.graded=1 "
            "AND p.outcome IS NOT NULL AND " + _not_corrected("s", "s.model") +
            ") ORDER BY o DESC LIMIT ?", (model, model, lim)).fetchall()
    return [[r["t"], r["d"], round(float(r["prob"]), 4), None if r["mkt"] is None else round(float(r["mkt"]), 4),
             int(r["y"]), r["k"]] for r in rows]


def paired_rows(owner, shadows, limit=5000):
    """Per-ticker rows for a paired read: every `owner` prediction that at
    least one of the `shadows` models also logged, with each model's FIRST
    logged figure and its time, the Kalshi price each was logged beside, the
    closing price, the kickoff the logger knew and the settlement. Ungraded
    rows ride along (graded 0) so a read can see what is still to come.

    Built for the registered NFL deep-weight read (research/reports/
    nfl_deep_weight_rule.md): the record's aggregates (/api/sharp) cannot pair
    the drive model with the deep engine game by game, and the read is paired
    per game and clustered by week. A season is a few hundred rows; `limit`
    bounds it anyway (one LEFT JOIN a shadow model, at most four)."""
    shadows = [m for m in shadows if isinstance(m, str) and m][:4]
    if not shadows:
        return []
    cols = ["p.ticker AS ticker", "p.prob AS prob", "p.ts AS ts", "p.mkt AS mkt", "p.close_mkt AS close_mkt",
            "p.close_mkt_ts AS close_mkt_ts", "p.event_ts AS event_ts", "p.close_time AS close_time",
            "p.graded AS graded", "p.outcome AS outcome"]
    joins, have = [], []
    for i, _m in enumerate(shadows):
        cols += [f"s{i}.prob AS s{i}_prob", f"s{i}.ts AS s{i}_ts", f"s{i}.mkt AS s{i}_mkt"]
        joins.append(f"LEFT JOIN shadow s{i} ON s{i}.ticker = p.ticker AND s{i}.model = ?")
        have.append(f"s{i}.prob IS NOT NULL")
    sql = (f"SELECT {', '.join(cols)} FROM predictions p {' '.join(joins)} "
           f"WHERE p.model = ? AND ({' OR '.join(have)}) ORDER BY p.event_ts, p.ticker LIMIT ?")
    with _lock, _conn() as c:
        rows = c.execute(sql, (*shadows, owner, int(limit))).fetchall()
    out = []
    for r in rows:
        d = {k: r[k] for k in ("ticker", "prob", "ts", "mkt", "close_mkt", "close_mkt_ts", "event_ts",
                               "close_time", "graded", "outcome")}
        d["shadow"] = {m: {"prob": r[f"s{i}_prob"], "ts": r[f"s{i}_ts"], "mkt": r[f"s{i}_mkt"]}
                       for i, m in enumerate(shadows) if r[f"s{i}_prob"] is not None}
        out.append(d)
    # Marked, never dropped: the registered read already ran on these rows as logged (CORRECTIONS).
    marks = corrected_tickers()
    for d in out:
        if d["ticker"] in marks:
            d["corrected"] = sorted(marks[d["ticker"]])
    return out


def corrected_tickers():
    """{ticker: {correction id, ...}} for every correction on file (the table, seeded from CORRECTIONS)."""
    out = {}
    with _lock, _conn() as c:
        for r in c.execute("SELECT cid, ticker FROM corrections"):
            out.setdefault(r["ticker"], set()).add(r["cid"])
    return out


def date_mismatches(limit=20):
    """The rows whose ticker names one day and whose logged event start another (more than a day apart, Eastern) --
    the shape of the TEN/JAC misfile, looked for across EVERY bucket so a second one is seen rather than assumed
    absent. SQL scans with a registered function and counts; only the first `limit` rows come back, each saying
    whether a correction already covers it. A row listed here is a candidate, not a verdict: a correction is added
    to CORRECTIONS by hand, with its reason."""
    with _lock, _conn() as c:
        c.create_function("_tkgap", 2, _tkdate_gap, deterministic=True)
        n = c.execute("SELECT COUNT(*) FROM predictions WHERE event_ts IS NOT NULL "
                      "AND _tkgap(ticker, event_ts) > 1").fetchone()[0]
        rows = [{"ticker": r["ticker"], "model": r["model"], "event_ts": r["event_ts"], "ts": r["ts"],
                 "gap_days": r["g"],
                 "corrected": bool(c.execute("SELECT 1 FROM corrections WHERE ticker=? LIMIT 1",
                                             (r["ticker"],)).fetchone())}
                for r in c.execute("SELECT ticker, model, event_ts, ts, _tkgap(ticker, event_ts) AS g FROM predictions "
                                   "WHERE event_ts IS NOT NULL AND _tkgap(ticker, event_ts) > 1 "
                                   "ORDER BY ts LIMIT ?", (int(limit),)).fetchall()]
    return {"n": n, "rows": rows, "rule": "the ticker's date and the logged event start's Eastern date more than one "
                                          "day apart"}


def by_series(model, min_n=30):
    """vs_market split by the ticker's series (the text before its first "-"):
    {series: {n, ready[, model_logloss, market_logloss, edge, model_brier,
    market_brier]}}, the same scores and floor as vs_market. Tennis is six
    tours in one bucket (ATP, WTA, both Challengers, ITF men and women) and a
    tour can lose while the bucket wins (accuracy_gaps.md 13.1); the 13.2
    tennis read takes its tours from here. Sums in SQL: the bucket holds
    tens of thousands of graded rows."""
    sql = ("SELECT substr(ticker, 1, instr(ticker || '-', '-') - 1) AS series, COUNT(*) AS n, "
           "SUM(_ll(prob, outcome)) AS lm, SUM(_ll(mkt, outcome)) AS lk, "
           "SUM((prob - outcome) * (prob - outcome)) AS bm, SUM((mkt - outcome) * (mkt - outcome)) AS bk "
           "FROM (SELECT ticker, prob, mkt, outcome FROM predictions p WHERE model=? AND graded=1 "
           "      AND outcome IS NOT NULL AND mkt IS NOT NULL AND " + _not_corrected("p", "p.model") + " "
           "      UNION ALL "
           "      SELECT s.ticker, s.prob, COALESCE(s.mkt, p.mkt), p.outcome FROM shadow s "
           "      JOIN predictions p ON p.ticker = s.ticker WHERE s.model=? AND p.graded=1 "
           "      AND p.outcome IS NOT NULL AND COALESCE(s.mkt, p.mkt) IS NOT NULL AND "
           + _not_corrected("s", "s.model") + ") "
           "GROUP BY series")
    with _lock, _conn() as c:
        c.create_function("_ll", 2, _ll, deterministic=True)
        rows = c.execute(sql, (model, model)).fetchall()
    out = {}
    for r in rows:
        n = r["n"]
        if n < min_n:
            out[r["series"]] = {"n": n, "ready": False}
            continue
        out[r["series"]] = {"n": n, "ready": True,
                            "model_logloss": round(r["lm"] / n, 4), "market_logloss": round(r["lk"] / n, 4),
                            "edge": round((r["lk"] - r["lm"]) / n, 4),
                            "model_brier": round(r["bm"] / n, 4), "market_brier": round(r["bk"] / n, 4)}
    return out


def results(tickers):
    """{ticker: {"graded": 0/1/2, "outcome": 0/1/None}} for the tickers
    asked about -- how a ledger that files a pick as a Kalshi ticket (the
    college ATS and total picks, cfb_track) reads its settlement."""
    tks = [t for t in tickers if t]
    out = {}
    if not tks:
        return out
    with _lock, _conn() as c:
        for i in range(0, len(tks), 400):
            chunk = tks[i:i + 400]
            qs = ",".join("?" * len(chunk))
            for r in c.execute("SELECT ticker, graded, outcome FROM predictions "
                               f"WHERE ticker IN ({qs})", chunk).fetchall():
                out[r["ticker"]] = {"graded": r["graded"], "outcome": r["outcome"]}
    return out


def _mark(ticker, graded, outcome=None, resolved_ts=None, settle_value=None):
    """graded 1 = yes/no and scored, 2 = dead (void / gone), 3 = settled at a
    scalar VALUE (settle_value, cents): kept as money, excluded from the
    binary record rather than filed as a scratch."""
    with _lock, _conn() as c:
        c.execute("UPDATE predictions SET graded=?, outcome=?, resolved_ts=?, settle_value=? "
                  "WHERE ticker=?",
                  (graded, outcome, resolved_ts, settle_value, ticker))


def resolve_due(limit=150):
    """Grade ungraded predictions whose market has settled. A settled Kalshi
    market carries a decided `result` ('yes'/'no') — that, not its status string,
    is the grade (Kalshi reports settled markets as 'finalized', not 'settled').
    Tickers Kalshi no longer serves (404) or that settle void are marked dead
    (graded=2) so they can't wedge the front of the capped queue forever."""
    import kalshi
    import urllib.error
    now = int(time.time())
    with _lock, _conn() as c:
        due = [r["ticker"] for r in c.execute(
            "SELECT ticker FROM predictions WHERE graded=0 "
            "AND (close_time IS NULL OR close_time <= ?) "
            "ORDER BY close_time IS NULL, close_time LIMIT ?", (now, limit)).fetchall()]
        # EARLY PROBE for game markets. Kalshi closes MLB/NFL markets on a
        # BACKSTOP long after first pitch (72h on game/most prop series, 48h on
        # RBI) -- a legal formality, not the settlement time. Waiting for
        # close_time graded a Tuesday game on Friday, which starved every
        # calibration that feeds on these rows (2,198 prop forecasts sat at
        # zero graded while their markets were settled). Two signals gate the
        # probe, and BOTH must hold, because neither alone is safe:
        #   close_time - 66h <= now  : within 66h of close. On a 72h backstop
        #     that is first pitch + 6h; on RBI's 48h backstop it would open 18
        #     HOURS BEFORE first pitch, which is what the second signal stops.
        #   ts + 6h <= now           : rows are logged pregame on slate day, so
        #     log time + a full game's length means the game has been played.
        # A market probed before settlement just reports itself open and is
        # retried next pass, at the cost of one lookup. Tennis/UFC close at
        # event time, so they are excluded -- probing them early would poll
        # matches that haven't been played.
        # College rows probe off the KICKOFF the logger knew instead: Kalshi's
        # college backstop is 48h (measured 2026-09-06: close_time = kickoff
        # + 48h on every KXNCAAF series), so the 66h window above would open
        # 18 HOURS BEFORE kickoff, and the week board logs its rows on
        # Tuesday, so log-time + 6h says nothing about the game. Five hours
        # after the logged kickoff the game is over; rows without event_ts
        # wait for close_time as before. NFL game rows are the same shape
        # (measured 2026-09-09: KXNFLGAME/SPREAD/TOTAL all close kickoff +
        # 48h, and the slate logs its rows days out), so those that carry a
        # kickoff probe the same way; the 66h rule stays for the old rows
        # that do not.
        early = [r["ticker"] for r in c.execute(
            "SELECT ticker FROM predictions WHERE graded=0 AND close_time > ? AND ("
            "(close_time - 237600 <= ? AND ts + 21600 <= ? "
            " AND (model LIKE 'mlb%' OR model LIKE 'nfl%')"
            " AND NOT (model LIKE 'nfl%' AND event_ts IS NOT NULL)) "
            "OR ((model LIKE 'cfb%' OR model LIKE 'nfl%') "
            "    AND event_ts IS NOT NULL AND event_ts + 18000 <= ?)) "
            "ORDER BY close_time LIMIT ?", (now, now, now, now, limit)).fetchall()]
        due += early
        early = set(early)
    graded = 0
    for tk in due:
        try:
            m = kalshi.get_market(tk)
        except urllib.error.HTTPError as e:
            if getattr(e, "code", None) == 404:      # market delisted -> never gradable
                _mark(tk, 2)
            continue                                 # other HTTP errors: retry later
        except Exception:
            continue                                 # transient (network) -> retry
        status = (m.get("status") or "").lower()
        result = (m.get("result") or "").lower()     # get_market already lower-cases
        if result in ("yes", "no"):
            _mark(tk, 1, 1 if result == "yes" else 0, now)
            graded += 1
        elif result == "scalar" or m.get("settlement_value") is not None:
            _mark(tk, 3, None, now, settle_value=m.get("settlement_value"))
            graded += 1
        elif (status in ("finalized", "settled", "determined", "closed")
              and result not in ("yes", "no") and tk not in early):
            # Settled void / scratched -> abandon. But NEVER on an early probe:
            # before close_time a result-less "closed" can be a market caught
            # mid-settlement (or a suspended game), and graded=2 is permanent.
            # Past close_time the same state really does mean scratched.
            _mark(tk, 2)
    return graded


def status():
    with _lock, _conn() as c:
        rows = c.execute(
            "SELECT model, COUNT(*) n, "
            "COALESCE(SUM(CASE WHEN graded=1 THEN 1 ELSE 0 END),0) g, "
            "COALESCE(SUM(CASE WHEN graded=2 THEN 1 ELSE 0 END),0) dead "
            "FROM predictions GROUP BY model").fetchall()
        shadow = c.execute(
            "SELECT s.model AS model, COUNT(*) n, "
            "COALESCE(SUM(CASE WHEN p.graded=1 THEN 1 ELSE 0 END),0) g, "
            "COALESCE(SUM(CASE WHEN p.graded=2 THEN 1 ELSE 0 END),0) dead "
            "FROM shadow s LEFT JOIN predictions p ON p.ticker = s.ticker "
            "GROUP BY s.model").fetchall()
    # "logged" excludes abandoned (delisted/void) markets so the count reflects
    # predictions that can actually graduate to a grade.
    out = {r["model"]: {"logged": r["n"] - r["dead"], "graded": r["g"],
                        "abandoned": r["dead"]} for r in rows}
    for r in shadow:
        out[r["model"]] = {"logged": r["n"] - r["dead"], "graded": r["g"],
                           "abandoned": r["dead"], "shadow": True}
    # rows a correction takes out of every summary (still counted above as logged: the row exists)
    with _lock, _conn() as c:
        fixed = c.execute(
            "SELECT model, COUNT(*) AS n FROM (SELECT p.model AS model FROM predictions p WHERE NOT ("
            + _not_corrected("p", "p.model") + ") UNION ALL SELECT s.model FROM shadow s WHERE NOT ("
            + _not_corrected("s", "s.model") + ")) GROUP BY model").fetchall()
    for r in fixed:
        if r["model"] in out:
            out[r["model"]]["corrected"] = r["n"]
    return out


# ---- Harvest: piggyback on the sims' (cached) boards -----------------------
def _harvest_tennis():
    """Pre-match rows only (research/reports/accuracy_gaps.md 13.1, agreed with a
    Fable agent): the logged figure is the board's confidence BLEND of the model
    and Kalshi's price (tennis_prices: w x model + (1 - w) x market), so a match
    first seen in play filed a live price as a pre-match number. `in_play` is
    Kalshi's scheduled start passed. The PURE model figure goes beside the blend
    to the shadow bucket "tennis_model", so the record can tell the model's
    skill from the market's."""
    import tennis_prices
    board = tennis_prices.board() or {}
    rows, pure = [], []
    for m in board.get("matches", []):
        # a match without a readable start proves nothing pre-match (the rule in
        # book_row, _carry_row and mx_record): `in_play` reads False for it
        if m.get("in_play") or not m.get("start_epoch"):
            continue
        ct = m.get("close_epoch") or m.get("close_time")
        for side in ("a", "b"):
            p = m.get(side) or {}
            # Log the RAW model number, not the calibrated one (avoids feedback).
            fair = p.get("fair_win_raw", p.get("fair_win"))
            mk = p.get("mkt_win")
            if p.get("ticker") and fair is not None:
                mkt = (mk / 100.0) if mk is not None else None
                rows.append((p["ticker"], fair / 100.0, ct, mkt))
                if p.get("model_win") is not None:
                    pure.append((p["ticker"], p["model_win"] / 100.0, ct, mkt))
    n = log_many("tennis", rows)
    if pure:
        log_shadow("tennis_model", pure)
    return n


# The registered UFC headline test's bucket (research/data/ufc_headline/
# prereg.json): one row per FIGHT, the model's figure and Kalshi's de-vigged MID
# frozen together at the first look where both fighters' books are usable.
UFC_REG = "ufc_reg"
# Buckets whose graded comparison is a REGISTERED read: the record shows their
# counts only, never a running score, until the read (/api/sharp).
SEALED = {UFC_REG: "the registered UFC headline test: counts only until its read "
                   "(research/data/ufc_headline/prereg.json)"}
# A bucket whose meaning changed: what the record page says beside it.
NOTES = {"ufc": "rows before 2026-12-03 hold the ~0.1 model/market blend the page then showed; from that date the "
                "fight model's own figure (the headline became Kalshi's price). Neither this running score nor "
                "ufc_model's is the registered headline test (ufc_reg: Kalshi's MID, one row per fight)",
         "ufc_model": "the fight model's own figure against the de-vigged asks at first sighting -- close to, but "
                      "not, the registered headline test (ufc_reg: Kalshi's MID at the first usable look, one row "
                      "per fight, read once at 300)",
         "ufc_dist": "the fight simulator's P(goes the distance) against Kalshi's mid at first sighting: descriptive, "
                     "not a registered test; nothing reads it to move a number (ufc_distance_log)"}


def _harvest_ufc():
    import ufc_sim
    import ufc_prices
    board = ufc_sim.board()
    if not board:
        return 0
    ufc_prices.attach(board)
    rows, pure, reg = [], [], []
    now = time.time()
    for bt in board.get("bouts", []):
        if not bt.get("pre_fight"):
            continue                # started, or no known start: attach priced nothing
        for side in ("a", "b"):
            f = bt.get(side) or {}
            mk = f.get("mkt_win")
            # Pre-fight only (accuracy_gaps.md 13.1): Kalshi's UFC close_time is an
            # administrative backstop weeks after the card (_event_ts), so the
            # card's day off the ticker -- midnight ET of fight night -- is the
            # cutoff; a fight first seen on its own card day is not logged.
            ev = _event_ts(f.get("ticker"))
            if f.get("ticker") and f.get("win_pct") is not None and ev and now < ev:
                mkt = (mk / 100.0) if mk is not None else None
                # Since 2026-12-03 the headline is Kalshi's own price (ufc_prices.
                # MODEL_WEIGHT 0), so the bucket logs the MODEL's figure -- the
                # record grades the model, never the headline, as NBA/NHL/soccer
                # do. Rows before that date hold the old ~0.1 blend. The cutoff
                # rides as the fifth element, so the closing snapshot stops there.
                rows.append((f["ticker"], f["win_pct"] / 100.0, f.get("close_time"), mkt, ev))
                pure.append((f["ticker"], f["win_pct"] / 100.0, f.get("close_time"), mkt, ev))
        # the registered test: one side per fight (the smaller ticker), only off
        # two usable books, both figures in ONE row at ONE moment (first write wins)
        sides = [bt.get(x) or {} for x in ("a", "b")]
        if all(x.get("headline_src") == "kalshi" and x.get("ticker") and x.get("mkt_mid") is not None
               and x.get("win_pct") is not None for x in sides):
            f = min(sides, key=lambda x: x["ticker"])
            ev = _event_ts(f["ticker"])
            if ev and now < ev:
                reg.append((f["ticker"], f["win_pct"] / 100.0, f.get("close_time"), f["mkt_mid"] / 100.0, ev))
    n = log_many("ufc", rows)
    if pure:
        log_shadow("ufc_model", pure)
    if reg:
        log_shadow(UFC_REG, reg)
    return n


_HARVESTERS = (_harvest_tennis, _harvest_ufc, _harvest_carried)


def harvest():
    total = 0
    for h in _HARVESTERS:
        try:
            total += h()
        except Exception:
            continue
    return total


_started = False


def _loop(interval):
    # RESOLVE FIRST, SLEEP AFTER. The loop used to sleep its full interval
    # before doing anything, so a short-lived process -- the common case for a
    # locally run app that is opened, used and closed -- never graded a single
    # prediction. That is how MLB sat at 120 logged, 0 graded while its
    # calibration starved: every open finished before the first 15-minute
    # alarm. Grading work that is already due should not wait behind a timer.
    while True:
        try:
            harvest()
        except Exception as _e:
            errlog.note("PRED-loop", _e)
        try:
            snapshot_closes()
        except Exception as _e:
            errlog.note("PRED-loop-3", _e)
        try:
            resolve_due()
        except Exception as _e:
            errlog.note("PRED-loop-2", _e)
        time.sleep(interval)


def start(interval=900):
    """Background harvest + resolve loop. Boards are cached, so harvesting is
    cheap; resolving is a handful of Kalshi lookups. Runs once per process."""
    global _started
    if _started:
        return
    _started = True
    init_db()
    threading.Thread(target=_loop, args=(interval,), daemon=True).start()
