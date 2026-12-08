"""Vigil AI: deterministic workflows (research/reports/vigil_ai_plan.md section 7b-7c, 2026-12-08).

A workflow turns one route's answer into a short, honest result a small model can hold: the figures side by side
(the evidence card), the weakest point of each row first, and a verdict the CODE reaches -- the model explains it,
it does not compute it. Each is a pure function of the route's JSON, so it is tested without the network.

pick6_nfl: the NFL Pick 6 list (/api/nfl/sim). Per row, beside Vigil's figure: the tested hit rate of the week
board's calls like it (the 257-game test), the deep sim's chance of the same side, and his record at the line. The
week board's figures are MEASURED overconfident and its replacement is a registered read (on/after 2027-01-13), so
every row is EXPERIMENTAL, and a row "clears" only when the tested rate, the board and the deep sim (where it exists)
all reach the break-even. "Nothing clears" is a normal answer.
"""
import time

DEFAULT_BREAKEVEN = 57.7      # 2 picks at 3x: (1/3) ** (1/2) -- the Pick 6 quick picker's own default
CAVEATS_NFL = [
    "Vigil's figure is the week board's continuous model, measured overconfident: real spreads run wider, so its "
    "More / Less figures are too extreme (research/reports/nfl_discrete_alloc.md); its replacement is a registered "
    "test read on or after 2027-01-13.",
    "The tested rate is how often the board's calls like this hit in a 257-game test (2025-26).",
    "The deep sim's player numbers have never been tested against real games.",
]


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def pick6_nfl(data, breakeven=DEFAULT_BREAKEVEN, now=None, top=12):
    """The evidence cards for every prop not yet kicked off, the honest ones first, and the code's verdict."""
    now = time.time() if now is None else now
    rows = []
    props = (data or {}).get("props") if isinstance(data, dict) else None
    for p in props if isinstance(props, list) else []:
        if not isinstance(p, dict):
            continue
        if p.get("started") is True or (_f(p.get("kickoff")) is not None and now >= _f(p.get("kickoff"))):
            continue
        vig, tested = _f(p.get("prob")), _f(p.get("tested"))
        deep = p.get("deep") if isinstance(p.get("deep"), dict) else {}
        dside = _f(deep.get("p_side"))
        rec = p.get("rec") if isinstance(p.get("rec"), dict) else {}
        rn, rh = _f(rec.get("n")), _f(rec.get("hit"))
        weak = []
        if tested is None:
            weak.append("no tested rate for this stat, so it cannot clear")
        elif tested < breakeven:
            weak.append(f"calls like this hit {tested:.0f}% in the test, under the {breakeven:g}% break-even")
        if dside is not None and dside < 50:
            weak.append(f"the deep sim leans the other way ({dside:.0f}% for this side)")
        elif dside is not None and dside < breakeven:
            weak.append(f"the deep sim gives this side {dside:.0f}%, under the break-even")
        if rn and rh is not None and rh / rn < 0.5:
            weak.append(f"his record on this side is {rh:.0f} of {rn:.0f}")
        if vig is not None and tested is not None and vig - tested >= 10:
            weak.append(f"Vigil's {vig:.0f}% is {vig - tested:.0f} points above what calls like it achieved")
        clears = (tested is not None and tested >= breakeven and vig is not None and vig >= breakeven
                  and (dside is None or dside >= breakeven))
        rows.append({"player": p.get("player"), "team": p.get("team"), "game": p.get("matchup"),
                     "pick": f"{p.get('side')} {p.get('line')} {p.get('stat')}",
                     "vigil_pct": vig, "tested_pct": tested, "deep_pct": dside, "deep_median": deep.get("median"),
                     "record": f"{rh:.0f} of {rn:.0f}" if rn and rh is not None else None,
                     "status": "EXPERIMENTAL", "clears_breakeven": clears,
                     "weakest_point": weak[0] if weak else ("no deep sim on file to check it against"
                                                             if dside is None else "none found in these figures")})
    # the honest order: every row that clears first (a cut must never hide one -- an Opus review found 3 clearing
    # rows cut by 15 higher-tested ones), then the tested rate (what calls like it achieved), Vigil's figure last
    def order(r):
        return (not r["clears_breakeven"], -(r["tested_pct"] if r["tested_pct"] is not None else -1),
                -(r["vigil_pct"] or 0))
    rows.sort(key=order)
    # one pick a player (DraftKings' Pick 6 takes one; the owner, 2026-11-29): his best row only, before any count
    seen, best = set(), []
    for r in rows:
        k = (r["player"], r["team"])
        if k not in seen:
            seen.add(k)
            best.append(r)
    rows = best
    n_clear = sum(r["clears_breakeven"] for r in rows)
    verdict = (f"{n_clear} of {len(rows)} props (one a player) clear the {breakeven:g}% break-even on every figure we "
               "have; all are experimental." if n_clear else
               f"No prop clears the {breakeven:g}% break-even on every figure we have: recommending nothing is the "
               "supported answer.")
    return {"workflow": "pick6_nfl", "week": (data or {}).get("week"), "breakeven": breakeven,
            "props_open": len(rows), "clearing": n_clear, "verdict": verdict,
            "rows": rows[:max(top, min(n_clear, 20))],
            "clearing_not_shown": max(0, n_clear - max(top, min(n_clear, 20))),
            "caveats": CAVEATS_NFL}
