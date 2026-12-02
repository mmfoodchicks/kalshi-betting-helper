"""Guards for the field capture read through the DraftKings relay (2026-12-02).

The error ledger held 42 FIELDCAP-dk rows of HTTP 403: api.draftkings.com has refused the server since
2026-11-28 and dfs_field_capture's draft-screen read (dk._get on the main slate's draftables) only ever gets
the copy the PC relayed (dk_relay). Three things were wrong after the relay shipped:

  * a row kept from a relayed copy was stamped with the PASS's time, though the copy can be half an hour
    older: a status tag was dated later than anyone had read it, and nothing said the row was relayed;
  * the relay was demand-driven only, so the first read of every new draft group was refused outright
    (week 14's main slate, 12-02 05:18 UTC: one capture pass lost; the owner's first look at a showdown);
  * a pass that failed right before a kickoff left no trace of WHICH games froze on an older reading.

These checks play a refused server, a temporary relay disk and the capture's own pass.

    python3 tests/guards_auto_fieldcap_relay.py      # exits 1 on any failed check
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

_DG = 157298
_URL = f"https://api.draftkings.com/draftgroups/v1/draftgroups/{_DG}/draftables?format=json"


def _url(dg):
    return f"https://api.draftkings.com/draftgroups/v1/draftgroups/{dg}/draftables?format=json"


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
    # earlier guards in combo_audit_guards' process stub dk's functions and leave them
    spec = importlib.util.spec_from_file_location("_dk_fresh_fieldcap", os.path.join(_ROOT, "dk.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _iso(ts):
    return time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(ts))


def _payload(kick_det, kick_kc):
    def ev(i, ko, home, hid, away, aid):
        return {"id": i, "date": _iso(ko), "competitions": [{"status": {"type": {"state": "pre"}},
                "venue": {"fullName": "X"}, "competitors": [
                    {"homeAway": "home", "team": {"abbreviation": home, "id": hid}},
                    {"homeAway": "away", "team": {"abbreviation": away, "id": aid}}]}]}
    return {"season": {"year": 2026}, "week": {"number": 14},
            "events": [ev("g1", kick_det, "DET", "8", "LAR", "14"), ev("g2", kick_kc, "KC", "12", "BUF", "2")]}


def _pool(status="None", fppg="24.0"):
    def d(name, team, pos, sal):
        return {"displayName": name, "teamAbbreviation": team, "position": pos, "salary": sal, "status": status,
                "draftStatAttributes": [{"id": 90, "value": fppg, "sortValue": fppg},
                                        {"id": -2, "value": "12th", "sortValue": "12"}]}
    return {"draftables": [d("Jahmyr Gibbs", "DET", "RB", 8800), d("Josh Allen", "BUF", "QB", 7700)]}


def _put(R, url, payload, arrived):
    ok, why = R.put(url, gzip.compress(json.dumps(payload).encode()), now=arrived)
    assert ok, why


def run(ck):
    import deep_cache
    import dfs_field_capture as F
    import dk_relay as R
    import errlog
    import nfl_props_log as N
    import racing

    tmp = tempfile.mkdtemp()
    dk = _fresh_dk()
    notes, calls = [], []
    refuse = {"on": True, "lobby": None}

    def fake_get_json(url, timeout=12, headers=None):
        calls.append(url)
        if "lobby/getcontests" in url and refuse["lobby"] is not None:
            return json.loads(json.dumps(refuse["lobby"]))
        if refuse["on"]:
            raise urllib.error.HTTPError(url, 403, "Forbidden", None, None)
        return _pool("Q", "30.0")

    def note(code, exc=None, msg="", path=None, detail=None):
        notes.append((code, msg or (type(exc).__name__ if exc is not None else ""), path))

    saved_deep = (deep_cache.CACHE_DIR, F._last[0], F._espn_last[0])
    saved_pc = os.environ.pop("VIGIL_PC_WORKER", None)
    saved_dk = sys.modules.get("dk")
    lobby_key = ("dk_slates", "nfl")
    saved_lobby = racing._form_cache.pop(lobby_key, None)
    try:
        deep_cache.CACHE_DIR = os.path.join(tmp, "deep")
        os.makedirs(deep_cache.CACHE_DIR, exist_ok=True)
        sys.modules["dk"] = dk                     # the capture imports dk by name
        with _patched((R, "_DIR", os.path.join(tmp, "relay")), (racing, "_get_json", fake_get_json),
                      (errlog, "note", note)):
            now = time.time()
            key = N.KEY.format(season=2026, week=14)
            # DET kicks off in 20 minutes (this is its LAST pass: the next one, 30 minutes on, finds it frozen),
            # KC @ BUF in 3 hours
            pay = _payload(now + 1200, now + 3 * 3600)
            slate = {"draft_group_id": _DG, "starts": _iso(now + 1200).replace("Z", ":00.0000000Z")}

            # ---- dk._get says where an answer came from ----------------------------------------------
            m0 = {}
            try:
                dk._get(_URL, meta=m0)
                got0 = "returned"
            except urllib.error.HTTPError:
                got0 = "refused"
            _put(R, _URL, _pool(), now - 600)
            m1 = {}
            d1 = dk._get(_URL, meta=m1)
            refuse["on"] = False
            m2 = {}
            dk._get(_URL, meta=m2)
            refuse["on"] = True
            ck("FR1 dk._get tells its reader where the answer came from: a refused read with no copy raises and "
               "claims nothing, the PC's copy is 'pc-relay' with the seconds since THAT copy reached the server, a "
               "direct read is 'draftkings' at age 0",
               got0 == "refused" and m0 == {} and d1["draftables"][0]["displayName"] == "Jahmyr Gibbs"
               and m1.get("source") == "pc-relay" and 598 <= m1.get("age_s", 0) <= 620
               and m2 == {"source": "draftkings", "age_s": 0.0}, f"{got0} {m0} {m1} {m2}")
            d_a, a_a = R.get_aged(_URL, now=now)
            ck("FR2 the relay's age is read off the file the JSON came from, and a copy past MAX_AGE_S (or dated in "
               "the future) is neither served nor aged",
               d_a is not None and abs(a_a - 600) < 1 and R.get_aged(_URL, now=now + R.MAX_AGE_S)[0] is None
               and R.get_aged(_URL, now=now - 700) == (None, None) and R.get(_URL, now=now) == d_a
               and "os.fstat(fh.fileno()).st_mtime" in open(os.path.join(_ROOT, "dk_relay.py")).read(),
               f"{a_a}")

            # ---- the capture's pass on a relayed copy ---------------------------------------------------
            del notes[:]
            r1 = F.snapshot(now, payload=pay, slate=slate, espn=[])
            s1, _ts = deep_cache.load(key)
            row = ((s1 or {}).get("fieldcap") or {}).get("dk", {}).get("Jahmyr Gibbs") or {}
            ck("FR3 the capture reads the draft screen THROUGH the relay when DraftKings refuses the server (the 42 "
               "FIELDCAP-dk rows): the rows are written, nothing is ledgered against the capture",
               r1 and r1["dk"] == 2 and row.get("fppg") == 24.0 and row.get("salary") == 8800
               and not any(c.startswith("FIELDCAP") for c, _m, _p in notes), f"{r1} {row} {notes}")
            ck("FR4 a row kept from a relayed copy is dated by the copy's ARRIVAL on the server, never by the pass "
               "that read it, and says how old the copy was: ts = pass - age, src 'pc-relay', relay_age_s",
               row.get("src") == "pc-relay" and 598 <= row.get("relay_age_s", 0) <= 620
               and abs(row.get("ts", 0) - round(now - 600)) <= 20 and row["ts"] < round(now) - 500, str(row))
            ck("FR5 FROZEN honestly: the data behind a frozen row reached the server before that game's freeze "
               "(kickoff - LEAD_S) -- a relayed copy can only be older than the pass, and the pass ran before it",
               row.get("ts", 1e18) <= now <= (now + 1200) - N.LEAD_S, f"{row.get('ts')} {now}")

            # ---- a newer row is never replaced by an older copy ------------------------------------------
            refuse["on"] = False                    # DraftKings answers the server once: a direct read, status Q
            r2 = F.snapshot(now + 60, payload=pay, slate=slate, espn=[])
            refuse["on"] = True
            s2, _ts = deep_cache.load(key)
            row2 = s2["fieldcap"]["dk"]["Jahmyr Gibbs"]
            r3 = F.snapshot(now + 120, payload=pay, slate=slate, espn=[], draftables=_pool("OUT", "1.0"),
                            dk_meta={"source": "pc-relay", "age_s": 900.0})
            s3, _ts = deep_cache.load(key)
            row3 = s3["fieldcap"]["dk"]["Jahmyr Gibbs"]
            ck("FR6 a direct read is the old row exactly (ts = the pass, no src, no relay age), and a relayed copy "
               "that arrived BEFORE the row kept never replaces it",
               r2["dk"] == 2 and row2["status"] == "Q" and row2["ts"] == round(now + 60) and "src" not in row2
               and "relay_age_s" not in row2 and r3["dk"] == 0 and row3 == row2, f"{row2} {row3} {r3}")

            # ---- no copy on the last pass before a kickoff -------------------------------------------------
            old = time.time() - R.MAX_AGE_S - 5
            os.utime(R._copy_path(_URL), (old, old))
            del notes[:]
            r4 = F.snapshot(now + 180, payload=pay, slate=slate, espn=[])
            s4, _ts = deep_cache.load(key)
            missed = [m for c, m, _p in notes if c == "FIELDCAP-dk-missed"]
            ck("FR7 a pass with no copy inside 30 minutes keeps NOTHING new (a stale status never stands in), "
               "ledgers the refusal with its draft group, and names the teams whose LAST pass before kickoff it was "
               "(DET and LAR; KC and BUF have later passes)",
               r4["dk"] == 0 and s4["fieldcap"]["dk"]["Jahmyr Gibbs"] == row2
               and any(c == "FIELDCAP-dk" and p == f"dg {_DG}" for c, _m, p in notes)
               and any(c == "DK-refused" for c, _m, _p in notes) and len(missed) == 1
               and "DET" in missed[0] and "LAR" in missed[0] and "KC" not in missed[0] and "BUF" not in missed[0],
               f"{r4} {notes}")
            del notes[:]
            F.snapshot(now + 180, payload=_payload(now + 3 * 3600, now + 4 * 3600), slate=dict(
                slate, starts=_iso(now + 3 * 3600).replace("Z", ":00.0000000Z")), espn=[])
            ck("FR8 hours before any kickoff a failed read is only FIELDCAP-dk: nothing is about to freeze",
               any(c == "FIELDCAP-dk" for c, _m, _p in notes)
               and not any(c == "FIELDCAP-dk-missed" for c, _m, _p in notes), str(notes))

            # ---- advance requests: the PC is asked before the first read ---------------------------------
            shutil.rmtree(os.path.join(tmp, "relay"), ignore_errors=True)
            a, b, c5 = _url(157401), _url(157402), _url(157403)
            n0 = R.prewant([a, b], now=now)
            R.want(a, now=now - 7200)                                   # a real refusal, two hours ago
            n1 = R.prewant([a, b, "https://evil.example/x", c5, _url(4), _url(5), _url(6)], now=now)
            w = R.wanted(now)
            ck("FR9 while a real refusal stands, the slates the lobby lists are asked for ahead of their first read "
               "(week 14's main slate was refused outright on its first read): the first PRE_MAX allowed urls, "
               "never over a real refusal's own record (it keeps its time and ranks first); with no refusal "
               "standing nothing is asked",
               n0 == 0 and R.PRE_MAX == 4 and n1 == 3 and [x["url"] for x in w][0] == a and w[0]["pre"] is False
               and w[0]["want_ts"] == now - 7200 and sorted(x["url"] for x in w if x["pre"]) == sorted([b, c5, _url(4)])
               and all(R.allowed(x["url"]) for x in w), f"{n0} {n1} {w}")
            ck("FR10 an advance request is not a refusal: the slate route's 'DraftKings refused this server' answer "
               "reads real refusals only, and advance requests alone never keep the relay asking",
               not R.refused_recently(now=now) and R.refused_recently(window_s=8000, now=now)
               and R.prewant([b], now=now + R.WANT_TTL_S - 7000) == 0
               and R.wanted(now + R.WANT_TTL_S + 10) == [], str(R.wanted(now)))
            R.want(b, now=now + 5)
            w2 = {x["url"]: x for x in R.wanted(now + 5)}
            os.environ["VIGIL_PC_WORKER"] = "1"
            try:
                n_pc = R.prewant([c5], now=now)
            finally:
                os.environ.pop("VIGIL_PC_WORKER", None)
            ck("FR11 a real refusal of a url asked for in advance takes the record over; on the PC nothing is ever "
               "asked (it reads DraftKings itself)", w2[b]["pre"] is False and n_pc == 0, f"{w2.get(b)} {n_pc}")

            # ---- dk.slates asks in advance, through the real lobby parse ---------------------------------
            shutil.rmtree(os.path.join(tmp, "relay"), ignore_errors=True)
            refuse["lobby"] = {"Contests": [], "DraftGroups": [
                {"DraftGroupId": 157500 + i, "Sport": "NFL", "ContestTypeId": 21 if i else 96, "GameCount": 9 if i else 1,
                 "StartDateEst": f"2026-12-0{6 + i // 4}T13:00:00.0000000"} for i in range(6)]}
            racing._form_cache.pop(lobby_key, None)
            s_a = dk.slates("nfl")
            w_a = R.wanted()
            R.want(_url(157500))                                         # the server is refused a pool
            racing._form_cache.pop(lobby_key, None)
            s_b = dk.slates("nfl")
            w_b = R.wanted()
            ck("FR12 dk.slates asks the PC for the soonest listed slates' pools while a refusal stands, and for "
               "nothing while DraftKings answers the server",
               len(s_a) == 6 and w_a == [] and len(s_b) == 6 and w_b[0]["url"] == _url(157500)
               and w_b[0]["pre"] is False and len([x for x in w_b if x["pre"]]) == 3
               and {x["url"] for x in w_b} == {_url(s["draft_group_id"]) for s in s_b[:4]}, f"{w_a} {w_b}")
    finally:
        deep_cache.CACHE_DIR, F._last[0], F._espn_last[0] = saved_deep
        if saved_pc is not None:
            os.environ["VIGIL_PC_WORKER"] = saved_pc
        if saved_dk is not None:
            sys.modules["dk"] = saved_dk
        else:
            sys.modules.pop("dk", None)
        if saved_lobby is None:
            racing._form_cache.pop(lobby_key, None)
        else:
            racing._form_cache[lobby_key] = saved_lobby
        shutil.rmtree(tmp, ignore_errors=True)

    src = open(os.path.join(_ROOT, "dfs_field_capture.py")).read()
    ck("FR13 the capture's one DraftKings read goes through dk._get with meta (the relay's door), never a fetch of "
       "its own",
       "dk._get(dk._DRAFTABLES.format(dg=dg), timeout=30, meta=meta)" in src and "racing._get_json(url" in src
       and src.count("draftkings.com") == 1 and "urlopen" not in src, "")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
