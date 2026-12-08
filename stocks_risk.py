"""Vigil Stocks: the independent risk manager (S0 of research/reports/stocks_plan.md, 2026-12-08).

Pure rules over plain numbers: it imports no model, no strategy and no broker code, so nothing that predicts can
reach inside it, and every order a later phase sends must pass `check_entry` / `check_exit` first. Each refusal
names its rule, so the journal can say why.

The limits are the guide's initial TESTING constraints, not optimized settings: a $1,000 strategy budget (whatever
the paper account holds), $100 a position, $300 total exposure, a $10 daily loss stop, five new entries a day, a $50
drawdown suspension. Long-only, no leverage, no shorts. Pending entry orders count as exposure. A lockout (the daily
loss, the drawdown, the owner's emergency stop) refuses every new entry and still allows a controlled exit; OBSERVE
refuses everything. No software limit guarantees a maximum loss: a gap through a limit is a real-world loss.

It FAILS CLOSED (an Opus review, 2026-12-08: NaN compares False, so `nan >= limit` let a $90 buy through every
lockout, and a negative position offset the others). Every figure it reads must be a finite number of the right
sign, or the order is refused by name; a P/L or drawdown it cannot read is a lockout. The symbol / asset-class
allowlist (no options, no crypto) belongs to S1's universe and S4's order path: these rules take dollar sizes.
"""

MODES = ("OBSERVE", "PAPER_MANUAL", "PAPER_AUTO")

DEFAULTS = {
    "budget": 1000.0,          # the strategy's whole allocation, even when the paper account holds $100,000
    "max_position": 100.0,     # dollars in one symbol, held + pending + this order
    "max_exposure": 300.0,     # dollars across every symbol, held + pending + this order
    "max_daily_loss": 10.0,    # realized + unrealized since the session's start; at or past it, a lockout
    "max_entries_day": 5,      # new entries a trading day
    "max_drawdown": 50.0,      # from the strategy's peak equity; at or past it, a lockout
    "max_spread_bps": 20.0,    # the quote's bid-ask spread over its mid; IEX quotes are not the national best
    "max_quote_age_s": 15.0,   # a quote older than this is not a price to act on
}


def _num(x, default=0.0):
    """A finite float, the default for None, or None for anything else (NaN, inf, a string, a bool)."""
    import math
    if x is None:
        return default
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def limits(overrides=None):
    """The limits in force: the defaults, with any of the owner's overrides that only TIGHTEN them. A looser value
    is ignored here -- loosening is a decision for the owner in the code, not a setting a page can send. A bool, a
    non-finite value or a string is ignored too."""
    out = dict(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k in out:
            v = _num(v, None)
            if v is None:
                continue
            v = type(DEFAULTS[k])(v)
            if 0 < v <= DEFAULTS[k]:
                out[k] = v
    return out


def lockout_reasons(state, lim):
    """Why new entries are locked out now ([] when they are not). A P/L or drawdown that is not a readable number
    locks out too: the guard cannot see the loss it guards."""
    why = []
    if state.get("emergency_stop"):
        why.append("the emergency stop is on")
    pnl, dd = _num(state.get("pnl_today")), _num(state.get("drawdown"))
    if pnl is None:
        why.append("today's P/L is not a usable number")
    elif -pnl >= lim["max_daily_loss"]:
        why.append(f"today's loss reached the ${lim['max_daily_loss']:g} daily limit")
    if dd is None or dd < 0:
        why.append("the drawdown is not a usable number")
    elif dd >= lim["max_drawdown"]:
        why.append(f"the drawdown reached the ${lim['max_drawdown']:g} suspension")
    return why


def _quote_reasons(quote, now, lim):
    q = quote or {}
    bid, ask, ts = _num(q.get("bid"), None), _num(q.get("ask"), None), _num(q.get("ts"), None)
    if bid is None or ask is None or not (0 < bid <= ask):
        return ["no usable two-sided quote"]
    why = []
    # a quote's age must be a real, recent, not-future second count: a millisecond stamp or a clock an hour ahead
    # would otherwise always read as fresh
    if ts is None or not (-2.0 <= now - ts <= lim["max_quote_age_s"]):
        why.append(f"the quote is older than {lim['max_quote_age_s']:g} s or its time is not usable")
    spread_bps = 1e4 * (ask - bid) / ((ask + bid) / 2.0)
    if spread_bps > lim["max_spread_bps"]:
        why.append(f"the spread is {spread_bps:.1f} bps, over the {lim['max_spread_bps']:g} bps ceiling")
    return why


def _book(d):
    """{SYMBOL: dollars} from a state map, or None when any entry is not a finite number >= 0."""
    out = {}
    for k, v in (d or {}).items():
        v = _num(v, None)
        if v is None or v < 0:
            return None
        key = str(k).strip().upper()
        out[key] = out.get(key, 0.0) + v
    return out


def check_entry(order, state, lim=None, now=None):
    """(ok, [reasons]) for a new long entry. `order`: {"symbol", "side": "buy", "notional"} (dollars at the limit
    price). `state`: {"mode", "positions": {symbol: dollars held}, "pending": {symbol: dollars in open entry orders},
    "entries_today", "pnl_today", "drawdown", "emergency_stop", "quote": {"bid", "ask", "ts"}}."""
    import time
    lim = lim or limits()
    now = time.time() if now is None else now
    why = []
    mode = state.get("mode")
    if mode not in MODES:
        why.append("unknown operating mode")
    elif mode == "OBSERVE":
        why.append("OBSERVE mode places nothing")
    if order.get("side") != "buy":
        why.append("entries are long-only (no short selling)")
    sym = str(order.get("symbol") or "").strip().upper()
    if not sym:
        why.append("the order names no symbol")
    notional = _num(order.get("notional"), None)
    if notional is None or notional <= 0:
        why.append("the order has no positive dollar size")
        notional = 0.0
    why += lockout_reasons(state, lim)
    held, pend = _book(state.get("positions")), _book(state.get("pending"))
    if held is None or pend is None:
        why.append("position data not usable (a missing, negative or non-numeric figure)")
    else:
        in_sym = held.get(sym, 0.0) + pend.get(sym, 0.0) + notional
        if in_sym > lim["max_position"]:
            why.append(f"${in_sym:,.2f} in {sym or '?'} would pass the ${lim['max_position']:g} position limit")
        total = sum(held.values()) + sum(pend.values()) + notional
        if total > lim["max_exposure"]:
            why.append(f"${total:,.2f} total would pass the ${lim['max_exposure']:g} exposure limit")
        if total > lim["budget"]:
            why.append(f"${total:,.2f} total would pass the ${lim['budget']:g} strategy budget")
    entries = _num(state.get("entries_today"))
    if entries is None or entries < 0:
        why.append("today's entry count is not usable")
    elif entries >= lim["max_entries_day"]:
        why.append(f"{lim['max_entries_day']} entries already today")
    why += _quote_reasons(state.get("quote"), now, lim)
    return (not why), why


def check_exit(order, state):
    """(ok, [reasons]) for selling shares the strategy HOLDS. A lockout does not block an exit (a controlled exit is
    how a lockout reduces risk); OBSERVE does; selling more than is held, less what open sell orders already cover,
    would be a short and is refused."""
    why = []
    if state.get("mode") not in MODES:
        why.append("unknown operating mode")
    elif state.get("mode") == "OBSERVE":
        why.append("OBSERVE mode places nothing")
    if order.get("side") != "sell":
        why.append("an exit is a sell")
    sym = str(order.get("symbol") or "").strip().upper()
    qty = _num(order.get("qty"), None)
    held = _book(state.get("held_qty"))
    pend = _book(state.get("pending_sell_qty"))
    if qty is None or qty <= 0:
        why.append("the exit has no positive share count")
    elif held is None or pend is None:
        why.append("position data not usable (a missing, negative or non-numeric figure)")
    else:
        free = held.get(sym, 0.0) - pend.get(sym, 0.0)
        if qty > free + 1e-9:
            why.append(f"selling {qty:g} shares with {max(free, 0.0):g} free to sell would be a short sale")
    return (not why), why
