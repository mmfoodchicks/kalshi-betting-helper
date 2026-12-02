"""NBA player availability: one flag for every screen, one gate for every new lineup (2026-12-02;
research/reports/nba_projection_audit.md section 4).

The owner (2026-12-01): the Matchups screen kept showing big projections for players ESPN listed OUT. An NBA
projection here is CONDITIONAL on the player entering -- Kalshi settles a player who never plays at the pre-game
price, DraftKings Pick6 voids him -- so the engine's figure for a player in doubt is the right number for the
market it prices. It must still never READ as a normal projection without saying he may not play, and a lineup
must never take him silently.

The board's status record (nba_matchup.fetch_statuses_read, published on every player: `value`, `level`, ESPN's own
word, the source, ESPN's date on the listing and `read_ts`, when the build read the report) becomes:

  classify(status)  -> the FLAG a screen shows: OUT / DOUBTFUL / QUESTIONABLE / PROBABLE / STATUS UNKNOWN, and
                       STALE when the read is older than STATUS_STALE_S, with the source and the read time
  gate(status)      -> the LINEUP rule the DFS engine applies to a NEW lineup:
       out           blocked -- never, no override (Out, or suspended)
       doubtful      confirm -- only if the owner confirms him by player id
       questionable  confirm -- the same: never silently available (Day-To-Day and game-time decisions too)
       unknown       confirm -- the report was not read for his game, or ESPN's word is not one we know
       probable      ok, flagged
       active        ok (not listed on a report that WAS read)
     and a STALE read of any level that would be ok -- or one with NO read time, whose age is unknown -- becomes
     confirm, unless the caller accepts stale reads for the whole pool (accept_stale=True, a deliberate choice:
     the fix is a fresh board). A record whose level and value disagree is OUT when either says out.
  filter_pool / check_lineup -> the pool split by the gate; a lineup holding a blocked or unconfirmed player raises.

Historical snapshots are never rewritten here: these functions read a status and return a new dict.
Pure standard library (safe in a web worker); the stale limit is nba_matchup.STATUS_STALE_S (guarded equal).
"""
import time

STATUS_STALE_S = 3600
LEVELS = ("out", "doubtful", "questionable", "probable", "active", "unknown")
_FLAG = {"out": "OUT", "doubtful": "DOUBTFUL", "questionable": "QUESTIONABLE", "probable": "PROBABLE",
         "unknown": "STATUS UNKNOWN", "active": None}
_GATE = {"out": "blocked", "doubtful": "confirm", "questionable": "confirm", "unknown": "confirm",
         "probable": "ok", "active": "ok"}


class LineupBlocked(ValueError):
    """A new lineup holds a player the gate blocks, or one it holds for a confirmation that was not given."""


def level_of(status):
    """The status's level. A record from before 2026-12-02 has only `value` (out / questionable / active /
    unknown): questionable there is read as questionable, never as doubtful or probable. OUT wins when EITHER
    field says out (the 2026-12-02 review's F2: a record whose level and value disagree is never let through on
    the milder of the two)."""
    st = status if isinstance(status, dict) else {"value": status}
    lv = str(st.get("level") or "").lower()
    v = str(st.get("value") or "").lower()
    if lv == "out" or v == "out":
        return "out"
    if lv in LEVELS:
        return lv
    return v if v in ("questionable", "active") else "unknown"


def classify(status, now=None, stale_s=STATUS_STALE_S):
    """{"level", "flag", "stale", "age_s", "read_ts", "source", "espn", "text"} for one status record."""
    st = status if isinstance(status, dict) else {"value": status}
    lv = level_of(st)
    now = time.time() if now is None else now
    read = st.get("read_ts")
    age = (now - read) if isinstance(read, (int, float)) else None
    stale = age is not None and age > stale_s
    src = st.get("source") or "no source"
    word = st.get("espn")
    if lv == "active":
        text = f"Not listed on {src.replace(' (not listed)', '')}" if "not listed" in src else src
    elif lv == "unknown":
        text = f"Status unknown: {src}" + (f" (ESPN wrote '{word}')" if word else "")
    else:
        text = f"{word or lv.title()} per {src}"
    if stale:
        text += f"; read {int(age // 60)} min ago -- stale (older than {int(stale_s // 60)} min)"
    elif age is not None:
        text += f"; read {int(max(0, age) // 60)} min ago"
    return {"level": lv, "flag": _FLAG[lv], "stale": stale, "age_s": None if age is None else round(age, 1),
            "read_ts": read, "source": src, "espn": word, "text": text}


def gate(status, now=None, confirmed=False, accept_stale=False, stale_s=STATUS_STALE_S):
    """{"decision": "ok" | "confirm" | "blocked", "allowed": bool, "level", "stale", "reason"} for putting this
    player into a NEW lineup. `confirmed`: the owner confirmed him (by id) for this build. OUT is never allowed."""
    c = classify(status, now=now, stale_s=stale_s)
    lv = c["level"]
    decision = _GATE[lv]
    reason = c["text"]
    if decision == "ok" and c["stale"] and not accept_stale:
        decision = "confirm"
        reason = f"{c['text']}: a status this old is not trusted for a new lineup"
    elif decision == "ok" and not isinstance(c["read_ts"], (int, float)) and not accept_stale:
        # no read time at all (a board from before 2026-12-02, or statuses handed in without one): its age is
        # unknown, so it is treated as possibly stale -- a player ruled out since must not walk into a lineup
        # unconfirmed (the 2026-12-02 review's F2)
        decision = "confirm"
        reason = f"{c['text']}: no read time, so its age is unknown -- not trusted for a new lineup unconfirmed"
    if decision == "blocked":
        allowed = False
    elif decision == "confirm":
        allowed = bool(confirmed)
    else:
        allowed = True
    return {"decision": decision, "allowed": allowed, "level": lv, "stale": c["stale"], "reason": reason}


def filter_pool(players, now=None, confirmed=(), accept_stale=False, id_key="player_id", stale_s=STATUS_STALE_S):
    """(eligible, excluded) for a pool of {id_key, "status", ...}: eligible = every player the gate allows (a
    confirm-level player only when his id is in `confirmed`), each copied with "availability" added; excluded =
    [{"player": ..., "gate": ...}] with the gate's reason. The input dicts are not changed."""
    conf = {str(x) for x in confirmed or ()}
    ok, out = [], []
    for p in players or []:
        g = gate(p.get("status"), now=now, confirmed=str(p.get(id_key)) in conf, accept_stale=accept_stale,
                 stale_s=stale_s)
        if g["allowed"]:
            ok.append(dict(p, availability=g))
        else:
            out.append({"player": p, "gate": g})
    return ok, out


def check_lineup(lineup, now=None, confirmed=(), accept_stale=False, id_key="player_id", stale_s=STATUS_STALE_S):
    """Raise LineupBlocked when any player of a NEW lineup is blocked (OUT) or needs a confirmation he did not
    get; return the lineup's gates otherwise. A lineup already entered is history: never re-checked here."""
    _ok, bad = filter_pool(lineup, now=now, confirmed=confirmed, accept_stale=accept_stale, id_key=id_key,
                           stale_s=stale_s)
    if bad:
        raise LineupBlocked("; ".join(f"{(b['player'].get('name') or b['player'].get(id_key))}: "
                                      f"{b['gate']['decision']} ({b['gate']['reason']})" for b in bad))
    return [gate(p.get("status"), now=now, confirmed=str(p.get(id_key)) in {str(x) for x in confirmed or ()},
                 accept_stale=accept_stale, stale_s=stale_s) for p in lineup or []]
