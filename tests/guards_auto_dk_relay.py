"""Guards for the DraftKings relay (2026-11-28, dk_relay.py). DraftKings' api.draftkings.com refused the server
from 05:42 UTC (HTTP 403 on every draftables read) while it answered the PC: the tab's player picker and the
sheet's pool said "no DraftKings slate posted" over the Sunday slate, and a Build with picks could not be queued.
The server now records each refused read, the PC's boards pass fetches it and posts it, and the server serves
that copy. These checks play the whole loop on a stand-in DraftKings and a temporary disk.

    python3 tests/guards_auto_dk_relay.py      # exits 1 on any failed check
"""
import contextlib
import gzip
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_URL = "https://api.draftkings.com/draftgroups/v1/draftgroups/157066/draftables?format=json"
_CONTEST = "https://api.draftkings.com/contests/v1/contests/198150093?format=json"
_POOL = {"draftables": [
    {"displayName": "Josh Allen", "salary": 8000, "position": "QB", "rosterSlotId": 66, "teamAbbreviation": "BUF",
     "status": "None", "competition": {"name": "NYG @ BUF", "startTime": "2026-11-29T18:00:00.0000000Z"},
     "draftStatAttributes": [{"id": 90, "value": "22.1"}]},
    {"displayName": "Saquon Barkley", "salary": 7600, "position": "RB", "rosterSlotId": 67, "teamAbbreviation": "PHI",
     "status": "None", "competition": {"name": "PHI @ DAL", "startTime": "2026-11-29T18:00:00.0000000Z"},
     "draftStatAttributes": [{"id": 90, "value": "19.4"}]}],
    "competitions": [], "draftAlerts": []}


@contextlib.contextmanager
def _patched(*trip):
    saved = [(o, n, getattr(o, n)) for o, n, _ in trip]
    try:
        for o, n, v in trip:
            setattr(o, n, v)
        yield
    finally:
        for o, n, v in saved:
            setattr(o, n, v)


def _fresh_dk():
    # earlier guards in combo_audit_guards' process stub dk.players / dk.contests and leave them
    spec = importlib.util.spec_from_file_location("_dk_fresh_relay", os.path.join(_ROOT, "dk.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def rl11_check(ck, R, A, client, racing, notes):
    """RL11: a 404 records no want and the contest route says DraftKings has no such contest; a 403 (and a 429)
    records a want and the route says refused (503); a timeout -- urllib's URLError around socket.timeout, or a
    bare TimeoutError from a read -- records no want and the route says DraftKings did not answer (502). A fresh
    relayed copy is never served over DraftKings' own 404, and is served (wanting nothing) over a timeout. Run
    inside run()'s patched block: R._DIR is a temporary disk and errlog.note appends its code to `notes`."""
    import socket
    import dk as shared_dk
    cid_404, cid_403, cid_429, cid_to, cid_flip, cid_tocopy, cid_404copy = (991234571, 991234572, 991234573,
                                                                             991234574, 991234575, 991234576,
                                                                             991234577)
    url = {c: shared_dk._CONTEST.format(cid=c) for c in (cid_404, cid_403, cid_429, cid_to, cid_flip, cid_tocopy,
                                                         cid_404copy)}
    answer = {cid_404: 404, cid_403: 403, cid_429: 429, cid_to: "timeout", cid_flip: 403, cid_tocopy: "read",
              cid_404copy: 404}

    def fake(u, timeout=12, headers=None):
        how = next(answer[c] for c, x in url.items() if x == u)
        if how == "timeout":
            raise urllib.error.URLError(socket.timeout("timed out"))
        if how == "read":
            raise TimeoutError("The read operation timed out")
        raise urllib.error.HTTPError(u, how, "status", None, None)

    def wanted_urls():
        return [w["url"] for w in R.wanted() if not w["pre"]]

    def refused_notes():
        return notes.count("DK-refused")
    ckeys = [("dk_contest", c) for c in url]
    for k in ckeys:
        racing._form_cache.pop(k, None)
    try:
        with _patched((racing, "_get_json", fake), (A, "_pc_status", lambda: {"state": "on"})):
            n0 = refused_notes()
            r404 = client.get(f"/api/dfs/contest?id={cid_404}")
            n404 = refused_notes()
            r403 = client.get(f"/api/dfs/contest?id={cid_403}")
            n403 = refused_notes()
            r429 = client.get(f"/api/dfs/contest?id={cid_429}")
            rto = client.get(f"/api/dfs/contest?id={cid_to}")
            nto = refused_notes()
            # a standing refusal, then DraftKings' own 404 for the same contest: its newest word wins
            rflip1 = client.get(f"/api/dfs/contest?id={cid_flip}")
            racing._form_cache.pop(("dk_contest", cid_flip), None)
            answer[cid_flip] = 404
            rflip2 = client.get(f"/api/dfs/contest?id={cid_flip}")
            # a fresh relayed copy beside a timeout is served and wants nothing; beside a 404 it is not served
            copy = gzip.compress(json.dumps({"contestDetail": {"name": "Copy"}}).encode())
            R.put(url[cid_tocopy], copy)
            R.put(url[cid_404copy], copy)
            meta = {}
            got_to = shared_dk._get(url[cid_tocopy], meta=meta)
            try:
                shared_dk._get(url[cid_404copy])
                raised_404 = False
            except urllib.error.HTTPError as e:
                raised_404 = e.code == 404
    finally:
        for k in ckeys:
            racing._form_cache.pop(k, None)
    w = wanted_urls()
    j404, j403, j429, jto = ((r.get_json() or {}) for r in (r404, r403, r429, rto))
    jf1, jf2 = (rflip1.get_json() or {}), (rflip2.get_json() or {})
    ck("RL11 only HTTP 403/429 is a refusal: a 404 wants nothing and the contest route says DraftKings has no such "
       "contest (or it has closed); a 403 and a 429 want the url, are ledgered DK-refused and answer 503 \"refused\"; "
       "a timeout wants nothing, is no DK-refused and answers 502 \"did not answer\" (never \"refused\", never \"no "
       "such contest\"); DraftKings' 404 after a standing refusal reads as no such contest; a fresh relayed copy is "
       "served over a timeout (source pc-relay, nothing wanted) and never over DraftKings' own 404",
       r404.status_code == 404 and "no such contest" in j404.get("error", "") and "refused" not in j404.get("error", "")
       and url[cid_404] not in w and n404 == n0
       and r403.status_code == 503 and j403.get("refused") is True and url[cid_403] in w and n403 == n404 + 1
       and r429.status_code == 503 and url[cid_429] in w
       and rto.status_code == 502 and "did not answer" in jto.get("error", "")
       and "refused" not in jto.get("error", "") and "no such contest" not in jto.get("error", "")
       and url[cid_to] not in w and nto == n403 + 1
       and rflip1.status_code == 503 and rflip2.status_code == 404 and "no such contest" in jf2.get("error", "")
       and got_to == {"contestDetail": {"name": "Copy"}} and meta.get("source") == "pc-relay"
       and url[cid_tocopy] not in w and raised_404 and url[cid_404copy] not in w,
       f"404 {r404.status_code} {j404} | 403 {r403.status_code} {j403} | 429 {r429.status_code} {j429} | "
       f"timeout {rto.status_code} {jto} | flip {rflip1.status_code} {jf1} -> {rflip2.status_code} {jf2} | "
       f"copy {got_to} {meta} raised_404={raised_404} | notes {n0} {n404} {n403} {nto} | wanted {w}")


def run(ck):
    import dk_relay as R
    import errlog
    import racing
    import pc_worker as W

    ck("RL1 the relay fetches only DraftKings' draftables and contest-detail reads, numeric ids, exact shape: "
       "another host, scheme, path, id or query is refused whatever the server's list says",
       R.allowed(_URL) and R.allowed(_CONTEST)
       and not any(R.allowed(u) for u in (
           "http://api.draftkings.com/draftgroups/v1/draftgroups/157066/draftables?format=json",
           "https://api.draftkings.com.evil.io/draftgroups/v1/draftgroups/157066/draftables?format=json",
           "https://api.draftkings.com/draftgroups/v1/draftgroups/157066/draftables?format=json&x=1",
           "https://api.draftkings.com/draftgroups/v1/draftgroups/../../x/draftables?format=json",
           "https://api.draftkings.com/draftgroups/v1/draftgroups/1a/draftables?format=json",
           "https://www.draftkings.com/lobby/getcontests?sport=NFL", "", None, 5)))

    tmp = tempfile.mkdtemp()
    dk = _fresh_dk()
    calls, notes, posted = [], [], []
    refuse = {"on": True}

    def fake_get_json(url, timeout=12, headers=None):
        calls.append(url)
        if refuse["on"]:
            raise urllib.error.HTTPError(url, 403, "Forbidden", None, None)
        return json.loads(json.dumps(_POOL))

    keys = [("dk_players", 157066)]
    old_cache = {k: racing._form_cache.pop(k, None) for k in keys}
    try:
        with _patched((R, "_DIR", tmp), (racing, "_get_json", fake_get_json),
                      (errlog, "note", lambda code, *a, **kw: notes.append(code))):
            os.environ.pop("VIGIL_PC_WORKER", None)
            # 1) refused, no copy: the server says so (ledger), records the want, and the pool is empty
            p1 = dk.players(157066)
            w1 = R.wanted()
            hold = racing._form_cache[keys[0]][2]
            ck("RL2 a refused draftables read with no copy is ledgered (DK-refused), recorded as wanted, and held "
               "60 s (the copy the PC relays is read a minute later, not ten)",
               p1 == [] and [w["url"] for w in w1] == [_URL] and w1[0]["relay_age"] is None and hold == 60
               and "DK-refused" in notes and R.refused_recently(), f"{p1} {w1} {hold} {notes}")

            # 2) the PC's pass: fetches the wanted url itself (DraftKings answers the PC) and posts it gzipped
            def fetch(u):
                refuse["on"] = False
                try:
                    return fake_get_json(u)
                finally:
                    refuse["on"] = True

            def post(u, body):
                posted.append((u, len(body)))
                ok, why = R.put(u, body)
                assert ok, why
            with _patched((W, "_api", lambda url, tok, path, **kw: {"wanted": R.wanted(), "refresh_s": R.REFRESH_S}),
                          (W, "_cfg_value", lambda k: None)):
                n1 = W._task_dk_relay("u", "t", fetch=fetch, post=post)
                n2 = W._task_dk_relay("u", "t", fetch=fetch, post=post)     # the copy is fresh: not refetched
            ck("RL3 the PC's boards pass fetches each refused read from the PC and posts it gzipped; a copy the "
               "server holds younger than its refresh age is not fetched again",
               n1 == 1 and n2 == 0 and posted and posted[0][0] == _URL and R.age(_URL) is not None
               and R.age(_URL) < 5 and not R.refused_recently(), f"{n1} {n2} {posted}")

            # 3) the server, a minute later, serves the pool from the PC's copy
            hit = racing._form_cache[keys[0]]
            racing._form_cache[keys[0]] = (hit[0] - 61,) + tuple(hit[1:])
            p2 = dk.players(157066)
            ck("RL4 after the failure's 60 s, the server reads the PC's copy: the pool is DraftKings' own, every "
               "player, and DraftKings itself was asked first (the copy is a fallback, never a shortcut)",
               sorted(x["name"] for x in p2) == ["Josh Allen", "Saquon Barkley"] and calls.count(_URL) >= 3,
               f"{p2} {calls}")

            # 4) a copy past MAX_AGE_S is not served; a want past WANT_TTL_S is dropped
            old = time.time() - R.MAX_AGE_S - 5
            os.utime(R._copy_path(_URL), (old, old))
            stale = R.get(_URL)
            R.want(_CONTEST, now=time.time() - R.WANT_TTL_S - 5)
            wl = [w["url"] for w in R.wanted()]
            ck("RL5 a relayed copy older than 30 minutes is never served (statuses move before lock), and a read "
               "not refused for six hours leaves the PC's list",
               stale is None and wl == [_URL] and not os.path.exists(R._want_path(_CONTEST)), f"{stale} {wl}")

            # 5) what the server refuses to store
            bomb = gzip.compress(b"{\"a\":\"" + b"0" * (R.MAX_JSON + 10) + b"\"}")
            refused = [R.put("https://evil.example/x", gzip.compress(b"{}"))[1],
                       R.put(_URL, b"not gzip")[1],
                       R.put(_URL, gzip.compress(b"[1,2]"))[1],
                       R.put(_URL, bomb)[1],
                       R.put(_URL, b"x" * (R.MAX_BODY + 1))[1]]
            ck("RL6 the server stores only an allowed url's gzipped JSON object, inside its size limits before AND "
               "after inflating (a small gzip of 24 MB of zeros is refused), never anything else",
               refused == ["url not allowed", "not gzipped JSON", "not an object", "inflated size", "body size"]
               and len(bomb) < R.MAX_BODY, str(refused))

            # 6) the PC never fetches a url outside the patterns, and a failing fetch never stops its pass
            seen = []
            bad_list = {"wanted": [{"url": "https://evil.example/x", "relay_age": None},
                                   {"url": _CONTEST, "relay_age": None}], "refresh_s": 240}

            def boom(u):
                seen.append(u)
                raise OSError("down")
            with _patched((W, "_api", lambda url, tok, path, **kw: bad_list), (W, "_cfg_value", lambda k: None)):
                n3 = W._task_dk_relay("u", "t", fetch=boom, post=post)
            with _patched((W, "_api", lambda url, tok, path, **kw: bad_list),
                          (W, "_cfg_value", lambda k: False if k == "dk_relay" else None)):
                n4 = W._task_dk_relay("u", "t", fetch=boom, post=post)
            ck("RL7 the PC fetches nothing outside the patterns whatever the server lists, a fetch that fails is "
               "printed and the pass goes on, and \"dk_relay\": false in vigil-pc.cfg stops it",
               n3 == 0 and seen == [_CONTEST] and n4 == 0, f"{n3} {seen} {n4}")

            # 7) on the PC the relay is off: a refused read raises and nothing is wanted
            os.environ["VIGIL_PC_WORKER"] = "1"
            try:
                shutil.rmtree(os.path.join(tmp, "want"), ignore_errors=True)
                try:
                    dk._get(_URL)
                    raised = False
                except urllib.error.HTTPError:
                    raised = True
                pc_wants = R.wanted()
            finally:
                os.environ.pop("VIGIL_PC_WORKER", None)
            ck("RL8 on the PC the relay is off: a refused read raises as before and the PC never wants from itself",
               raised and pc_wants == [], f"{raised} {pc_wants}")

            # 8) the routes: token door only, and the slate route says what happened instead of "no slate"
            import app as A
            client = A.app.test_client()
            body = gzip.compress(json.dumps(_POOL).encode())
            with _patched((A, "_SIM_TOKEN", "guard-token"), (A, "_pc_note_seen", lambda *a, **k: None),
                          (A, "_pc_status", lambda: {"state": "on"})):
                r_noauth = client.post("/api/dk/relay", data=body, headers={"X-Relay-Url": _URL,
                                                                            "X-Sim-Token": "wrong"})
                r_ok = client.post("/api/dk/relay", data=body, headers={"X-Relay-Url": _URL,
                                                                        "X-Sim-Token": "guard-token"})
                r_bad = client.post("/api/dk/relay", data=body, headers={"X-Relay-Url": "https://evil.example/x",
                                                                         "X-Sim-Token": "guard-token"})
                r_want = client.get("/api/dk/relay/wanted", headers={"X-Sim-Token": "guard-token"})
                r_want_no = client.get("/api/dk/relay/wanted", headers={"X-Sim-Token": "wrong"})
                R.want(_URL)
                os.unlink(R._copy_path(_URL))
                with _patched((dk, "slate_for", lambda *a, **k: None)):
                    import dk as shared_dk
                    with _patched((shared_dk, "slate_for", lambda *a, **k: None)):
                        r_slate = client.get("/api/dfs/slate?sport=nfl&dg=157066", headers={"X-Sim-Token": "guard-token"})
            ck("RL9 the relay's routes are the token door only (a wrong token is refused before anything is read or "
               "stored), a stored copy answers ok, a url outside the patterns is refused, and the slate route says "
               "DraftKings refused the server and the PC relays it -- never \"no slate posted\" over a refusal",
               r_noauth.status_code in (401, 403) and r_ok.status_code == 200 and r_bad.status_code == 400
               and r_want.status_code == 200 and "wanted" in r_want.get_json()
               and r_want_no.status_code in (401, 403)
               and r_slate.status_code == 503 and "refused" in (r_slate.get_json() or {}).get("error", "")
               and "no DraftKings slate posted" not in (r_slate.get_json() or {}).get("error", ""),
               f"{r_noauth.status_code} {r_ok.status_code} {r_bad.status_code} {r_want.status_code} "
               f"{r_want_no.status_code} {r_slate.status_code} {r_slate.get_json()}")

            # 9) the contest route (2026-12-04: the UFC picker said "DraftKings has no such contest (or it has
            # closed)" over an open $300K Throwdown, because DraftKings had refused the server's read)
            import dk as shared_dk
            cid_ref, cid_none = 991234561, 991234562
            ckeys = [("dk_contest", cid_ref), ("dk_contest", cid_none)]
            for k in ckeys:
                racing._form_cache.pop(k, None)
            try:
                refuse["on"] = True
                with _patched((A, "_pc_status", lambda: {"state": "on"})):
                    r_on = client.get(f"/api/dfs/contest?id={cid_ref}")
                with _patched((A, "_pc_status", lambda: {"state": "off"})):
                    r_off = client.get(f"/api/dfs/contest?id={cid_ref}")
                refuse["on"] = False         # DraftKings answers, with no contest by that id
                r_none = client.get(f"/api/dfs/contest?id={cid_none}")
            finally:
                for k in ckeys:
                    racing._form_cache.pop(k, None)
            j_on, j_off, j_none = (r_on.get_json() or {}), (r_off.get_json() or {}), (r_none.get_json() or {})
            ck("RL10 the contest route says DraftKings REFUSED the server -- never \"no such contest (or it has "
               "closed)\" over a refusal -- with the PC's relay in the message when it is on and the typed-in "
               "fallback when it is off; a contest DraftKings itself does not return still reads as no such contest",
               r_on.status_code == 503 and j_on.get("refused") is True and "refused" in j_on.get("error", "")
               and "no such contest" not in j_on.get("error", "") and "within about a minute" in j_on.get("error", "")
               and r_off.status_code == 503 and "when it is on" in j_off.get("error", "")
               and shared_dk._CONTEST.format(cid=cid_ref) in [w["url"] for w in R.wanted()]
               and r_none.status_code == 404 and "no such contest" in j_none.get("error", ""),
               f"{r_on.status_code} {j_on} {r_off.status_code} {j_off} {r_none.status_code} {j_none}")

            # 10) only a REAL refusal is a refusal (2026-12-04): dk._get wanted the url on ANY exception, so a 404
            # for a closed contest or a timeout read on the contest route as "DraftKings refused this server's
            # request ... (it did not say the contest is closed)" and the PC re-fetched the url every 5 minutes
            # for 48 hours. HTTP 403/429 want; DraftKings' own 4xx stands; no answer is said so and wants nothing.
            rl11_check(ck, R, A, client, racing, notes)

            # 11) 451 is a refusal of this ADDRESS as well (a geo-block the PC, in the owner's state, reads past);
            # a 401 is not (the PC holds no DraftKings login either) -- Fable's review, 2026-12-04
            import urllib.error as _ue
            import dk as _dk12
            kinds12 = {c: _dk12.read_failure_kind(_ue.HTTPError("u", c, "x", {}, None)) for c in (401, 403, 404, 429, 451)}
            ck("RL12 DraftKings' 451 counts as a refusal (the PC relays it) beside 403 and 429; a 401 or 404 is "
               "DraftKings' own answer and stands",
               kinds12 == {401: "answered", 403: "refused", 404: "answered", 429: "refused", 451: "refused"},
               str(kinds12))
    finally:
        for k, v in old_cache.items():
            if v is None:
                racing._form_cache.pop(k, None)
            else:
                racing._form_cache[k] = v
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
