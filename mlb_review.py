"""The MLB season review: how close the deep season simulator was to the real 2026 season (2026-12-03).

The owner: "reopen the MLB tab BUT ONLY for data ... Keep all the data readable. But don't let the
simulations continue for mlb." This module only READS one small committed file
(`research/data/mlb_2026_review.json`, built once by `research/mlb_season_review.py` from the nightly
snapshots on the data branch and MLB's final standings and postseason). It imports no simulator, fetches
nothing and builds nothing, so serving it can never start, queue or resume an MLB simulation -- the pause is
the simulators' own switch, and nothing here reads it or could flip it.
tests/guards_auto_mlb_review.py holds that by reading this file's source.
"""
import json
import os

import errlog

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research", "data", "mlb_2026_review.json")

# The other MLB records that stay readable while the simulators are paused, as (route, what it is). Each was
# read on 2026-12-03: every one serves graded history out of SQLite or the deep store, and the three graders
# they call (baseball.grade_picks, mlb_recorder.grade_due, sliplog.grade_due) settle rows against final box
# scores and simulate nothing. Deliberately NOT listed: /api/baseball/presets (with no stored payload it
# starts presets.tick), /api/baseball/today, /parlay, /sgp, /mixed, /edges, /value, /season, /futures and the
# POST that starts a deep run -- every one of those builds or simulates.
READABLE = [
    ["/api/baseball/record", "the game model's graded pick record"],
    ["/api/baseball/proplog", "the prop recorder's graded batter props, against recent form and Kalshi's price"],
    ["/api/baseball/sliplog?sport=mlb", "every parlay the maker built: claimed chance against realized wins"],
    ["/api/baseball/futures/deep/history", "the nightly deep-run log: what moved each club's odds, day by day"],
]

_CACHE = {}


def load():
    """The committed review, read once a process (the file is ~140 KB and never changes between deploys).
    A missing or unreadable file is an answer the page can show, never an exception in a web worker."""
    if "d" not in _CACHE:
        try:
            with open(PATH) as f:
                _CACHE["d"] = json.load(f)
        except (OSError, ValueError) as e:
            errlog.note("MLBREV-load", e)
            return {"error": "the season review file is missing or unreadable"}
    return _CACHE["d"]


def payload(paused, paused_msg):
    """What the route serves: the review, the pause as the caller read it, and the other readable records.
    A shallow copy, so the cached review is never the object a request decorates."""
    out = dict(load())
    out["paused"] = bool(paused)
    out["paused_note"] = paused_msg if paused else ""
    out["also_readable"] = READABLE
    return out
