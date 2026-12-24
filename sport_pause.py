"""Sports the owner has paused: nothing is simulated, priced or logged for one until it is turned back on.

UFC, tennis and soccer since 2026-12-23. The owner: "Yea, pause UFC and Tennis, once/if Kalshi ever comes back to utah ill
turn them both back on", and "Keep crypto drop soccer". All three exist to be bet on Kalshi (UFC's DraftKings builder goes
with the fight simulator it reads).

What stops: their boards wherever they are asked for (`ufc_sim.board`, `tennis_prices.board` and `soccer.board` answer
None: the pages, the combo makers, best bets, the live tab, the prediction log), the PC's builds, soccer's six-hourly
model refit, the UFC recipes, the lineup comparison before each card, the goes-the-distance log and their Kalshi reads.
What stays: every record already kept, and the grading of whatever was logged or saved before the pause.

Paused in CODE, as baseball is, because the PC reads git and not the server's environment. To turn one back on: take it
out of PAUSED (both machines), or VIGIL_UFC=on / VIGIL_TENNIS=on / VIGIL_SOCCER=on on each. The UFC headline test (ufc_reg) stopped at 24 of
its 300 fights and the tennis blend's December read was not made: a gap in the record, not a verdict.
"""
import os

PAUSED = ("ufc", "tennis", "soccer")
SINCE = "2026-12-23"
_NAMES = {"ufc": "UFC", "tennis": "Tennis", "soccer": "Soccer"}


def paused(sport):
    """Is `sport` paused? Read on every call. VIGIL_<SPORT> decides when it is set to a word it knows."""
    word = (os.environ.get(f"VIGIL_{str(sport).upper()}") or "").strip().lower()
    if word in ("on", "1", "true", "yes"):
        return False
    return sport in PAUSED or (sport in _NAMES and word in ("off", "0", "false", "no", "paused"))


def message(sport):
    """What a page or a button says while it is paused."""
    return (f"{_NAMES.get(sport, sport)} is paused (your call, December 23: Kalshi is not available in Utah). Nothing new is "
            f"simulated or priced. Past results stay on the Research page. Ask Claude to turn it back on.")
