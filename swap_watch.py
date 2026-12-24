"""Late swap run on a saved lineup by itself, and whether the answer is worth an email (2026-12-23; the owner: "could you
have it actually run the late swap then email me if there's a better lineup option?").

The answer is the page's own: nba_dfs.late_swap with the settings and the confirmations he saved the lineup with,
nfl_lateswap.answer for football. What is decided here is only whether it is worth telling him:

  - somebody of his who has not started is OUT: always, with the replacement (or that none fits);
  - basketball: somebody of his is doubtful or questionable now and he has not confirmed him: always, because Late swap
    leaves such a man out and he may not know;
  - otherwise the change is worth making by the card's own rule (nba_dfs.swap_bar, nfl_lateswap.WORTH_PTS). Under that it is
    noise: every projection misses by more.

A man whose status could not be READ is not news about him. He is kept in the lineup, and the look counts as one that
could not be made, so the email says to look himself instead of trading a healthy player away.
"""
import nfl_lateswap

_MEASURE = {"mean": "projected points", "median": "points (sum of medians)", "floor": "points (sum of floors)",
            "ceiling": "points (sum of ceilings)"}


def none(**k):
    """A verdict with nothing to tell him; `error`: the look could not be made. `by_ts`, on one with something to change:
    when he has to have done it by (_by)."""
    return dict({"act": False, "lineup": [], "out": [], "doubt": [], "gain": None, "measure": _MEASURE["mean"],
                 "note": None, "error": None, "by_ts": None}, **k)


def _by(now, starts):
    """The first start still ahead among the men a change touches: DraftKings locks each man at his own game's start, so
    that is when the change can no longer be made whole. Not the slate's next start: the first night's email said "before
    5:00" of a change nobody in it played before 5:30."""
    return min((t for t in starts if t and t > now), default=None)


def _rows(slots, was, names):
    return [{"slot": s, "name": n, "was": w if w != n else None} for s, w, n in zip(slots, was, names)]


def nba(slate, pj, rec, now):
    """The verdict on a saved NBA lineup. `slate`, `pj`: the pool and its projections as the page's request reads them."""
    import nba_dfs as N
    P, proj = slate["players"], (pj or {}).get("players") or {}
    pids = [N._pid_of(slate, x) for x in rec["ids"]]
    if None in pids:
        return none(error="DraftKings no longer lists every player of this lineup")
    ahead = [pid for pid in pids if P[pid]["start_ts"] and P[pid]["start_ts"] > now]
    if not ahead:
        return none()
    if not (pj or {}).get("available"):
        return none(error=(pj or {}).get("why") or "the projections are not available")
    # every confirmation he had when he saved it, as his own Late swap button sends them
    conf = [x for x in dict.fromkeys(list(rec.get("confirmed") or []) + list((rec.get("settings") or {}).get("confirmed") or []))
            if N._pid_of(slate, x) is not None]
    gates = N.gate_pool(slate, pj, now=now, confirmed=conf)
    held = [pid for pid in ahead if not gates[pid]["allowed"]]
    out = [pid for pid in held if gates[pid]["level"] == "out"]
    doubt = [pid for pid in held if gates[pid]["level"] in ("doubtful", "questionable")]
    unread = [pid for pid in held if pid not in out and pid not in doubt]
    v = none(out=[P[x]["name"] for x in out], doubt=[f"{P[x]['name']} ({gates[x]['level']})" for x in doubt],
               act=bool(out or doubt), by_ts=_by(now, [P[x]["start_ts"] for x in out + doubt]))
    if unread:
        v["note"] = "no fresh injury read for " + ", ".join(P[x]["name"] for x in unread)
    if slate["mode"] != "classic":                # one game: no late swap, only who will not play
        return v if v["act"] or not unread else dict(v, error=v["note"])
    S = dict(rec.get("settings") or {}, confirmed=conf + [P[x]["id"] for x in unread])
    res = N.late_swap(slate, pj, rec["ids"], S, now=now)
    if res.get("error"):
        return dict(v, note=f"no replacement was found: {res['error']}") if v["act"] else dict(v, error=res["error"])
    S = N._settings(S, slate)
    goal = "mean" if S["objective"] == "value" else S["objective"]        # points per $1K is not a size in points

    def total(pp):
        return sum(N._obj_value(goal, proj[x], S["floor_q"], S["ceil_q"]) or 0.0 for x in pp if x in proj and x not in out)
    new = [r["pid"] for r in res["lineup"]["lineup"]]
    v["gain"] = round(total(new) - total(pids), 1)
    v["measure"] = _MEASURE[goal]
    if set(new) != set(pids) and (v["act"] or v["gain"] >= N.swap_bar(rec.get("changed_ts"), now)):
        v.update(act=True, lineup=_rows(slate["slots"], [P[x]["name"] for x in pids], [P[x]["name"] for x in new]),
                 by_ts=_by(now, [P[x]["start_ts"] for a, b in zip(pids, new) if a != b for x in (a, b)]))
    return v if v["act"] or not unread else dict(v, error=v["note"])


def nfl(rec, now):
    """The verdict on a saved NFL Classic lineup."""
    a = nfl_lateswap.answer(int(rec["dg"]), [{"slot": s, "id": x} for s, x in zip(nfl_lateswap.SLOTS, rec["ids"])], now=now)
    return nfl_verdict(a, now)


def nfl_verdict(a, now):
    rows, fix, better = a["rows"], a["fix"] or {}, a["better"] or {}
    if all(r["locked"] for r in rows):
        return none()
    v = none(out=list(a["out"]), act=bool(a["out"]),
             by_ts=_by(now, [r["start_ts"] for r in rows if r["name"] in a["out"]]))
    old = int((now - (a["read"].get("status_ts") or now)) / 60)
    if old >= 10:
        v["note"] = f"DraftKings' statuses here are {old} minutes old: check your open players on DraftKings too"
    pick = better if better.get("worth") else fix if fix.get("ids") else None
    if pick:
        v.update(act=True, gain=round(pick["proj"] - sum(r["proj"] or 0.0 for r in rows if r["locked"] or not r["out"]), 1),
                 lineup=_rows(nfl_lateswap.SLOTS, [r["name"] for r in rows], pick["names"]),
                 by_ts=_by(now, [t for r, i, s in zip(rows, pick["ids"], pick["starts"]) if r["id"] != i
                                 for t in (r["start_ts"], s)]))
    elif v["act"]:
        v["note"] = "no legal replacement was found" + (f"; {v['note']}" if v["note"] else "")
    # "nothing better" off statuses from before the inactives is not an answer
    return v if v["act"] or old < 10 else dict(v, error=v["note"])
