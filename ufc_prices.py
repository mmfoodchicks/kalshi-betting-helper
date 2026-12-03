"""Attach live Kalshi UFC fight prices + model edges to a fight-sim board.

Kalshi lists one market per fighter (KXUFCFIGHT), the yes-subtitle being the
fighter's name. We match each rated fighter to their market and hang the price
and edge (our simulated win % - the market ask) off them.
"""

import unicodedata

import kalshi
import errlog


# Generational suffixes are dropped before any comparison: DraftKings lists
# "Michael Aswell Jr.", ESPN and Kalshi "Michael Aswell", and the exact match
# failed while the last-name fallback read "jr" (ufc_331_receipt.md section 1).
_SUFFIX = {"jr", "sr", "ii", "iii", "iv"}


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    toks = "".join(c for c in s.lower() if c.isalnum() or c == " ").split()
    while len(toks) > 1 and toks[-1] in _SUFFIX:
        toks.pop()
    return " ".join(toks)


def _last(nm):
    return nm.split()[-1] if nm else ""


def _market_map():
    """{normalized fighter name: {cents, ticker, close_time, name}} across all open
    KXUFCFIGHT markets. Ticker + close_time ride along so the prediction logger
    can grade the pick when the fight settles. Keyed by the FULL name only: the
    join to a bout is match_bout's, one Kalshi event at a time. (A last-name
    key over every open card lived here; on 2026-12-05's card it would have
    handed Gabriel Santos the price of Mairon Santos, another bout, on one
    spelling difference -- research/reports/ufc_deep_dive.md C.3.)"""
    out, cursor = {}, ""
    for _ in range(6):
        url = f"{kalshi.BASE}/markets?series_ticker=KXUFCFIGHT&status=open&limit=1000"
        if cursor:
            url += f"&cursor={cursor}"
        try:
            d = kalshi._get_json(url)
        except Exception as e:
            # the combo path ledgered this same refusal as UFCC-fights while
            # the board's own read broke out of the loop in silence
            errlog.note("UFCP-market-map", e)
            break
        for m in d.get("markets", []):
            nm = _norm(m.get("yes_sub_title"))
            cents = kalshi._cents(m.get("yes_ask_dollars"))
            if nm and cents is not None:
                out[nm] = {"cents": cents, "ticker": m.get("ticker"), "name": nm,
                           "close_time": kalshi._parse_time(m.get("close_time"))}
        cursor = d.get("cursor") or ""
        if not cursor:
            break
    return out


def events_of(mmap):
    """{event key: [(name, rec), (name, rec)]} from a name-keyed market map:
    the two fighter markets of one Kalshi event (KXUFCFIGHT-26DEC05RILSAN-RIL
    and -SAN share "26DEC05RILSAN"). A map that still carries last-name keys
    (ufc_combo.markets keeps them for older callers) is read by ticker, each
    market once, under its fullest name."""
    by_tk = {}
    for key, rec in (mmap or {}).items():
        tk = (rec or {}).get("ticker")
        if not tk:
            continue
        nm = rec.get("name") or key
        if tk not in by_tk or len(nm) > len(by_tk[tk][0]):
            by_tk[tk] = (nm, rec)
    out = {}
    for tk, (nm, rec) in by_tk.items():
        parts = tk.split("-")
        if len(parts) >= 3:
            out.setdefault(parts[1], []).append((nm, rec))
    return out


def match_bout(name_a, name_b, events):
    """(rec_a, rec_b, how) for one bout: the Kalshi EVENT whose two fighter
    markets are these two fighters. `how` is "exact" (both full names), "last"
    (at least one side matched by last name, inside that one event) or None.

    Both sides must match the same event, so the two prices de-vigged together
    are always one fight's. A last name is only ever compared inside an event,
    never across the open cards; an event whose two markets share a last name
    is matched by full name or not at all; and a bout that two events fit by
    last name is ambiguous and stays unpriced -- no price beats a wrong one,
    because the record is keyed on the ticker."""
    na, nb = _norm(name_a), _norm(name_b)
    if not na or not nb:
        return None, None, None
    exact, loose = [], []
    for ek, sides in (events or {}).items():
        if len(sides) != 2:
            continue
        hits = []
        for (x, rx), (y, ry) in ((sides[0], sides[1]), (sides[1], sides[0])):
            ea, eb = na == x, nb == y
            if (ea or _last(na) == _last(x)) and (eb or _last(nb) == _last(y)):
                hits.append((ea and eb, rx, ry))
        full = [h for h in hits if h[0]]
        if full:
            exact.append((full[0][1], full[0][2]))
        elif len(hits) == 1:
            loose.append((hits[0][1], hits[0][2]))
    if len(exact) == 1:
        return exact[0][0], exact[0][1], "exact"
    if not exact and len(loose) == 1:
        return loose[0][0], loose[0][1], "last"
    return None, None, None


def _model_weight_cap():
    """How much weight our fighter model may take over the market, given how much
    it has actually PROVEN on graded outcomes.

    Fight history alone used to buy self-trust: with 20 logged fights the blend
    handed the model ~83% weight against a liquid market, even though it had never
    been scored against a single result. Sample size measures how much we know
    about the FIGHTERS, not whether our rating of them beats the book — those are
    different things, and only the second justifies fading a price.

    The number is MEASURED, not guessed: ufc_backtest replays past cards
    point-in-time and fits the model/market blend that minimises log-loss;
    model_trust persists it and shrinks it toward a cautious default until the
    sample earns it. Using the fitted weight (rather than "more history -> more
    trust") is the whole point — UFC has plenty of history and the fit came back
    at 0.05, because the model loses to the close.

    Falls back to accruing graded outcomes when nothing has been measured yet.
    Nothing here changes a model number; it only decides how far we're willing to
    depart from the market before we've earned it."""
    try:
        import model_trust
        measured = (model_trust.load().get("weights") or {}).get("ufc")
        if measured:
            return model_trust.weight("ufc")
    except Exception as _e:
        errlog.note("UFCP-model_weight_cap", _e)
    try:
        import calibrate
        n = calibrate._params("ufc")[-1]      # (t, q0, b, n): a 3-name unpack raised, so n read 0
    except Exception:
        n = 0
    # Market-leaning like model_trust._DEFAULT, for the same reason: this
    # branch only runs when nothing has been MEASURED, and graded-pick count
    # alone must not buy trust (the old curve here started at half weight and
    # climbed to 0.85 on count -- the exact "more history -> more trust"
    # mistake the measured path exists to kill). Count accrues a little
    # headroom; the fit decides the rest.
    return 0.20 + 0.15 * min(1.0, (n or 0) / 300.0)


def attach(board):
    """Mutate the board: add kalshi_cents, a confidence-blended fair win % and the
    edge to each fighter; return it.

    When both fighters have thin fight history our model defaults toward 50/50 and
    would show large *false* edges against a market that knows the fighters. So the
    'fair' win % blends our model toward the de-vig'd market price by confidence
    (how many fights we actually have) — a debut bout defers to the market (≈no
    edge), a data-rich bout keeps our independent read — and that weight is capped
    by how much the model has proven on graded results (_model_weight_cap).

    Each fighter is also flagged when our pick FADES the market (we favour the
    side the book has as the underdog): `fades_market`. Those are the picks that
    need the most evidence, so they're surfaced rather than buried."""
    if not board or not board.get("bouts"):
        return board
    import ufc_sim
    events = events_of(_market_map())
    cap = _model_weight_cap()
    # The weight the page prints: what was actually served, not a figure typed
    # into the page (it said "~16%" while the board blended at 0.10).
    board["model_weight"] = round(cap, 3)
    priced = False
    for bt in board["bouts"]:
        fa, fb = bt["a"], bt["b"]
        # A bout that has started has no pre-fight price. Kalshi trades through
        # the fight, so its ask now knows rounds of it; blending that into a
        # "fair win" and printing an "edge" against it filed in-fight numbers as
        # pre-fight ones (research/reports/ufc_deep_dive.md C.1). The bout keeps
        # the model's own figure and says it has started.
        live = ufc_sim.started(bt)
        bt["started"] = live
        ra, rb, how = (None, None, None) if live else match_bout(fa["name"], fb["name"], events)
        bt["kalshi_match"] = how
        ca = ra["cents"] if ra else None
        cb = rb["cents"] if rb else None
        # de-vig market win % per fighter (the two asks sum to >100 — the vig)
        mkt_a = mkt_b = None
        if ca is not None and cb is not None and (ca + cb) > 0:
            mkt_a = 100.0 * ca / (ca + cb)
            mkt_b = 100.0 * cb / (ca + cb)
        conf = min(fa.get("fights", 0), fb.get("fights", 0))
        w = conf / (conf + 4.0)                     # 0 fights -> all market, lots -> all model
        w = min(w, cap)                             # ...but only as far as we've earned
        # Does our read disagree with the book on WHO WINS? Those picks are the
        # ones actually at risk, so mark them explicitly.
        fade_a = fade_b = False
        if mkt_a is not None and mkt_b is not None:
            model_a_fav = fa["win_pct"] >= fb["win_pct"]
            mkt_a_fav = mkt_a >= mkt_b
            if model_a_fav != mkt_a_fav:
                fade_a, fade_b = model_a_fav, not model_a_fav
        for f, c, mk, rec, fade in ((fa, ca, mkt_a, ra, fade_a), (fb, cb, mkt_b, rb, fade_b)):
            f["kalshi_cents"] = c
            f["started"] = live
            if not rec:                 # an earlier attach's ticket must not outlive its price
                f.pop("ticker", None)
                f.pop("close_time", None)
                f.pop("fair_win_raw", None)
            # the de-vigged market beside the fair figure: predlog's UFC rows read it
            # (`mkt_win`), and without it 411 graded fights could never be judged
            # against Kalshi (research/reports/accuracy_gaps.md C2)
            f["mkt_win"] = round(mk, 1) if mk is not None else None
            f["confidence"] = round(w, 2)
            f["fades_market"] = bool(fade)
            if rec:
                f["ticker"] = rec.get("ticker")
                f["close_time"] = rec.get("close_time")
            if c is None:
                f["fair_win"], f["edge"] = f["win_pct"], None
                continue
            fair = round(w * f["win_pct"] + (1 - w) * (mk if mk is not None else f["win_pct"]), 1)
            f["fair_win_raw"] = fair
            # Reality-calibrate against graded UFC outcomes (prediction logger).
            # Log the RAW value; display/edge use the corrected one. No-op until
            # enough fights have settled.
            try:
                import calibrate
                fair = round(100 * calibrate.ufc(fair / 100.0), 1)
            except Exception as _e:
                errlog.note("UFCP-attach", _e)
            f["fair_win"] = fair
            f["edge"] = round(fair - c, 1)
            priced = True
    board["priced"] = priced
    return board
