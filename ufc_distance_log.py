"""Kalshi's "goes the distance" price, kept before every fight (2026-12-03).

The outside review's last ask: two underdogs can share a 35% win chance and be different DraftKings picks -- one
likely stopped in round one (5.3 real points as a loser), one likely to score for 25 minutes (49.1 in a five-round
decision). Kalshi's KXUFCDISTANCE price already beat the fight simulator's distance figure on 85 settled fights
(research/reports/ufc_deep_dive.md B.4: log loss 0.586 vs 0.671), but nothing kept it before the fight, so no
duration model could ever be fitted or tested on it. From now every recorder pass (ten minutes) stores, for each
bout provably ahead (ufc_sim.pre_fight), the distance market's bid, ask, mid and depth beside the simulator's own
P(decision), timestamped, in its own table (`ufc_dist_log`, SQL reads only). The first look of each market also goes
to the prediction record as bucket `ufc_dist` (the simulator's figure, Kalshi's mid beside it), graded off
Kalshi's settlement like every bucket -- plan item 10's shadow record.

Nothing reads these to change a number: a duration term in the DraftKings projection is a model change for a test
written before its numbers, on cards logged here.
"""
import time

import errlog

TABLE = "ufc_dist_log"
SERIES = "KXUFCDISTANCE"
# A quote is stored when its bid or ask MOVED, or an hour after the last one kept (a heartbeat that shows the
# book was read and had not moved); rows older than KEEP_DAYS go. Every ten minutes unchanged would be ~1M rows a
# year in the main store (Fable's review): the crypto recorder's lesson, a read that grows with a table.
HEARTBEAT_S = 3600
KEEP_DAYS = 60
# Kalshi's budget (2026-12-04). The series read is a LIST read -- 50 of the IP's 600 tokens (research/reports/
# crypto_rate.md) -- shared with every board this server reads, and in its first day it was refused 429 fourteen
# times (UFCDIST-tick) while the UFC page's market map was refused eight (UFCP-market-map). A quote read every ten
# minutes days before a card buys nothing the hourly heartbeat does not, so: every pass from NEAR_S before the
# card's next first bell, at most every FAR_EVERY_S before that, and nothing for COOL_S after a 429.
NEAR_S = 6 * 3600
FAR_EVERY_S = 1800
COOL_S = 1800
_PACE = {"read": 0.0, "cool_until": 0.0}


def _due(board, now):
    """Whether this pass reads Kalshi's distance series (see NEAR_S): never while cooling down from a 429; every
    pass when a bout still ahead starts within NEAR_S; else once FAR_EVERY_S has passed since the last read."""
    if now < _PACE["cool_until"]:
        return False
    ahead = [bt.get("start_ts") for bt in (board or {}).get("bouts") or []
             if isinstance(bt.get("start_ts"), (int, float)) and bt["start_ts"] > now]
    if ahead and min(ahead) - now <= NEAR_S:
        return True
    return now - _PACE["read"] >= FAR_EVERY_S


def _ensure():
    import store
    with store._lock, store._conn() as c:
        c.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            ticker TEXT, event_key TEXT, fight TEXT, ts INTEGER, start_ts INTEGER,
            bid REAL, ask REAL, mid REAL, vol REAL, oi REAL, sim_dec REAL,
            PRIMARY KEY (ticker, ts))""")
        c.execute(f"CREATE INDEX IF NOT EXISTS ix_{TABLE}_ts ON {TABLE}(ts)")


def rows_for(board, markets, now=None):
    """[(row dict)] for the bouts provably ahead that Kalshi lists a distance market for."""
    import kalshi_mlb
    import ufc_combo
    import ufc_sim
    now = time.time() if now is None else now
    by_ek = {}
    for m in markets or []:
        et = m.get("event_ticker") or ""
        ek = et.split("-", 1)[1] if "-" in et else None
        if ek:
            by_ek[ek] = m
    out = []
    for bt in (board or {}).get("bouts") or []:
        if not ufc_sim.pre_fight(bt, now):
            continue
        ek = ufc_combo.event_key(bt["a"].get("ticker")) or ufc_combo.event_key(bt["b"].get("ticker"))
        m = by_ek.get(ek) if ek else None
        if not m:
            continue
        q = kalshi_mlb._q(m, "yes") or {}
        out.append({"ticker": m.get("ticker"), "event_key": ek,
                    "fight": f"{bt['a'].get('name')} vs {bt['b'].get('name')}", "ts": int(now),
                    "start_ts": bt.get("start_ts"), "bid": q.get("bid"), "ask": q.get("ask"),
                    "mid": q.get("mid") if q.get("bid") is not None else None,
                    "vol": q.get("vol"), "oi": q.get("oi"),
                    "sim_dec": (bt.get("method") or {}).get("dec"), "believable": ufc_combo.believable(q),
                    "close_time": m.get("close_time")})
    return out


def tick(now=None):
    """One pass: store each pre-fight distance quote that moved (or an hourly heartbeat), and each market's first
    sighting in the record. Returns how many quotes were stored."""
    try:
        import kalshi
        import predlog
        import store
        import ufc_combo
        board = ufc_combo._board()
        if not board:
            return 0
        t_pass = time.time() if now is None else now
        if not _due(board, t_pass):
            return 0
        _PACE["read"] = t_pass
        try:
            markets = ufc_combo._series(SERIES)
        except Exception as e:
            if getattr(e, "code", None) == 429:          # kalshi._get_json already retried twice: stand back
                _PACE["cool_until"] = t_pass + COOL_S
            raise
        rows = rows_for(board, markets, now=now)
        if not rows:
            return 0
        _ensure()
        t0 = rows[0]["ts"]
        with store._lock, store._conn() as c:
            qs = ",".join("?" * len(rows))
            last = {x["ticker"]: x for x in c.execute(
                f"SELECT ticker, bid, ask, MAX(ts) AS ts FROM {TABLE} WHERE ticker IN ({qs}) GROUP BY ticker",
                [r["ticker"] for r in rows]).fetchall()}
            keep = [r for r in rows if r["ticker"] not in last
                    or (last[r["ticker"]]["bid"], last[r["ticker"]]["ask"]) != (r["bid"], r["ask"])
                    or r["ts"] - last[r["ticker"]]["ts"] >= HEARTBEAT_S]
            c.executemany(f"INSERT OR IGNORE INTO {TABLE} (ticker, event_key, fight, ts, start_ts, bid, ask, mid, "
                          "vol, oi, sim_dec) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          [(r["ticker"], r["event_key"], r["fight"], r["ts"], r["start_ts"], r["bid"], r["ask"],
                            r["mid"], r["vol"], r["oi"], r["sim_dec"]) for r in keep])
            c.execute(f"DELETE FROM {TABLE} WHERE ts < ?", (int(t0 - KEEP_DAYS * 86400),))
        # the record: the simulator's P(decision), Kalshi's mid beside it only off a usable book; pre-fight by the
        # ticker's own day as every UFC row (predlog._event_ts), first write wins
        rec = []
        t = time.time() if now is None else now
        for r in rows:
            ev = predlog._event_ts(r["ticker"])
            if r["sim_dec"] is None or not ev or t >= ev:
                continue
            mkt = (r["mid"] / 100.0) if (r["believable"] and r["mid"] is not None) else None
            rec.append((r["ticker"], r["sim_dec"] / 100.0, kalshi._parse_time(r["close_time"]), mkt, ev))
        if rec:
            predlog.log_many("ufc_dist", rec)
        return len(keep)
    except Exception as e:
        errlog.note("UFCDIST-tick", e)
        return 0


def recent(days=10, bucket_s=1800):
    """The stored quotes of the last `days`, one row per market per `bucket_s` (its last), oldest first -- SQL does
    the thinning; nothing is read whole."""
    import store
    _ensure()
    since = int(time.time() - days * 86400)
    with store._lock, store._conn() as c:
        rows = c.execute(f"""SELECT ticker, event_key, fight, MAX(ts) AS ts, start_ts, bid, ask, mid, vol, oi, sim_dec
                             FROM {TABLE} WHERE ts >= ? GROUP BY ticker, ts / ? ORDER BY ts""",
                         (since, int(bucket_s))).fetchall()
    return [dict(r) for r in rows]
