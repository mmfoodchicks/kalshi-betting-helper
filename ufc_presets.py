"""Locked UFC slips -- presets.py's recipes, modelled for the fight card.

Same contract as the baseball presets: the knobs are constants in THIS
file, every card's slip is built by the same rule, each build is logged
into the slip ledger (sport "ufc", tag "ufc_<id>") and graded off Kalshi
settlement, and the record hangs on the UFC tab's own wall. YES legs only
throughout (see ufc_combo). Two families:

  kind "top"    the N likeliest legs of a type, one per bout, chosen by the
                maker's own frontier (objective "safe").
  kind "all"    every bout's leg of a type nearest ABOVE the bar -- the
                owner's rule for the baseball scan recipes ("as close to 80%
                as possible without going under").
  kind "target" the maker's Optimal-for-my-x button, locked to a payout.

Rebuild rule: the card (event + bouts) or the rev changes, or the build is
older than _STALE_S -- UFC prices move for a week, so a half-hourly rebuild
keeps the slip current without churning the ledger (it dedups by leg set).
Runs on the recorder's cadence, owner worker only, and costs well under a
second: the bout sims are on the board already and a card is a dozen bouts.
"""

import hashlib
import time

import errlog

NAME = "ufc_presets"          # boardshare key: one build, every worker serves it
TAG = "ufc_"                  # ledger tag prefix: "ufc_fav5" etc.
# 4 (2026-12-03): a recipe leg needs a believable Kalshi book, and nothing is
# built or filed once the card's first bout has started
# (research/reports/ufc_deep_dive.md C.1, C.2).
REV = 4
_STALE_S = 1800

PRESETS = (
    {"id": "fav5", "label": "5 Favorites", "emoji": "🥊", "kind": "top",
     "types": ("UFC ML",), "n_legs": 5,
     "desc": "The 5 likeliest fight winners on the card, one per bout - "
             "the fair win% (model blended with the book by what it has "
             "earned), priced at Kalshi's ask."},
    {"id": "fin3", "label": "3 Finishes", "emoji": "💥", "kind": "top",
     "types": ("Rounds",), "n_legs": 3,
     "desc": "The 3 likeliest 'fight ends before round N' legs, one per "
             "bout - the finishes the sim is surest of, at whichever rung "
             "Kalshi books."},
    {"id": "ml65", "label": "Winners 65%+", "emoji": "💰", "kind": "all",
     "types": ("UFC ML",), "floor": 0.65, "pick": "floor",
     "desc": "Every bout's winner closest to the 65% bar without going "
             "under. Nearest-above beats likeliest: same slot, better "
             "payout. A bout with no fighter above the bar sits out."},
    {"id": "rd60", "label": "Early finish 60%+", "emoji": "⏱️", "kind": "all",
     "types": ("Rounds",), "floor": 0.60, "pick": "floor",
     "desc": "Every bout's 'ends before round N' rung closest to the 60% "
             "bar without going under - the latest rung that still clears "
             "it, which is the one that pays."},
    # The rungs pick the LIKELIEST slip at the payout, not the likeliest
    # +EV one. Baseball's rungs gate on EV because its model carries real
    # weight and +EV slips exist at every floor. Here the fair number is
    # blended ~95% to the book, so every independent leg is a little -EV
    # after the ask and the fee, and the only +EV states are same-fight
    # stacks with correlation credit. Gating on EV then collapses every
    # rung to the one such stack: the first live card showed a 9.4% slip
    # paying 11x as "Pays 2x", "Pays 3x", "Pays 5x" and "Pays 10x" alike
    # (the owner: "these don't seem like good bets at all"). The EV still
    # rides on the slip, honestly signed.
    {"id": "x2", "label": "Pays 2×", "emoji": "⚡", "kind": "target",
     "target_x": 2.0,
     "desc": "The likeliest slip whose Kalshi asks multiply to 2× and "
             "more (room for the maker's cut included), one leg per bout. "
             "Legs, floors and bouts are the optimizer's call. EV at the "
             "asks rides beside it - in MMA the fair number sits close to "
             "the price, so a rung usually runs a little -EV after fees."},
    {"id": "x3", "label": "Pays 3×", "emoji": "⚡", "kind": "target",
     "target_x": 3.0,
     "desc": "The likeliest slip whose Kalshi asks multiply to 3× and "
             "more, one leg per bout, EV at the asks beside it."},
    {"id": "x5", "label": "Pays 5×", "emoji": "⚡", "kind": "target",
     "target_x": 5.0,
     "desc": "The likeliest slip whose Kalshi asks multiply to 5× and "
             "more, one leg per bout, EV at the asks beside it."},
    {"id": "x10", "label": "Pays 10×", "emoji": "⚡", "kind": "target",
     "target_x": 10.0,
     "desc": "The likeliest slip whose Kalshi asks multiply to 10× and "
             "more, one leg per bout - four or five underdogs' worth."},
)
TARGET_IDS = tuple(p["id"] for p in PRESETS if p["kind"] == "target")


def card_sig(board):
    """Fingerprint of the card: event, date and the bout list. Prices are
    deliberately NOT in it -- they move all week, and the age rule below
    handles that without a rebuild per tick."""
    parts = [str(board.get("event")), str(board.get("date"))]
    parts += sorted(f"{bt['a']['id']}_{bt['b']['id']}" for bt in board.get("bouts") or [])
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


def _build_top(board, mk, spec, abort_cb=None):
    import ufc_combo
    n = spec["n_legs"]
    return ufc_combo.build_parlay(
        n_legs=n, target_pct=2, cap_pct=None, target_payout=0,
        max_legs_per_bout=1, max_total_legs=n, legs_mode="require",
        payout_mode="off", objective="safe", types=set(spec["types"]),
        board=board, mk=mk, abort_cb=abort_cb, believable_only=True)


def _build_target(board, mk, spec, abort_cb=None):
    """The ⚡ Optimal button as a locked recipe, knob for knob with the
    endpoint's optimal mode: payout required, legs off, objective "safe"
    (see the note above the rungs), the per-leg floor swept by
    combo_engine.best_target. The payout is what KALSHI PAYS for the exact
    combo -- the legs' asks multiplied, with combo_engine.QUOTE_ROOM for the
    maker's cut -- and the slip is one leg per bout: a maker quoting a
    winner stacked with its round prices that correlation himself, which
    is exactly the credit the rung used to count as reach."""
    import combo_engine
    import ufc_combo
    target = min(float(spec["target_x"]), combo_engine.MAX_PAYOUT_X)
    room = combo_engine.QUOTE_ROOM
    bar = round(target * room, 2)

    def _b(floor):
        if abort_cb is not None and abort_cb():
            raise _Yield()
        return ufc_combo.build_parlay(
            n_legs=4, target_pct=floor, cap_pct=None, target_payout=bar,
            max_legs_per_bout=1, max_total_legs=30, legs_mode="off",
            payout_mode="require", objective="safe", types=None,
            payout_basis="market", board=board, mk=mk, abort_cb=abort_cb,
            believable_only=True)
    try:
        item = combo_engine.best_target(_b)
    except _Yield:
        raise RuntimeError("superseded by a newer build")
    if item:
        item["target_payout_x"] = target
        item["target_market_x"] = bar
        item["quote_room_x"] = room
    return item


class _Yield(BaseException):
    """Carries a supersede past best_target's per-floor `except Exception`."""


def _build_all(board, mk, spec, abort_cb=None):
    """One leg per bout of the type at/above the floor: the likeliest, or
    the one NEAREST the floor from above when pick="floor". Priced legs
    only; independent across bouts, so the product is the honest joint."""
    import combo_engine
    import ufc_combo
    floor = spec["floor"]
    near_floor = spec.get("pick") == "floor"
    groups, prob, cost, gross = [], 1.0, 1.0, 1.0
    n_pool = n_legs = 0
    for bt in board.get("bouts") or []:
        if abort_cb is not None and abort_cb():
            raise RuntimeError("superseded by a newer build")
        cands, _n = ufc_combo.bout_cands(bt, mk)
        cands = [c for c in cands if c["type"] in spec["types"] and c.get("price_cents")
                 and c.get("believable")]
        if not cands:
            continue
        n_pool += 1
        best = None
        for c in cands:
            if c["marg"] < floor:
                continue
            if (best is None
                    or (c["marg"] < best["marg"] if near_floor else c["marg"] > best["marg"])):
                best = c
        if best is None:
            continue
        px = best["price_cents"]
        lc = combo_engine.leg_cost(px, net=True)
        if lc is None:
            continue                # unplaceable ask (see ufc_combo._rec)
        leg = {"type": best["type"], "pick": best["label"], "side": "yes",
               "kref": best.get("kref"),
               "prob_pct": round(best["marg"] * 100, 1),
               "model_pct": best.get("model_pct"),
               "sim_pct": (round(best["marg_model"] * 100, 1)
                           if best.get("marg_model") is not None else None),
               "market_cents": px, "market_payout_x": round(100.0 / px, 2),
               "fillable": best.get("fillable"),
               "ticker": best.get("ticker"), "close_time": best.get("close_time"),
               # the bout's bell and the book's verdict, as build_parlay stamps
               # them on the other recipes' legs: without the start, mark_live
               # (which never files a leg it cannot prove pre-fight) refused
               # every "Winners 65%+" and "Early finish 60%+" slip -- the review
               # of 98d5501 reproduced it on a card a day away
               "start_ts": best.get("start_ts"), "believable": bool(best.get("believable"))}
        prob *= best["marg"]
        cost *= lc
        gross *= 100.0 / px
        n_legs += 1
        groups.append({"matchup": f"{bt['a']['name']} vs {bt['b']['name']}",
                       "size": 1, "same_game": False, "legs": [leg],
                       "joint_pct": round(best["marg"] * 100, 1)})
    if not groups:
        return None
    net_x = round(1.0 / cost, 2) if cost > 0 else None
    return {"groups": groups, "n_games": len(groups), "n_legs": n_legs,
            "n_pool": n_pool, "sport": "ufc",
            "combined_prob_pct": round(prob * 100, 1),
            "indep_prob_pct": round(prob * 100, 1),
            "fair_payout_x": round(1.0 / prob, 2) if prob > 0 else None,
            "kalshi_payout_x": round(gross, 2), "kalshi_payout_net_x": net_x,
            "ev_pct": round((prob * net_x - 1) * 100, 1) if net_x else None}


def _book_wait(board, mk, spec):
    """Why a recipe with nothing to show may simply be EARLY: how many of its
    priced legs sit on a book that is not yet an opinion (ufc_combo.believable).
    None when every priced leg of its type has a real book -- then "nothing
    qualifies" is the recipe's own answer, not Kalshi's empty ladder."""
    import ufc_combo
    types = spec.get("types")
    priced = thin = 0
    for bt in board.get("bouts") or []:
        for c in ufc_combo.bout_cands(bt, mk)[0]:
            if c.get("price_cents") and (not types or c["type"] in types):
                priced += 1
                thin += 0 if c.get("believable") else 1
    if not thin:
        return None
    return (f"Waiting for Kalshi's books: {thin} of this recipe's {priced} priced legs sit on a "
            "book that is not a real price yet (no bid and ask within 20c, or nothing traded). "
            "Kalshi lists a card days ahead and the books fill toward fight night; the recipe "
            "builds, and is filed, once they do.")


def build_all(board, mk, abort_cb=None):
    """Every recipe against one board and one market read. Pure compute; the
    ledger write lives in ensure_logged."""
    out = {}
    for spec in PRESETS:
        pid = spec["id"]
        try:
            if spec["kind"] == "target":
                item = _build_target(board, mk, spec, abort_cb=abort_cb)
            elif spec["kind"] == "top":
                item = _build_top(board, mk, spec, abort_cb=abort_cb)
            else:
                item = _build_all(board, mk, spec, abort_cb=abort_cb)
        except RuntimeError as e:
            if "superseded" in str(e):
                raise
            errlog.note("UFCP-build", e, path=pid)
            item = None
        except Exception as e:
            errlog.note("UFCP-build", e, path=pid)
            item = None
        if isinstance(item, dict) and item.get("error_hint"):
            item = None
        wait = None
        if item:
            item["objective"] = f"preset:{TAG}{pid}"
        else:
            try:
                wait = _book_wait(board, mk, spec)
            except Exception as e:
                errlog.note("UFCP-wait", e, path=pid)
        out[pid] = {"label": spec["label"], "emoji": spec["emoji"],
                    "desc": spec["desc"], "item": item, "wait": wait,
                    "logged": False, "log_note": None}
    import ufc_sim
    return {"event": board.get("event"), "date": board.get("date"),
            "start": board.get("start"), "first_start": ufc_sim.first_start(board),
            "sig": card_sig(board), "rev": REV, "built_ts": int(time.time()),
            "presets": out}


def ensure_logged(payload, now=None):
    """File every slip into the ledger under its ufc_ tag. Idempotent (the
    ledger dedups by leg set). Returns True when any badge changed.

    Two gates, both asked HERE, at the moment of filing: the card's first bell
    (`first_start`: from it the recipes are frozen and nothing new is filed --
    a slip of two later bouts included, since a later bout's price moves on the
    night's results), and each leg's own bell (mark_live; a leg whose start is
    unknown cannot be proven pre-fight). The review of 98d5501 filed a slip of
    two later bouts on a card whose first bout had started: tick checked the
    card before its build, and the filing checked only the slip's bouts."""
    import sliplog
    import ufc_combo
    now = time.time() if now is None else now
    fs = payload.get("first_start")
    card_on = bool(fs) and now >= fs
    changed = False
    for pid, p in (payload.get("presets") or {}).items():
        item = p.get("item")
        if not item:
            continue
        key = None
        # mark_live stamps the started (or start-unknown) legs `live`, which
        # sliplog refuses on its own; skipping here keeps the reason on the card.
        started = ufc_combo.mark_live(item, now=now)
        try:
            if not started and not card_on:
                key = sliplog.log_from_item(item, sport="ufc",
                                            date=payload.get("date"), tag=TAG + pid)
        except Exception as e:
            errlog.note("UFCP-log", e, path=pid)
        logged = bool(key) or bool(p.get("logged"))
        note = (None if logged else
                "not filed: the card's first bout had started" if card_on else
                "not filed: a bout on this slip has already started (or its start is unknown)" if started else
                "not in the ledger: needs 2+ legs, all with Kalshi tickets")
        if logged != p.get("logged") or note != p.get("log_note"):
            p["logged"], p["log_note"] = logged, note
            changed = True
    return changed


def records():
    """{pid: record} for the UFC recipes, off the shared ledger tags."""
    import store
    out = {}
    for tag, rec in (store.preset_records() or {}).items():
        if tag.startswith(TAG):
            out[tag[len(TAG):]] = rec
    return out


def best_wins():
    import store
    out = {}
    for tag, w in (store.preset_best_wins() or {}).items():
        if tag.startswith(TAG):
            out[tag[len(TAG):]] = w
    return out


def best_today(payload, recs):
    """The crown, exactly as presets.best_today scores it."""
    import presets
    return presets.best_today(payload, recs)


# The PC builds this payload too (pc_build, on its boards pass every five
# minutes) -- presets.tick's rule, ported 2026-10-29: over the two weeks
# before, the server's own rebuilds were 596 runs (median 1.1 s, max 37.8 s).
# While the PC is on, the server serves the PC's payload and files its slips
# while it is at most _PC_STALE_S old, waits _PC_WAIT_S for a first one, and
# builds only past those (the PC up but not delivering). With the PC off it
# builds exactly as before.
_PC_WAIT_S = 900
_PC_STALE_S = 45 * 60
_pc_wait = [0.0]


def _pc_covers(cur, same):
    """True while the PC is on and its payload covers this tick: `cur` built at
    most _PC_STALE_S ago for the same slate (`same`; older means the PC stopped
    delivering, so the server builds now), or no payload for this slate yet and
    still inside _PC_WAIT_S of first noticing."""
    import boardshare
    try:
        on = boardshare.pc_status().get("state") in ("on", "behind")
    except Exception as e:
        errlog.note("UFCP-pc", e)
        on = False
    if not on:
        _pc_wait[0] = 0.0
        return False
    if cur and same:
        # the PC's payload for this slate: current, or the PC stopped delivering
        _pc_wait[0] = 0.0
        return time.time() - (cur.get("built_ts") or 0) < _PC_STALE_S
    if not _pc_wait[0]:
        _pc_wait[0] = time.time()
    return time.time() - _pc_wait[0] < _PC_WAIT_S


def pc_build():
    """PC edition (presets.pc_build's rules): build and PUBLISH, never log --
    the server's tick() files an adopted payload's slips. None while the UFC
    board is still building (the boards pass re-invokes it), {"skipped": why}
    with no card."""
    import boardshare
    import ufc_combo
    import ufc_sim
    import sport_pause
    if sport_pause.paused("ufc"):
        return {"skipped": "UFC is paused"}
    board = ufc_combo._board()
    if not board:
        raw = ufc_sim.board()
        return None if raw is None else {"skipped": "no UFC card on the board"}
    if ufc_sim.card_started(board):
        return {"skipped": "the card has started: the recipes are frozen"}
    sig = card_sig(board)
    cur, _age = boardshare.get(NAME, None)
    if (cur and cur.get("sig") == sig and cur.get("rev") == REV
            and time.time() - (cur.get("built_ts") or 0) < _STALE_S):
        return cur
    payload = build_all(board, ufc_combo.markets())
    # asked again AFTER the build: a build that straddled the first bell may
    # hold prices read after it, and is published nowhere
    if ufc_sim.card_started(board):
        return {"skipped": "the card started during the build: the recipes are frozen"}
    boardshare.put(NAME, payload)
    return payload


def tick(force=False):
    """Recorder-cadence entry point. Cheap when the card and the rev match
    and the build is under _STALE_S old (one cached-board read and a hash)."""
    import boardshare
    import ufc_combo
    import ufc_sim
    board = ufc_combo._board()
    if not board:
        return 0                    # no card, or the board is still building
    # From the first bell the recipes are FROZEN: no rebuild, nothing filed,
    # `force` included. Every Kalshi price on the card can know a result from
    # here (a fighter two rounds up trades 93c and would lead "5 Favorites"),
    # and a slip filed now is graded as if it had been a pre-fight pick
    # (research/reports/ufc_deep_dive.md C.1). The last pre-fight payload
    # stays on the tab; the route says it is frozen.
    if ufc_sim.card_started(board):
        return 0
    sig = card_sig(board)
    cur, _age = boardshare.get(NAME, None)
    fresh = (cur and cur.get("sig") == sig and cur.get("rev") == REV
             and time.time() - (cur.get("built_ts") or 0) < _STALE_S)
    if fresh and not force:
        if ensure_logged(cur):
            boardshare.put(NAME, cur)
        return 0
    same = bool(cur and cur.get("rev") == REV)
    if not force and _pc_covers(cur, same):
        if same and ensure_logged(cur):
            boardshare.put(NAME, cur)
        return 0
    import jobs
    try:
        with jobs.timed("ufc-presets"):
            payload = build_all(board, ufc_combo.markets())
    except RuntimeError as e:
        if "superseded" in str(e):
            return 0
        raise
    # asked again AFTER the build (it read Kalshi's prices; a long one ran 38 s):
    # a build that straddled the first bell is neither filed nor published, and
    # the last pre-fight payload stays on the tab
    if ufc_sim.card_started(board):
        return 0
    ensure_logged(payload)
    boardshare.put(NAME, payload)
    return 1
