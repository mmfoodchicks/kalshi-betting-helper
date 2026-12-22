"""The owner's saved NBA DFS lineups (2026-12-22; the owner: "Add a save button where I can save a lineup. Just holding
the website does nothing for me on my phone, it will reset the site ... Then I can just tap or click it and it brings
it back up").

One small private file on the server beside the ledger, so a lineup saved on the phone opens on the computer too. A
saved lineup is the upload ids in DraftKings' slot order, his confirmations among its players, and where its player
pool comes from: DraftKings' draft group, read again when he opens it (the statuses are then the newest), or the text
of a file he pasted or uploaded, kept once a file. The names, salaries and start times on the list are read out of the
file here, never taken from the page.

These are his own lineups. The file is gitignored, every route refuses the automation token on its presence (a
workflow that pulled them would publish them on the public data branch), and nothing else in Vigil reads it: no
grading, no learning record, no model. It is Vigil's copy only; the DraftKings entry is his to change.
"""
import json
import os
import secrets
import time

import errlog

VERSION = 1
MAX_SAVED = 40                    # he plays a handful a night; past it he is told, and nothing is dropped behind his back
KEEP_AFTER_S = 2 * 86400          # a lineup goes two days after its slate's last game started
_LOCK = "nba_saved"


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
                                 "confirmed")}
    out["over"] = bool(r.get("last_ts") and r["last_ts"] <= now)
    return out


def listing(now=None):
    """The saved lineups, newest first."""
    now = time.time() if now is None else now
    return [_row(r, now) for r in sorted(_live(_read(), now), key=lambda r: -(r.get("ts") or 0))]


def file_of(ident):
    """The kept text of a lineup saved off a pasted or uploaded file (csv, when its words were read, its name), or None
    -- one saved off a DraftKings slate keeps none: the slate is read again."""
    d = _read()
    r = next((x for x in d["lineups"] if x.get("id") == ident), None)
    return d["files"].get(r.get("sig")) if r and not r.get("dg") else None


def save(slate, text, lineup, confirmed=(), dg=None, source="", replace=None, now=None):
    """Keeps one lineup and returns its id. `slate` is nba_dfs.parse_csv's (with file_ts / file_dated) of `text`;
    `lineup` the upload ids in its slot order, "" for an empty slot; `confirmed` the ids he has confirmed (kept for
    this lineup's players only); `replace` the saved lineup this one is a change of. The same lineup saved again is
    the same one. ValueError says what is wrong, in words for the card."""
    now = time.time() if now is None else now
    ids = [str(x or "").strip() for x in lineup]
    if len(ids) != len(slate["slots"]):
        raise ValueError(f"a {slate['mode']} lineup is {len(slate['slots'])} players in DraftKings' slot order")
    if not any(ids):
        raise ValueError("the lineup is empty")
    P, players, mine = slate["players"], [], set()
    for slot, ident in zip(slate["slots"], ids):
        if not ident:
            players.append({"slot": slot, "name": "", "team": "", "salary": 0})
            continue
        hit = slate["rows"].get(ident)
        if hit is None:
            raise ValueError(f"the player in {slot} is not in this salary file")
        p = P[hit[0]]
        mine.add(p["id"])
        players.append({"slot": slot, "name": p["name"], "team": p["team"],
                        "salary": (p["cpt_salary"] if hit[1] == "CPT" else p["salary"]) or 0})
    starts = [p["start_ts"] for p in P if p["start_ts"]]
    dg = str(dg) if dg and str(dg).isdigit() and len(str(dg)) <= 12 else None
    conf = {str(x) for x in confirmed}
    rec = {"ts": now, "mode": slate["mode"], "dg": dg, "sig": slate["signature"], "ids": ids, "players": players,
           "salary": sum(x["salary"] for x in players), "games": len(slate["games"]),
           "first_ts": min(starts, default=None), "last_ts": max(starts, default=None),
           "confirmed": sorted(mine & conf)}
    with _lock():
        d = _read(locked=True)
        rows = _live(d, now)
        at = next((r for r in rows if replace and r.get("id") == replace), None) \
            or next((r for r in rows if r["ids"] == ids and (r.get("dg"), r.get("sig")) == (dg, rec["sig"])), None)
        if at is None:
            if len(rows) >= MAX_SAVED:
                raise ValueError(f"{MAX_SAVED} lineups are saved already: delete one first")
            at = {"id": secrets.token_hex(6)}
            rows.append(at)
        at.update(rec)
        if dg is None:
            d["files"][rec["sig"]] = {"csv": text, "csv_ts": slate.get("file_ts"),
                                      "undated": slate.get("file_dated") is False, "source": str(source or "")[:80]}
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
