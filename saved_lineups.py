"""The owner's saved DFS lineups, NBA and NFL Classic (2026-12-22; the owner: "Add a save button where I can save a
lineup. Just holding the website does nothing for me on my phone, it will reset the site ... Then I can just tap or
click it and it brings it back up"; and the same for football: "Yes go for it we need it").

One small private file on the server beside the ledger, so a lineup saved on the phone opens on the computer too. A
saved lineup is DraftKings' ids in its slot order, his confirmations among its players (NBA), and where its player
pool comes from: DraftKings' draft group, read again when he opens it (the statuses are then the newest), or the text
of a file he pasted or uploaded (NBA), kept once a file. The names, salaries and start times on the list are read out
of the file or the pool here, never taken from the page.

These are his own lineups. The file is gitignored, every route refuses the automation token on its presence (a
workflow that pulled them would publish them on the public data branch), and nothing else in Vigil reads it: no
grading, no learning record, no model. One door answers the PC: the late swap run on a saved lineup by itself, for the
email his own PC sends him (/api/pc/swaps; POST, and no workflow may name it). It is Vigil's copy only; the DraftKings
entry is his to change.
"""
import json
import os
import secrets
import time

import errlog

VERSION = 1
MAX_SAVED = 40                    # a sport: he plays a handful a night; past it he is told, and nothing is dropped
KEEP_AFTER_S = 2 * 86400          # a lineup goes two days after its slate's last game started
# When Vigil runs Late swap on a saved lineup by itself: seconds before each start time (the owner, 2026-12-23: "could you
# have it actually run the late swap then email me if there's a better lineup option?"). Basketball: half an hour before a
# tip most injury news is in and he has time to act; at fifteen minutes the starters are (due at thirty, the watch reads
# every five, the PC simulates a change in one or two); five minutes catches the late scratch. It was twelve and five, and
# the first night's email came five minutes before the lock ("I wish I would have seen it earlier"). Football's inactive
# lists come out 90 minutes before each kickoff; the second look catches a name DraftKings marked late.
LOOKS_S = {"nba": (30 * 60, 15 * 60, 5 * 60), "nfl": (80 * 60, 15 * 60)}
_LOCK = "nba_saved"               # the first version's name: an old worker and a new one lock the same file at a swap


def path():
    """vigil_lineups.json beside the ledger database (on Render's disk with it); VIGIL_LINEUPS_PATH overrides."""
    explicit = os.environ.get("VIGIL_LINEUPS_PATH")
    if explicit:
        return explicit
    import store
    return os.path.join(os.path.dirname(os.path.abspath(store.DB_PATH)), "vigil_lineups.json")


def _lock():
    import nba_dfs_live
    return nba_dfs_live._FileLock(_LOCK)


def _read(locked=False):
    """The file, or an empty one when there is none. A damaged one is ledgered, and set aside (`.bad`), never written
    over, by a caller that holds the lock: a reader that moved it could move the good file another worker had just
    put in its place. A disk error is raised, so a save can never replace what it could not read."""
    p = path()
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        if not (isinstance(d, dict) and isinstance(d.get("lineups"), list) and isinstance(d.get("files"), dict)
                and all(isinstance(r, dict) and isinstance(r.get("ids"), list) for r in d["lineups"])):
            raise ValueError("not the shape of the saved lineups")
        return d
    except FileNotFoundError:
        pass
    except ValueError as e:
        errlog.note("NBASAVE-damaged", e)
        if not locked:
            raise ValueError("the file they are kept in is damaged; saving a lineup sets it aside and starts a new one")
        os.replace(p, p + ".bad")
    return {"version": VERSION, "lineups": [], "files": {}}


def _write(d):
    p = path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, separators=(",", ":"))
    os.replace(tmp, p)


def _live(d, now):
    return [r for r in d["lineups"] if (r.get("last_ts") or r.get("ts") or 0) + KEEP_AFTER_S > now]


def _row(r, now):
    """One line of the list: everything the page needs to name it and open it, never the file's text."""
    out = {k: r.get(k) for k in ("id", "ts", "mode", "dg", "ids", "players", "salary", "games", "first_ts", "last_ts",
                                 "confirmed", "changed_ts")}
    out["over"] = bool(r.get("last_ts") and r["last_ts"] <= now)
    out["look"], out["settings"] = r.get("look"), r.get("settings")
    return out


def starts_ahead(r, now=None):
    """The slate's start times still ahead at which this lineup has somebody who has not started: he locks then, or
    could be replaced by somebody who does. A lineup with an empty slot is not one yet. A row saved before the times
    were kept has its slate's first and last."""
    now = time.time() if now is None else now
    if not all(r["ids"]):
        return []
    waves = r.get("waves") or sorted({t for t in (r.get("first_ts"), r.get("last_ts")) if t})
    starts = r.get("starts") or [r.get("last_ts")]
    return [w for w in waves if w > now and any(t is not None and t >= w for t in starts)]


def looks(now=None, sport=None):
    """The looks Late swap owes the saved lineups, soonest first: [{sport, wave_ts (the start time it is for), due_ts,
    ids (the saved lineups' own)}]. One due and not past its start is listed until then. A lineup saved after a look
    was due had just been looked at, so that one is left out."""
    now = time.time() if now is None else now
    out = {}
    for r in _live(_read(), now):
        sp = _sport(r)
        if sport not in (None, sp):
            continue
        for w in starts_ahead(r, now):
            for lead in LOOKS_S[sp]:
                if (r.get("ts") or 0) < w - lead:
                    out.setdefault((w - lead, w, sp), []).append(r["id"])
    return [{"sport": sp, "wave_ts": w, "due_ts": due, "ids": ids} for (due, w, sp), ids in sorted(out.items())]


def get(ident):
    """One saved lineup whole, with its file's text when it was not a DraftKings slate's (`file`), or None."""
    d = _read()
    r = next((x for x in d["lineups"] if x.get("id") == ident), None)
    return r and dict(r, sport=_sport(r), file=None if r.get("dg") else d["files"].get(r.get("sig")))


def note_look(ident, act, why=None, now=None, of=None):
    """Remember what the last look at a saved lineup found, for his page: `act` something to change, `why` it could not
    look. False when that lineup is no longer the one looked at: saved again since (`of`, its time), or deleted."""
    now = time.time() if now is None else now
    with _lock():
        d = _read(locked=True)
        r = next((x for x in d["lineups"] if x.get("id") == ident), None)
        if r is None or of not in (None, r.get("ts")):
            return False
        r["look"] = {"ts": now, "act": bool(act), "why": str(why)[:200] if why else None}
        _write(d)
    return True


def _sport(r):
    return r.get("sport") or "nba"          # the first version's rows carry none


def listing(now=None, sport="nba"):
    """One sport's saved lineups, newest first."""
    now = time.time() if now is None else now
    return [_row(r, now) for r in sorted((r for r in _live(_read(), now) if _sport(r) == sport),
                                         key=lambda r: -(r.get("ts") or 0))]


def file_of(ident):
    """The kept text of a lineup saved off a pasted or uploaded file (csv, when its words were read, its name), or None
    -- one saved off a DraftKings slate keeps none: the slate is read again."""
    d = _read()
    r = next((x for x in d["lineups"] if x.get("id") == ident), None)
    return d["files"].get(r.get("sig")) if r and not r.get("dg") else None


def _kept_settings(x):
    """The page's build settings, kept so that Vigil's own look asks for what his Late swap button would: a small
    dict, or none."""
    return x if isinstance(x, dict) and len(json.dumps(x)) <= 8000 else None


def save(slate, text, lineup, confirmed=(), dg=None, source="", replace=None, now=None, settings=None, model=None):
    """Keeps one lineup and returns its id. `slate` is nba_dfs.parse_csv's (with file_ts / file_dated) of `text`;
    `lineup` the upload ids in its slot order, "" for an empty slot; `confirmed` the ids he has confirmed (kept for
    this lineup's players only); `replace` the saved lineup this one is a change of; `settings` and `model` the page's
    build settings and minutes model. The same lineup saved again is the same one. ValueError says what is wrong, in
    words for the card."""
    now = time.time() if now is None else now
    ids = [str(x or "").strip() for x in lineup]
    if len(ids) != len(slate["slots"]):
        raise ValueError(f"a {slate['mode']} lineup is {len(slate['slots'])} players in DraftKings' slot order")
    if not any(ids):
        raise ValueError("the lineup is empty")
    P, players, mine, at = slate["players"], [], set(), []
    for slot, ident in zip(slate["slots"], ids):
        if not ident:
            players.append({"slot": slot, "name": "", "team": "", "salary": 0})
            at.append(None)
            continue
        hit = slate["rows"].get(ident)
        if hit is None:
            raise ValueError(f"the player in {slot} is not in this salary file")
        p = P[hit[0]]
        mine.add(p["id"])
        at.append(p["start_ts"])
        players.append({"slot": slot, "name": p["name"], "team": p["team"],
                        "salary": (p["cpt_salary"] if hit[1] == "CPT" else p["salary"]) or 0})
    starts = [p["start_ts"] for p in P if p["start_ts"]]
    dg = str(dg) if dg and str(dg).isdigit() and len(str(dg)) <= 12 else None
    conf = {str(x) for x in confirmed}
    rec = {"sport": "nba", "ts": now, "mode": slate["mode"], "dg": dg, "sig": slate["signature"], "ids": ids,
           "players": players, "salary": sum(x["salary"] for x in players), "games": len(slate["games"]),
           "first_ts": min(starts, default=None), "last_ts": max(starts, default=None),
           "waves": sorted(set(starts)), "starts": at, "look": None, "settings": _kept_settings(settings),
           "model": str(model)[:20] if model else None,
           "confirmed": sorted(mine & conf)}
    return _keep(rec, replace, now, None if dg else {"csv": text, "csv_ts": slate.get("file_ts"),
                                                     "undated": slate.get("file_dated") is False,
                                                     "source": str(source or "")[:80]})


def save_nfl(players, read, dg, replace=None, now=None):
    """Keeps one NFL Classic lineup and returns its id. `players`: nfl_lateswap.resolve's nine pool rows in slot order;
    `read`: what nfl_lateswap.pool read with them (the slate's games and kickoffs); `dg` DraftKings' draft group."""
    from nfl_lateswap import SLOTS
    now = time.time() if now is None else now
    rec = {"sport": "nfl", "ts": now, "mode": "classic", "dg": str(int(dg)), "sig": None, "ids": [p["id"] for p in players],
           "players": [{"slot": s, "name": p["name"], "team": p["team"], "salary": p["salary"]}
                       for s, p in zip(SLOTS, players)],
           "salary": sum(p["salary"] for p in players), "games": read["games"], "first_ts": read["first_ts"],
           "last_ts": read["last_ts"], "waves": read.get("waves") or [], "starts": [p.get("start_ts") for p in players],
           "look": None, "confirmed": []}
    return _keep(rec, replace, now)


def _keep(rec, replace, now, file=None):
    """Files one record: over the saved lineup it is a change of (`replace`) or the same lineup of the same slate, else
    as a new one."""
    ids, sport = rec["ids"], rec["sport"]
    with _lock():
        d = _read(locked=True)
        rows = _live(d, now)
        at = next((r for r in rows if replace and r.get("id") == replace and _sport(r) == sport), None) \
            or next((r for r in rows if r["ids"] == ids and _sport(r) == sport
                     and (r.get("dg"), r.get("sig")) == (rec["dg"], rec["sig"])), None)
        if at is None:
            if sum(_sport(r) == sport for r in rows) >= MAX_SAVED:
                raise ValueError(f"{MAX_SAVED} lineups are saved already: delete one first")
            at = {"id": secrets.token_hex(6)}
            rows.append(at)
        elif set(at["ids"]) != set(ids):
            at["changed_ts"] = now                 # other players: Late swap asks more of the next change (nba_dfs.swap_bar)
        at.update(rec)
        if file is not None:
            d["files"][rec["sig"]] = file
        used = {r.get("sig") for r in rows if not r.get("dg")}
        _write({"version": VERSION, "lineups": rows, "files": {k: v for k, v in d["files"].items() if k in used}})
    return at["id"]


def delete(ident, now=None):
    """Forgets one saved lineup (and its file's text when no other uses it). True when it was there."""
    now = time.time() if now is None else now
    with _lock():
        d = _read(locked=True)
        rows = [r for r in _live(d, now) if r.get("id") != ident]
        found = any(r.get("id") == ident for r in d["lineups"])
        used = {r.get("sig") for r in rows if not r.get("dg")}
        _write({"version": VERSION, "lineups": rows, "files": {k: v for k, v in d["files"].items() if k in used}})
    return found
