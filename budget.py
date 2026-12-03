"""The owner's entertainment budget (2026-12-03; the owner's section 18: "respect user-configured entertainment
budgets and spending limits; clearly distinguish historical, simulated, hypothetical, actual entry fees, actual
winnings, real financial performance; never automatically enter contests, place bets, increase stakes, or recommend
chasing losses").

DISPLAYED, never enforced against DraftKings or Kalshi: Vigil places nothing. No code in the app enters a contest,
submits a lineup or sends an order (tests/guards_auto_budget.py greps the tracked code for it), so a limit here can
only be shown. The owner types two limits on the DFS view -- a WEEKLY budget and a PER-SLATE budget, in dollars --
kept in one small JSON file beside the ledger database (vigil_budget.json: gitignored, read by no workflow, sent
nowhere; the route refuses the automation token).

Against them, the REAL money the app has a record of this week -- Monday 00:00 to the next Monday 00:00, Mountain
time (America/Denver, so a week across a clock change runs 167 or 169 hours):
  * the bet log (store's bets table): what the owner typed as a real bet or entry, dated when he typed it; a voided one
    refunds its stake and is not counted;
  * his DraftKings entries read off his own standings exports on the PC (dfs_learn's private view, deep store
    dfs_mine_view), dated by the contest's start, fees and winnings as DraftKings' payout table gives them.
The same DFS entry can be in both (typed, and later read off its export), so DFS spend is the LARGER of the two,
never their sum: exact when either source holds every entry, an undercount when some typed entries and some
exported ones are different entries (the card says so).

What is left is the weekly budget less what was spent. A result never moves it: a win adds no room and a loss adds
none either. A budget that grew after a win, or a screen that suggested entering more after a loss, is exactly what
the owner's rule forbids.

PAPER is shown apart and never counted: Pick 6 paper entries (pick6_ledger) and crypto paper positions
(crypto_terminal's cx_paper), each by its own date in the same week. Simulated figures (the boards' EV and ROI) are
never summed here.

The warning: `check` is the one rule (static/budget.js mirrors it line for line and a guard runs both on the same
cases). Money is compared in whole cents -- a fee rounds half up to the cent, as the page's Math.round does -- so
the server and the page never disagree on a limit by a float's last digit.

Every read is an SQL sum over the week's rows (never a fetchall); the exports' view is one small dict reduced once
per version, per process. Pure Python.
"""
import contextlib
import datetime as _dt
import json
import math
import os
import sqlite3
import threading
import time

import clock
import errlog

VERSION = 1
MAX_DOLLARS = 1_000_000          # a typed limit above this is a typo, refused
_MINE_LOCK = threading.Lock()
_MINE_CACHE = {"stamp": None, "rows": []}    # the exports' view, reduced: [(start_ts or None, fees, won, n)]
_UNSET = object()

WHAT = {
    "real": "REAL MONEY: what you typed in the bet log and what your DraftKings exports show you entered.",
    "paper": "PAPER: Pick 6 paper entries and crypto paper positions. No money moved; never counted against the "
             "budget.",
    "rule": "DFS counts the larger of the DFS stakes you typed in the bet log and the fees in your DraftKings "
            "exports, so one entry is not counted twice within a week. If some of each are different entries, the "
            "real figure is higher than shown. A typed bet is dated when you typed it and an export by its "
            "contest's start, so an entry typed on Sunday for a Monday-night contest can count in both weeks "
            "(an overcount: the budget reads tighter, never looser).",
    "left": "What is left is your weekly budget less what you spent. A result never changes it: a win adds no "
            "room and a loss adds none either.",
    "never": "Your own limit, shown beside every Build and entries count on this view. Vigil places nothing: it "
             "never enters a contest, submits a lineup or sends an order, so nothing here is enforced anywhere "
             "else. Kept on the server only, never in git and never sent anywhere.",
    "per_slate": "The per-slate budget is checked against the entries you are about to build (entries x fee); "
                 "the bet log does not say which slate a typed entry was for.",
}


# ---- the settings file -------------------------------------------------------------------------------------------
def path():
    """vigil_budget.json beside the ledger database (on Render's disk with it); VIGIL_BUDGET_PATH overrides."""
    explicit = os.environ.get("VIGIL_BUDGET_PATH")
    if explicit:
        return explicit
    import store
    return os.path.join(os.path.dirname(os.path.abspath(store.DB_PATH)), "vigil_budget.json")


def _amount(v, name):
    """A typed dollar limit: None or "" clears it; 0 is a real limit (nothing this week); negative, not a number,
    infinite or above MAX_DOLLARS is refused. Kept to the cent."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        raise ValueError(f"{name} must be a dollar amount")
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a dollar amount")
    if not math.isfinite(x) or x < 0:
        raise ValueError(f"{name} must be 0 or more dollars")
    if x > MAX_DOLLARS:
        raise ValueError(f"{name} must be at most ${MAX_DOLLARS:,}")
    return _cents(x) / 100.0


def load_settings():
    """{"weekly", "per_slate", "updated_ts"}; a missing or unreadable file is no budget (each None)."""
    out = {"weekly": None, "per_slate": None, "updated_ts": None}
    try:
        with open(path(), encoding="utf-8") as fh:
            d = json.load(fh)
    except FileNotFoundError:
        return out
    except (OSError, ValueError) as e:
        errlog.note("BUDGET-read", e)
        return out
    for k in ("weekly", "per_slate"):
        try:
            out[k] = _amount(d.get(k), k)
        except ValueError as e:
            errlog.note("BUDGET-bad", e)
    out["updated_ts"] = d.get("updated_ts") if isinstance(d.get("updated_ts"), int) else None
    return out


def save_settings(weekly, per_slate, now=None):
    """Write both limits (atomically: a temp file renamed into place). Raises ValueError on a bad amount."""
    rec = {"version": VERSION, "weekly": _amount(weekly, "weekly budget"),
           "per_slate": _amount(per_slate, "per-slate budget"), "updated_ts": int(now if now is not None else time.time())}
    p = path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh)
    os.replace(tmp, p)
    return {k: rec[k] for k in ("weekly", "per_slate", "updated_ts")}


# ---- the week, in Mountain time ---------------------------------------------------------------------------------
def week_bounds(now=None):
    """(start_ts, end_ts, label) of the owner's week holding `now`: Monday 00:00 to the next Monday 00:00 in
    Mountain time. Built from local dates, so a week across a clock change is 167 or 169 hours, never 168 hours
    shifted by one."""
    t = _dt.datetime.fromtimestamp(time.time() if now is None else float(now), clock.MT)
    monday = t.date() - _dt.timedelta(days=t.weekday())
    nxt = monday + _dt.timedelta(days=7)
    s = _dt.datetime(monday.year, monday.month, monday.day, tzinfo=clock.MT)
    e = _dt.datetime(nxt.year, nxt.month, nxt.day, tzinfo=clock.MT)
    sun = nxt - _dt.timedelta(days=1)
    label = f"Mon {monday.strftime('%b')} {monday.day} to Sun {sun.strftime('%b')} {sun.day}, Mountain time"
    return int(s.timestamp()), int(e.timestamp()), label


# ---- money in whole cents ---------------------------------------------------------------------------------------
def _cents(x):
    """Dollars to whole cents, half UP (the page's Math.round does the same for every amount here, all >= 0)."""
    return int(math.floor(float(x) * 100.0 + 0.5))


def usd(c):
    """Whole cents as the page prints them: $1,234.50 (the page's toLocaleString en-US with two decimals)."""
    sign = "-" if c < 0 else ""
    return f"{sign}${abs(c) / 100.0:,.2f}"


def _entries(n):
    return f"{n} entr{'y' if n == 1 else 'ies'}"


def check(weekly, per_slate, spent, n=None, fee=None):
    """The one warning rule. `weekly`, `per_slate`: the typed limits in dollars (None = not set); `spent`: this
    week's recorded real spend in dollars; `n`, `fee`: the entries about to be built and the contest's fee (None
    where a control has no count, as Build on the PC). Returns {"level": "none" | "ok" | "over", "lines": [...],
    "planned": dollars or None}. "over" when the week's spend has reached the weekly budget, or the planned
    entries pass the per-slate budget or would take the week past the weekly one. The lines state amounts only:
    nothing here suggests entering more, or less, or anything after a result."""
    w = None if weekly is None else _cents(weekly)
    ps = None if per_slate is None else _cents(per_slate)
    sp = _cents(spent or 0)
    nn = int(n) if n is not None and int(n) > 0 else None
    fc = _cents(fee) if fee is not None and float(fee) > 0 else None
    planned = nn * fc if nn and fc else None
    if w is None and ps is None:
        return {"level": "none", "lines": [], "planned": None if planned is None else planned / 100.0}
    over, lines = False, []
    if w is not None and sp >= w:
        over = True
        lines.append(f"This week's recorded real entries ({usd(sp)}) have reached your weekly budget ({usd(w)}).")
    if planned is not None and ps is not None and planned > ps:
        over = True
        lines.append(f"{_entries(nn)} at {usd(fc)} is {usd(planned)}, over your per-slate budget ({usd(ps)}).")
    if planned is not None and w is not None and sp < w and sp + planned > w:
        over = True
        lines.append(f"{_entries(nn)} at {usd(fc)} is {usd(planned)}; with this week's {usd(sp)} that is "
                     f"{usd(sp + planned)}, over your weekly budget ({usd(w)}).")
    if not over:
        bits = []
        if planned is not None:
            bits.append(f"{_entries(nn)} at {usd(fc)} is {usd(planned)}")
        bits.append(f"this week {usd(sp)} of {usd(w)}" if w is not None else f"per-slate budget {usd(ps)}")
        s = " · ".join(bits) + "."
        lines.append(s[0].upper() + s[1:])
    return {"level": "over" if over else "ok", "lines": lines, "planned": None if planned is None else planned / 100.0}


# ---- what the app has a record of -------------------------------------------------------------------------------
def _table(c, name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def typed_week(start, end):
    """The bet log's real bets typed in [start, end): SQL sums. A void refunds its stake (not counted). The
    settled net is the ledger's own figure (fees in where it knows the price)."""
    import store
    with contextlib.closing(store._conn()) as c:
        if not _table(c, "bets"):
            return typed_week_empty()
        r = c.execute("""
            SELECT COUNT(*), COALESCE(SUM(stake), 0),
                   COALESCE(SUM(CASE WHEN kind = 'dfs' THEN stake END), 0),
                   COALESCE(SUM(CASE WHEN kind = 'dfs' THEN 1 ELSE 0 END), 0),
                   COALESCE(SUM(CASE WHEN COALESCE(status, 'open') = 'open' THEN 1 ELSE 0 END), 0),
                   COALESCE(SUM(CASE WHEN status IN ('won', 'lost') THEN 1 ELSE 0 END), 0),
                   COALESCE(SUM(CASE WHEN status IN ('won', 'lost') THEN pnl END), 0),
                   COALESCE(SUM(CASE WHEN status IN ('won', 'lost') AND kind = 'dfs' THEN pnl END), 0)
              FROM bets
             WHERE created_at >= ? AND created_at < ? AND COALESCE(status, 'open') != 'void'""",
                      (int(start), int(end))).fetchone()
    return {"n": int(r[0]), "stake": round(float(r[1]), 2), "dfs_stake": round(float(r[2]), 2), "dfs_n": int(r[3]),
            "open": int(r[4]), "settled": int(r[5]), "net": round(float(r[6]), 2), "dfs_net": round(float(r[7]), 2),
            "other_net": round(float(r[6]) - float(r[7]), 2)}


def _start_ts(s):
    if not s:
        return None
    try:
        d = _dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=_dt.timezone.utc)
    return int(d.timestamp())


def _mine_rows(view):
    return [(_start_ts(c.get("starts")), float(c.get("fees") or 0.0),
             None if c.get("won") is None else float(c["won"]), int(c.get("n") or 0))
            for c in (view or {}).get("contests") or []]


def _exports_rows():
    """The exports' view reduced to one row a contest, re-read only when its file changes (per process)."""
    import deep_cache
    import dfs_learn
    age = deep_cache.age(dfs_learn.MINE_VIEW_KEY)
    if age is None:
        return []
    stamp = int(time.time() - age)
    with _MINE_LOCK:
        if _MINE_CACHE["stamp"] is not None and abs(_MINE_CACHE["stamp"] - stamp) <= 1:
            return _MINE_CACHE["rows"]
    view, _ts = dfs_learn.load_mine()
    rows = _mine_rows(view)
    with _MINE_LOCK:
        _MINE_CACHE.update(stamp=stamp, rows=rows)
    return rows


def exports_week(start, end, rows):
    """The owner's DraftKings entries read off his exports, contests starting in [start, end)."""
    fees, won, n, contests, unknown, undated = 0.0, 0.0, 0, 0, 0, 0
    for st, f, w, k in rows:
        if st is None:
            undated += 1
            continue
        if not (start <= st < end):
            continue
        contests += 1
        n += k
        fees += f
        if w is None:
            unknown += 1
        else:
            won += w
    return {"contests": contests, "entries": n, "fees": round(fees, 2), "won": round(won, 2),
            "net": round(won - fees, 2) if not unknown else None, "without_payouts": unknown,
            "undated": undated}


def paper_week(start, end):
    """PAPER in [start, end): Pick 6 paper entries (one-pick saves excluded: they carry no stake) and crypto
    paper positions. Never counted against the budget."""
    out = {"pick6": {"entries": 0, "stake": 0.0, "settled_pnl": 0.0},
           "crypto": {"positions": 0, "cost": 0.0}}
    import store
    try:
        with contextlib.closing(store._conn()) as c:
            if _table(c, "pick6_entries"):
                r = c.execute("""
                    SELECT COUNT(*), COALESCE(SUM(stake), 0),
                           COALESCE(SUM(CASE WHEN status = 'settled' THEN pnl END), 0)
                      FROM pick6_entries
                     WHERE created_at >= ? AND created_at < ? AND COALESCE(entry_type, '') != 'single'""",
                              (int(start), int(end))).fetchone()
                out["pick6"] = {"entries": int(r[0]), "stake": round(float(r[1]), 2),
                                "settled_pnl": round(float(r[2]), 2)}
    except sqlite3.Error as e:
        errlog.note("BUDGET-pick6", e)
    try:
        import crypto_terminal
        p = crypto_terminal._db_path()
        if os.path.exists(p):
            with contextlib.closing(sqlite3.connect(p, timeout=5)) as c:      # reads only (two sums)
                if _table(c, crypto_terminal.PAPER_TABLE):
                    r = c.execute(f"""SELECT COUNT(*), COALESCE(SUM(entry_c * qty + entry_fee_c), 0)
                                        FROM {crypto_terminal.PAPER_TABLE}
                                       WHERE entry_ts >= ? AND entry_ts < ?""", (start, end)).fetchone()
                    out["crypto"] = {"positions": int(r[0]), "cost": round(float(r[1]) / 100.0, 2)}
    except sqlite3.Error as e:
        errlog.note("BUDGET-crypto", e)
    return out


def summary(now=None, export_rows=_UNSET):
    """Everything the budget card shows, for this week. `export_rows` (tests): the exports' rows as _mine_rows
    gives them; by default the private view's."""
    start, end, label = week_bounds(now)
    st = load_settings()
    unread = []
    try:
        typed = typed_week(start, end)
    except sqlite3.Error as e:
        errlog.note("BUDGET-bets", e)
        typed, unread = typed_week_empty(), ["the bet log"]
    if export_rows is _UNSET:
        try:
            export_rows = _exports_rows()
        except Exception as e:            # the private view unreadable: the typed record still stands, and says so
            errlog.note("BUDGET-exports", e)
            export_rows, unread = [], unread + ["your DraftKings exports"]
    ex = exports_week(start, end, export_rows)
    dfs_source = "exports" if ex["fees"] > typed["dfs_stake"] else "typed"
    dfs_spent = max(ex["fees"], typed["dfs_stake"])
    spent = round(typed["stake"] - typed["dfs_stake"] + dfs_spent, 2)
    dfs_net = ex["net"] if dfs_source == "exports" else typed["dfs_net"]
    net = None if dfs_net is None else round(typed["other_net"] + dfs_net, 2)
    w = st["weekly"]
    left = None if w is None else max(0, _cents(w) - _cents(spent)) / 100.0
    return {"settings": st, "week": {"start": start, "end": end, "label": label},
            "real": {"spent": spent, "left": left, "net_settled": net, "typed": typed, "exports": ex,
                     "dfs_source": dfs_source, "dfs_spent": round(dfs_spent, 2), "unread": unread},
            "paper": paper_week(start, end),
            "status": check(w, st["per_slate"], spent),
            "what": WHAT, "ts": int(time.time())}


def typed_week_empty():
    return {"n": 0, "stake": 0.0, "dfs_stake": 0.0, "dfs_n": 0, "open": 0, "settled": 0, "net": 0.0, "dfs_net": 0.0,
            "other_net": 0.0}
