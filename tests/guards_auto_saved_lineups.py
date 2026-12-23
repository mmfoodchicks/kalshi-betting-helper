"""Guards for the owner's saved DFS lineups, NBA and NFL Classic (saved_lineups, 2026-12-22; section SV).

The owner: "Add a save button where I can save a lineup ... on my phone, it will reset the site ... Then I can just tap
or click it and it brings it back up." The page's own run (save, reload with the browser emptied, one tap) is UI1 in
tests/guards_auto_nba_held.py; these hold the store and the door.

  SV1  what is kept: the ids in slot order, names / teams / salaries / starts read from the FILE and not from the page,
       his confirmations for that lineup's players only, a showdown captain at his captain price, an empty slot; a
       player not in the file, an empty lineup or the wrong number of slots is refused in words; the same lineup saved
       twice is one, a change replaces its own copy, a DraftKings slate keeps no text and a pasted file's is kept once
       and goes with its last lineup
  SV2  nothing is lost or grows: two processes saving at once both land; the 41st is refused and drops nothing; a
       lineup goes two days after its slate's last tip; a damaged file is said to be one and set aside by the next
       save, never by a reader and never written over; a disk error is an error, not an empty list
  SV4  football beside basketball: an NFL Classic lineup is kept with its slate, slots, prices and kickoffs, each sport
       lists its own, a change never lands on the other sport's copy, the cap is a sport's own, and the lineups saved by
       the first version (no sport named) are basketball's
  SV3  the door: the route answers his page; the automation token is refused on its presence, valid or not, reading and
       writing; the file is gitignored and no workflow or PC code asks for it

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_saved_lineups.py      # exits 1 on any failed check
"""
import glob
import json
import os
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_FIX = os.path.join(_ROOT, "research", "data", "fixtures", "nba_dfs")


def _text(n):
    with open(os.path.join(_FIX, f"DKSalaries_{n}.csv"), encoding="utf-8") as fh:
        return fh.read()


class _Store(object):
    """The store on a file of its own, and the errors it ledgers."""

    def __enter__(self):
        import errlog
        self.tmp = tempfile.TemporaryDirectory(prefix="nbasaved_guard_")
        self.path = os.path.join(self.tmp.name, "vigil_lineups.json")
        self.keep, self.note = os.environ.get("VIGIL_LINEUPS_PATH"), errlog.note
        os.environ["VIGIL_LINEUPS_PATH"] = self.path
        self.noted = []
        errlog.note = lambda i, *a, **k: self.noted.append(i)
        return self

    def __exit__(self, *a):
        import errlog
        errlog.note = self.note
        os.environ.pop("VIGIL_LINEUPS_PATH")
        if self.keep is not None:
            os.environ["VIGIL_LINEUPS_PATH"] = self.keep
        self.tmp.cleanup()

    def raw(self):
        with open(self.path, encoding="utf-8") as fh:
            return json.load(fh)


def _lineup(slate, skip=()):
    """Some eight players in legal slots (the store does not judge a lineup; the ids and slots are what it keeps)."""
    out, used = [], set(skip)
    for slot in slate["slots"]:
        p = next(p for p in slate["players"] if p["id"] not in used and (slot == "CPT" or slot in p["slots"]))
        used.add(p["id"])
        out.append(p["cpt_id"] if slot == "CPT" else p["id"])
    return out


def _err(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError as e:
        return str(e)
    return None


def _keep_checks(ck):
    import nba_dfs as N
    import saved_lineups as V
    text, sd_text = _text(157582), _text(157733)
    s = dict(N.parse_csv(text), file_ts=1796250000.0, file_dated=False)
    sd = dict(N.parse_csv(sd_text), file_ts=1796250000.0, file_dated=True)
    by = {p["id"]: p for p in s["players"]}
    starts = [p["start_ts"] for p in s["players"] if p["start_ts"]]
    now = min(starts) - 3600
    with _Store() as E:
        a = _lineup(s)
        other = next(p["id"] for p in s["players"] if p["id"] not in a)
        ia = V.save(s, text, a, confirmed=[a[2], other, "999"], source="pasted text", now=now)
        r = V.listing(now)[0]
        kept = (r["id"] == ia and r["ids"] == a and r["confirmed"] == [a[2]] and r["dg"] is None and r["mode"] == "classic"
                and [(x["slot"], x["name"], x["team"], x["salary"]) for x in r["players"]]
                == [(sl, by[i]["name"], by[i]["team"], by[i]["salary"]) for sl, i in zip(s["slots"], a)]
                and r["salary"] == sum(by[i]["salary"] for i in a) and r["games"] == len(s["games"])
                and (r["first_ts"], r["last_ts"]) == (min(starts), max(starts)) and r["over"] is False
                and "csv" not in json.dumps(r) and V.listing(max(starts) + 1)[0]["over"] is True)
        f = V.file_of(ia)
        file_ok = f["csv"] == text and f["csv_ts"] == 1796250000.0 and f["undated"] is True and f["source"] == "pasted text"
        # the same lineup again is the same one; a change replaces its own copy; a second one shares the file's text
        again = V.save(s, text, a, confirmed=[], now=now + 5)
        b = a[:7] + [other]
        ch = V.save(s, text, b, replace=ia, now=now + 9)
        two = V.save(s, text, a, now=now + 12)
        L = V.listing(now + 20)
        replaced = (again == ia == ch and two != ia and [(x["id"], x["ids"]) for x in L] == [(two, a), (ia, b)]
                    and L[1]["ts"] == now + 9 and len(E.raw()["files"]) == 1)
        # off a DraftKings slate: its draft group and no text; a replaced copy that is gone is saved as a new one
        g = V.save(s, text, a, dg="158396", replace="gone", now=now + 30)
        dg_ok = V.listing(now + 31)[0]["dg"] == "158396" and g not in (ia, two) and V.file_of(g) is None
        gone = V.delete(ia, now + 40), len(E.raw()["files"]), V.delete(two, now + 41), len(E.raw()["files"]), V.delete("nope", now + 42)
        # showdown: the captain by his captain row; an empty slot is kept as one
        cap = _lineup(sd)
        part = cap[:3] + [""] * 3
        V.save(sd, sd_text, part, confirmed=[p["id"] for p in sd["players"]], now=now + 50)
        x = V.listing(now + 51)[0]
        c = sd["players"][sd["rows"][cap[0]][0]]
        sd_ok = (x["mode"] == "showdown" and x["ids"] == part and x["players"][0] == {"slot": "CPT", "name": c["name"],
                 "team": c["team"], "salary": c["cpt_salary"]} and x["players"][5]["name"] == "" and c["id"] in x["confirmed"]
                 and len(x["confirmed"]) == 3)
        bad = [_err(V.save, s, text, a[:7], now=now), _err(V.save, s, text, [""] * 8, now=now),
               _err(V.save, s, text, a[:7] + ["12345"], now=now), _err(V.save, sd, sd_text, a, now=now)]
        n = len(V.listing(now + 60))
        odd = V.save(s, text, b, dg="../../x", now=now + 61)
        ok = [kept, file_ok, replaced, dg_ok, gone == (True, 1, True, 0, False), sd_ok, all(bad), "UTIL" in (bad[2] or ""),
              n == 2, next(r for r in V.listing(now + 62) if r["id"] == odd)["dg"] is None, not E.noted]
    ck("SV1 a saved lineup is the upload ids in slot order with the names, teams, salaries and starts read from the FILE, "
       "his confirmations for its own players only, a showdown captain at his captain price and an empty slot as one; the "
       "same lineup saved twice is one, a change replaces its own copy, a DraftKings slate keeps no text and a pasted "
       "file's is kept once and goes with its last lineup; the wrong number of slots, an empty lineup or a player not in "
       "the file is refused in words", all(ok), str((ok, bad)))


_PROC = """
import sys, time
sys.path.insert(0, sys.argv[1])
import nba_dfs as N, saved_lineups as V
text = open(sys.argv[2], encoding="utf-8").read(); s = N.parse_csv(text); k = int(sys.argv[3])
ids = [p["id"] for p in s["players"]]
for j in range(12):
    V.save(s, text, ids[k * 20 + j: k * 20 + j + 8], now=float(sys.argv[4]) + j)
"""


def _safe_checks(ck):
    import nba_dfs as N
    import saved_lineups as V
    text = _text(157582)
    s = N.parse_csv(text)
    ids = [p["id"] for p in s["players"]]
    last = max(p["start_ts"] for p in s["players"] if p["start_ts"])
    now = last - 9000
    with _Store() as E:
        ps = [subprocess.Popen([sys.executable, "-c", _PROC, _ROOT, os.path.join(_FIX, "DKSalaries_157582.csv"), str(k),
                                str(now)], env=dict(os.environ), stderr=subprocess.PIPE) for k in range(3)]
        errs = [p.communicate(timeout=120)[1][-300:] for p in ps]
        both = len(V.listing(now + 60)) == 36 and all(p.returncode == 0 for p in ps)
        for j in range(4):
            V.save(s, text, ids[70 + j: 78 + j], now=now + 50)
        full = _err(V.save, s, text, ids[90:98], now=now + 51)
        still = len(V.listing(now + 60))
        # a change to a saved one still fits when the list is full
        one = V.listing(now + 60)[0]
        V.save(s, text, one["ids"][:7] + [ids[99]], replace=one["id"], now=now + 52)
        keeps = (len(V.listing(last + V.KEEP_AFTER_S - 5)), len(V.listing(last + V.KEEP_AFTER_S + 5)))
        V.save(s, text, ids[:8], now=last + V.KEEP_AFTER_S + 6)       # an old slate's: written, and gone with the rest
        swept = len(E.raw()["lineups"])
        clean = not E.noted
        # a damaged file: set aside and said so, and the next save starts a new one
        with open(E.path, "w", encoding="utf-8") as fh:
            fh.write('{"lineups": [')
        said = _err(V.listing, now)
        left = not os.path.exists(E.path + ".bad") and E.noted == ["NBASAVE-damaged"]      # a reader never moves it
        V.save(s, text, ids[:8], now=now)
        with open(E.path + ".bad", encoding="utf-8") as fh:
            aside = fh.read() == '{"lineups": [' and len(V.listing(now)) == 1
        # a disk that fails is an error, never an empty list to save over
        real = V.open if hasattr(V, "open") else None
        V.open = lambda *a, **k: (_ for _ in ()).throw(PermissionError("disk"))
        raised = []
        for fn in (lambda: V.listing(now), lambda: V.save(s, text, ids[1:9], now=now), lambda: V.delete("x", now)):
            try:
                fn()
            except OSError:
                raised.append(True)
        if real is None:
            del V.open
        after = len(V.listing(now))
        ok = [both, "40 lineups are saved" in (full or ""), still == 40, keeps == (40, 0), swept == 1, clean,
              "damaged" in (said or ""), left, aside, raised == [True] * 3, after == 1]
    ck("SV2 nothing is lost and nothing grows: three processes saving at once all land; the 41st lineup is refused in "
       "words and drops nothing, while a change to a saved one still fits; a lineup goes two days after its slate's last "
       "tip; a damaged file is said to be one, and set aside by the next save under its lock, never by a reader and "
       "never written over; a disk error is an error, not an empty list",
       all(ok), str((ok, errs, full, keeps)))


def _sport_checks(ck):
    import nba_dfs as N
    import saved_lineups as V
    text = _text(157582)
    s = N.parse_csv(text)
    ids = [p["id"] for p in s["players"]]
    now = max(p["start_ts"] for p in s["players"] if p["start_ts"]) - 9000
    read = {"games": 3, "first_ts": now - 60, "last_ts": now + 26000}

    def nine(k):
        return [{"id": str(k * 100 + i), "name": f"Man {k}-{i}", "team": "BUF", "salary": 5000 + i} for i in range(9)]
    with _Store() as E:
        a = V.save(s, text, ids[:8], dg="158396", now=now)
        f = V.save_nfl(nine(1), read, 158575, now=now + 1)
        r = V.listing(now + 2, "nfl")
        kept = (len(r) == 1 and r[0]["id"] == f and r[0]["dg"] == "158575" and r[0]["mode"] == "classic" and r[0]["games"] == 3
                and [p["slot"] for p in r[0]["players"]] == ["QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "DST"]
                and r[0]["ids"] == [p["id"] for p in nine(1)] and r[0]["salary"] == sum(p["salary"] for p in nine(1))
                and (r[0]["first_ts"], r[0]["last_ts"]) == (now - 60, now + 26000) and r[0]["over"] is False)
        apart = [x["id"] for x in V.listing(now + 2)] == [a] and [x["id"] for x in V.listing(now + 2, "nba")] == [a]
        again = V.save_nfl(nine(1), read, 158575, now=now + 3) == f
        change = V.save_nfl(nine(2), read, 158575, replace=f, now=now + 4) == f and len(V.listing(now + 5, "nfl")) == 1
        # another slate's same nine is another lineup; a change pointed at the other sport's copy is a new one of its own
        other = V.save_nfl(nine(2), read, 158577, now=now + 6) != f
        cross = V.save_nfl(nine(3), read, 158575, replace=a, now=now + 7) != a and [x["id"] for x in V.listing(now + 8)] == [a]
        for k in range(4, 4 + V.MAX_SAVED - 3):
            V.save_nfl(nine(k), read, 158575, now=now + 9)
        full = _err(V.save_nfl, nine(99), read, 158575, now=now + 10)
        own = V.save(s, text, ids[8:16], dg="158396", now=now + 11) != a and len(V.listing(now + 12)) == 2
        cap = "delete one first" in (full or "") and len(V.listing(now + 12, "nfl")) == V.MAX_SAVED
        # the first version wrote no sport: those are basketball's, and still open, change and delete
        d = E.raw()
        for x in d["lineups"]:
            if x["sport"] == "nba":
                del x["sport"]
        with open(E.path, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        old = ({x["id"] for x in V.listing(now + 13)} >= {a} and a not in {x["id"] for x in V.listing(now + 13, "nfl")}
               and V.save(s, text, ids[1:9], dg="158396", replace=a, now=now + 14) == a and V.delete(a, now + 15))
        ok = [kept, apart, again, change, other, cross, cap, own, old, not E.noted]
    ck("SV4 football beside basketball: an NFL Classic lineup is kept with its slate, slots, prices and kickoffs; each "
       "sport lists only its own; the same nine saved again is one, on another slate another; a change goes over its own "
       "copy and never the other sport's; forty is each sport's own; the lineups the first version saved, with no sport "
       "named, are still basketball's to list, change and delete", all(ok), str((ok, full)))


def _door_checks(ck):
    import app as A
    text = _text(157582)
    import nba_dfs as N
    s = N.parse_csv(text)
    a = _lineup(s)
    with _Store() as E:
        c = A.app.test_client()
        url = "/api/nba/dfs/saved"
        body = {"action": "save", "lineup": a, "confirmed": [a[0]], "csv": text, "csv_ts": time.time() - 60, "source": "your file x.csv"}
        import saved_lineups as V
        keep = V.KEEP_AFTER_S
        V.KEEP_AFTER_S = 10 ** 9                                       # the fixture's slate is an old one
        try:
            r = c.post(url, json=body)
            d = r.get_json()
            got = c.get(url).get_json()["lineups"]
            f = c.get(url + "?id=" + d["id"]).get_json()
            answers = (r.status_code == 200 and d["lineups"] == got and got[0]["ids"] == a and got[0]["confirmed"] == [a[0]]
                       and f["csv"] == text and f["source"] == "your file x.csv" and c.get(url + "?id=nope").status_code == 404)
            bad = [c.post(url, json=b).status_code for b in (dict(body, lineup="x"), dict(body, lineup=a[:7] + ["1"]),
                                                             dict(body, csv=""), {"action": "clear"}, {})]
            before = E.raw()
            shut = []
            for tok in ("anything", os.environ.get("SIM_TOKEN") or "wrong"):
                h = {"X-Sim-Token": tok}
                for q in (c.get(url, headers=h), c.get(url + "?id=" + d["id"], headers=h), c.post(url, json=body, headers=h),
                          c.post(url, json={"action": "delete", "id": d["id"]}, headers=h)):
                    shut.append(q.status_code in (401, 403) and a[0] not in q.get_data(as_text=True))
            untouched = E.raw() == before
            dl = c.post(url, json={"action": "delete", "id": d["id"]}).get_json()
        finally:
            V.KEEP_AFTER_S = keep
    flows = "".join(open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(_ROOT, ".github", "workflows", "*.yml")))
    pc = "".join(open(os.path.join(_ROOT, n), encoding="utf-8").read() for n in ("pc_worker.py", "pc_loop.py"))
    ign = subprocess.run(["git", "check-ignore", "vigil_lineups.json", "vigil_lineups.json.tmp", "vigil_lineups.json.bad"],
                         cwd=_ROOT, capture_output=True, text=True).stdout.split()
    users = [os.path.basename(p) for p in glob.glob(os.path.join(_ROOT, "*.py"))
             if "saved_lineups" in open(p, encoding="utf-8").read() and not p.endswith("saved_lineups.py")]
    ok = [answers, bad == [400] * 5, all(shut) and len(shut) == 8, untouched, dl["lineups"] == [],
          "dfs/saved" not in flows and "vigil_lineups" not in flows and "saved_lineups" not in pc and "dfs/saved" not in pc,
          "pc/swaps" not in flows,                  # the one door that answers the PC with his players
          len(ign) == 3, users == ["app.py"]]
    ck("SV3 the owner's page saves, lists, opens and deletes through one route; the automation token is refused on its "
       "presence, valid or not, reading and writing, with no lineup in the answer and nothing changed; the file is "
       "gitignored, no workflow or PC code asks for it, no workflow names the PC's late-swap door (the one automation "
       "answer that holds his players), and only the routes read it", all(ok), str((ok, bad, shut, ign, users)))


def run(ck):
    import traceback
    for label, fn in (("SV1", _keep_checks), ("SV2", _safe_checks), ("SV4", _sport_checks), ("SV3", _door_checks)):
        try:
            fn(ck)
        except Exception as e:
            ck(f"{label} could not run", False, f"{type(e).__name__}: {e} {traceback.format_exc()[-600:]}")


if __name__ == "__main__":
    res = []

    def _ck(label, ok, detail=""):
        res.append(bool(ok))
        print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{detail}]"))
    run(_ck)
    print(f"{sum(res)} passed, {len(res) - sum(res)} failed")
    sys.exit(0 if all(res) else 1)
