"""Guards for the provider-independent ingestion seam (2026-12-16; section DS; data_sources.py,
research/reports/data_sources.md).

The owner (2026-12-16): "Build a provider-independent data ingestion architecture so Vigil is not permanently
dependent on one provider. Add source attribution and configurable provider selection. Do not bypass access
restrictions or begin any paid subscriptions without my approval."

  DS1  the defaults reproduce what the code read before the seam (ESPN first where ESPN was the source), every
       provider in an order is a known one with a terms status and an attribution line, ESPN's is "restricted"
  DS2  configuration selects: VIGIL_SOURCES reorders a kind, VIGIL_SOURCES_OFF switches a provider off (a switch-off
       rehearsal), VIGIL_SOURCES_FILE does both from a file; a key-needing provider is skipped without its key;
       the answer names its source and attribution and says why each earlier provider did not answer; none
       answering raises NoSource with every reason; an empty answer moves on unless empty is an answer
  DS3  the adapters: BALLDONTLIE's free Games endpoint read into ESPN's club codes, its key in the Authorization
       header; Sleeper's documented state gives the regular season's week and nothing in the preseason
  DS4  the wiring: the NBA back-to-back read goes through the seam and names its source on the card's report line;
       with ESPN's NFL schedule dark (every game a Kalshi-derived placeholder) the NFL week comes from another
       provider, not from week 1
  DS5  no access restriction is got around: a refused request (403) is never retried under another identity, the
       NFL schedule never asks ESPN's cdn mirror when the site API refuses, and nothing in the seam retries a
       provider that failed; the sources route reads configuration only

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_data_sources.py      # exits 1 on any failed check
"""
import inspect
import json
import os
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_ENV = ("VIGIL_SOURCES", "VIGIL_SOURCES_OFF", "VIGIL_SOURCES_FILE", "VIGIL_BDL_KEY", "VIGIL_SOURCES_MANUAL_PATH",
        "VIGIL_SOURCES_RESTRICTED_FALLBACK")
_MANUAL = os.path.join(tempfile.mkdtemp(prefix="ds_manual_"), "manual.json")


class _Env(object):
    def __init__(self, **kv):
        self.kv = kv

    def __enter__(self):
        import data_sources as D
        self.saved = {k: os.environ.get(k) for k in _ENV}
        for k in _ENV:
            os.environ.pop(k, None)
        os.environ["VIGIL_SOURCES_MANUAL_PATH"] = _MANUAL      # never beside the real ledger database
        if os.path.exists(_MANUAL):
            os.remove(_MANUAL)                                   # each block starts with no entries
        os.environ.update({k: v for k, v in self.kv.items() if v is not None})
        D._file_cache[0], D._file_cache[1] = 0.0, {}
        D._reset()
        return D

    def __exit__(self, *a):
        import data_sources as D
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        D._file_cache[0], D._file_cache[1] = 0.0, {}
        D._reset()               # no kept answer leaks into another guard's process


def run(ck):
    with _Env() as D:
        known = all(p in D.PROVIDERS for o in D.DEFAULT_ORDER.values() for p in o)
        fields = all({"label", "terms", "terms_note", "attribution"} <= set(v) for v in D.PROVIDERS.values())
        ck("DS1 the defaults reproduce the code before the seam (ESPN first for the NBA scores and the NFL week, as "
           "nba_injury_report and nfl_game_sim read them); every provider named is known, with a terms status, what "
           "it rests on and an attribution line; ESPN's terms are 'restricted', the owner's own entries 'owner'",
           D.order("nba.scores")[0] == "espn" and D.order("nfl.current_week")[0] == "espn" and known and fields
           and D.PROVIDERS["espn"]["terms"] == "restricted" and D.PROVIDERS["owner"]["terms"] == "owner"
           and D.PROVIDERS["balldontlie"]["key"] == "VIGIL_BDL_KEY", str(D.DEFAULT_ORDER))

    calls = []

    def fake(name, val):
        def f(**kw):
            calls.append(name)
            if isinstance(val, Exception):
                raise val
            return val
        return f
    out = {}
    with _Env() as D:
        saved = dict(D._ADAPTERS)
        try:
            D._ADAPTERS[("espn", "t.k")] = fake("espn", [1])
            D._ADAPTERS[("sleeper", "t.k")] = fake("sleeper", [2])
            D._ADAPTERS[("balldontlie", "t.k")] = fake("bdl", [3])
            D.DEFAULT_ORDER["t.k"] = ["espn", "balldontlie", "sleeper"]
            out["default"] = D.fetch("t.k")
            os.environ["VIGIL_SOURCES_OFF"] = "espn"
            out["off"] = D.fetch("t.k")
            os.environ["VIGIL_BDL_KEY"] = "k"
            out["key"] = D.fetch("t.k")
            os.environ.pop("VIGIL_SOURCES_OFF")
            os.environ["VIGIL_SOURCES"] = json.dumps({"t.k": ["sleeper", "espn"]})
            out["env"] = D.fetch("t.k")
            os.environ.pop("VIGIL_SOURCES")
            d = tempfile.mkdtemp(prefix="ds_")
            fp = os.path.join(d, "s.json")
            json.dump({"order": {"t.k": ["balldontlie", "espn"]}, "off": ["balldontlie"]}, open(fp, "w"))
            os.environ["VIGIL_SOURCES_FILE"] = fp
            D._file_cache[0] = 0.0
            out["file"] = D.fetch("t.k")
            os.environ.pop("VIGIL_SOURCES_FILE")
            D._file_cache[0] = 0.0
            D._ADAPTERS[("espn", "t.k")] = fake("espn", RuntimeError("refused"))
            D._ADAPTERS[("balldontlie", "t.k")] = fake("bdl", [])
            D._ADAPTERS[("sleeper", "t.k")] = fake("sleeper", None)
            calls.clear()
            try:
                D.fetch("t.k")
                out["none"] = "answered"
            except D.NoSource as e:
                out["none"] = [w for _p, w in e.tried]
            out["none_calls"] = list(calls)
            D._ADAPTERS[("balldontlie", "t.k")] = fake("bdl", [])
            out["empty_ok"] = D.fetch("t.k", empty_ok=True)
            st = D.status()
        finally:
            D._ADAPTERS.clear()
            D._ADAPTERS.update(saved)
            D.DEFAULT_ORDER.pop("t.k", None)
    ck("DS2 configuration selects the provider: the default order's first answers; VIGIL_SOURCES_OFF switches ESPN off "
       "(a switch-off rehearsal) and BALLDONTLIE is skipped WITHOUT its key, with it it answers; VIGIL_SOURCES "
       "reorders; a file reorders and switches off; the answer names its source and attribution and why each "
       "earlier provider did not; none answering raises NoSource with every reason and each provider is asked ONCE "
       "(a failure is never retried); an empty answer moves on unless empty is an answer",
       out["default"]["source"] == "espn" and out["default"]["attribution"] == "Data: ESPN"
       and out["off"]["source"] == "sleeper" and out["off"]["tried"][0][1] == "switched off by configuration"
       and "no API key" in out["off"]["tried"][1][1] and out["key"]["source"] == "balldontlie"
       and out["env"]["source"] == "sleeper" and out["file"]["source"] == "espn"
       and out["none"] == ["failed (RuntimeError)", "answered nothing", "answered nothing"]
       and out["none_calls"] == ["espn", "bdl", "sleeper"] and out["empty_ok"]["source"] == "balldontlie"
       and out["empty_ok"]["data"] == [] and any(r["kind"] == "t.k" for r in st["kinds"]),
       json.dumps({k: (v if not isinstance(v, dict) else {"source": v.get("source"), "tried": v.get("tried")})
                   for k, v in out.items()}, default=str)[:900])

    import data_sources as D
    seen = {}

    def bdl_get(url):
        seen["url"] = url
        return {"data": [{"home_team": {"abbreviation": "SAS"}, "visitor_team": {"abbreviation": "TOR"}},
                         {"home_team": {"abbreviation": "GSW"}, "visitor_team": {"abbreviation": "NYK"}}]}
    games = D._bdl_nba_scores("2026-12-15", get=bdl_get)
    with _Env(VIGIL_BDL_KEY="abc") as D2:
        hdr_src = inspect.getsource(D2._bdl_get)
    reg = D._sleeper_week(get=lambda u: {"season_type": "regular", "week": 15, "season": "2026"})
    pre = D._sleeper_week(get=lambda u: {"season_type": "pre", "week": 2})
    off = D._sleeper_week(get=lambda u: {"season_type": "off", "week": 0})
    ck("DS3 the adapters: BALLDONTLIE's free Games endpoint for one date, read into ESPN's club codes (SAS->SA, "
       "GSW->GS, NYK->NY), its key in the Authorization header as its docs say; Sleeper's documented NFL state gives "
       "the regular season's week, and nothing in the preseason or offseason",
       games == [{"home": "SA", "away": "TOR"}, {"home": "GS", "away": "NY"}]
       and "dates[]=2026-12-15" in seen["url"] and seen["url"].startswith(D.BDL_BASE + "/games")
       and '"Authorization": _key("balldontlie")' in hdr_src and reg == 15 and pre is None and off is None,
       json.dumps([games, seen, reg, pre, off]))

    import nba_injury_report as NR
    import nfl_game_sim as G
    import nfl_live
    with _Env() as D3:
        saved = dict(D3._ADAPTERS)
        try:
            D3._ADAPTERS[("espn", "nba.scores")] = lambda date: [{"home": "CLE", "away": "SA"}]
            pp = NR.played_on("2026-12-15", now=1.0)
            rep = NR.team_reports([{"home": "SA", "away": "TOR", "start_ts": 1797490800.0}], pp, now=1797440000.0)
            D3._ADAPTERS[("espn", "nba.scores")] = lambda date: []
            empty = NR.played_on("2026-12-24", now=1.0)
            D3._ADAPTERS[("sleeper", "nfl.current_week")] = lambda **kw: 15
            saved_sched = nfl_live.schedule
            nfl_live.schedule = lambda wk, season, seasontype=2: [
                {"date": "2026-12-20T23:00Z", "date_approx": True, "home": "KC", "away": "DEN"}]
            try:
                wk_dark = G.current_week()
            finally:
                nfl_live.schedule = saved_sched
        finally:
            D3._ADAPTERS.clear()
            D3._ADAPTERS.update(saved)
    sa = next((r for r in rep if r["espn"] == "SA"), {})
    ck("DS4 the wiring: the NBA back-to-back read goes through the seam, names its source, and the card's report line "
       "says where it came from; a day with no games is an answer (nobody played), not 'no source'; with ESPN's NFL "
       "schedule dark (every game a Kalshi-derived placeholder) the NFL week comes from another provider (15), "
       "never week 1",
       pp["source"] == "espn" and pp["teams"] == ["CLE", "SA"] and sa.get("b2b") is True
       and sa.get("b2b_source") == "espn" and "Data: ESPN" in sa.get("text", "") and empty["ok"] is True
       and empty["teams"] == [] and wk_dark == 15, json.dumps([pp, sa, empty, wk_dark], default=str)[:700])

    import racing
    rsrc = inspect.getsource(racing._get_json)
    ssrc = inspect.getsource(nfl_live.schedule)
    dsrc = inspect.getsource(D.fetch)
    import app as A
    route = inspect.getsource(A.api_data_sources)
    ck("DS5 no access restriction is got around: racing._get_json makes one request under one identity (no second "
       "identity on a 403), the NFL schedule never asks ESPN's cdn mirror, the seam asks each provider once and never "
       "retries a failure, and the sources route only reads configuration (no fetch)",
       not hasattr(racing, "_UA_ALT") and rsrc.count("urlopen(") == 1 and "for ua in" not in rsrc
       and "cdn.espn.com" not in ssrc and "retry" not in dsrc.lower().replace("never retries", "")
       and "fetch(" not in route.replace("data_sources.status()", ""), "")

    run_layer(ck)


def _ctr(calls, name, val):
    def f(**kw):
        calls.append(name)
        if isinstance(val, Exception):
            raise val
        return val() if callable(val) else val
    return f


def run_layer(ck):
    """DS6-DS13: the rest of the ingestion layer (the owner's second note, 2026-12-16)."""
    import nba_contest
    G1 = [{"home": "NY", "away": "BOS"}, {"home": "LAL", "away": "DEN"}]
    G2 = [{"home": "NY", "away": "BOS"}, {"home": "GS", "away": "PHX"}]

    # DS6 the schema ---------------------------------------------------------------------------------------------
    calls = []
    with _Env(VIGIL_BDL_KEY="k") as D:
        saved = dict(D._ADAPTERS)
        try:
            D._ADAPTERS[("espn", "nba.scores")] = _ctr(calls, "espn", [{"home": "XXX", "away": "BOS"}])
            D._ADAPTERS[("balldontlie", "nba.scores")] = _ctr(calls, "bdl", G1 + [dict(G1[0])])
            r1 = D.fetch("nba.scores", empty_ok=True, date="2026-12-10")
            D._ADAPTERS[("sleeper", "nfl.current_week")] = _ctr(calls, "sl", 25)
            try:
                D.fetch("nfl.current_week", exclude=("espn",))
                wk = "answered"
            except D.NoSource as e:
                wk = [w for _p, w in e.tried]
            bad = []
            for data in ([{"home": "NY"}], {"home": "NY", "away": "BOS"}, [["NY", "BOS"]]):
                try:
                    D.check("nba.scores", data)
                    bad.append("passed")
                except D.Malformed:
                    bad.append("refused")
            for v in (True, 0, 19, "15", 15.0):
                try:
                    D.check("nfl.current_week", v)
                    bad.append("passed")
                except D.Malformed:
                    bad.append("refused")
            ok15 = D.check("nfl.current_week", 15)
        finally:
            D._ADAPTERS.clear()
            D._ADAPTERS.update(saved)
    ck("DS6 one internal shape a kind: an answer naming a club that is not a franchise (a mapping gap) is that "
       "provider's FAILURE and the next is asked, rows repeated by key are kept once and counted, a week outside 1-18 "
       "or not a whole number is refused, a malformed row or shape is refused",
       r1["source"] == "balldontlie" and r1["data"] == G1 and r1.get("dupes") == 1
       and "does not fit the schema" in r1["tried"][0][1] and isinstance(wk, list)
       and any("does not fit the schema" in w for w in wk) and bad == ["refused"] * 3 + ["refused"] * 5
       and ok15 == (15, 0), json.dumps([r1.get("tried"), wk, bad], default=str)[:600])

    # DS7 identity -------------------------------------------------------------------------------------------------
    import data_sources as D
    names = ["LeBron James", "Shai Gilgeous-Alexander", "Jaren Jackson Jr.", "Gary Payton II", "D'Angelo Russell",
             "Karl-Anthony Towns", "OG Anunoby", "Kelly Oubre Jr"]
    ck("DS7 identity: a provider's club code into Vigil's (GSW -> GS, NOP -> NO, UTA -> UTAH, case folded), one game "
       "key whoever reported it, and a player key that is the contest center's name rule with accents folded "
       "(Jokić == Jokic, Dončić == Doncic)",
       D.canon_team("nba", "balldontlie", "gsw") == "GS" and D.canon_team("nba", "balldontlie", "NOP") == "NO"
       and D.canon_team("nba", "balldontlie", "UTA") == "UTAH" and D.canon_team("nba", "espn", "bos") == "BOS"
       and D.game_key("nba", "2026-12-15T00:00", "NY", "BOS") == "nba:2026-12-15:BOS@NY"
       and D.player_key("Nikola Jokić") == "nikola jokic" == nba_contest.name_key("Nikola Jokic")
       and D.player_key("Luka Dončić") == D.player_key("Luka Doncic")
       and all(D.player_key(n) == nba_contest.name_key(n) for n in names),
       str([D.player_key(n) for n in names]))

    # DS8 the cache ------------------------------------------------------------------------------------------------
    calls = []
    with _Env() as D:
        saved = dict(D._ADAPTERS)
        try:
            D._ADAPTERS[("espn", "nba.scores")] = _ctr(calls, "espn", G1)
            a = D.fetch("nba.scores", empty_ok=True, date="2026-12-11")
            b = D.fetch("nba.scores", empty_ok=True, date="2026-12-11")
            n_same = len(calls)
            D.fetch("nba.scores", empty_ok=True, date="2026-12-12")
            n_date = len(calls)
            os.environ["VIGIL_SOURCES_OFF"] = "sleeper"           # any configuration change is a new read
            D.fetch("nba.scores", empty_ok=True, date="2026-12-11")
            n_conf = len(calls)
            os.environ.pop("VIGIL_SOURCES_OFF")
            D.fetch("nba.scores", empty_ok=True, date="2026-12-11", cache=False)
            n_nocache = len(calls)
            D.import_manual("nba.scores", G2, "NBA.com", params={"date": "2026-12-30"})
            D.fetch("nba.scores", empty_ok=True, date="2026-12-11")
            n_import = len(calls)
            big = D.CACHE_MAX
            for i in range(big + 20):
                D._keep(D._CACHE, ("x", i), (0, {}))
            bounded = len(D._CACHE) == big
        finally:
            D._ADAPTERS.clear()
            D._ADAPTERS.update(saved)
    ck("DS8 the cache: a kind's answer is kept its ttl per parameters (the second read asks nobody, `cached`), a "
       "new date, a changed configuration, cache=False and a new manual entry are each a new read; the store is "
       "bounded",
       a["source"] == "espn" and b.get("cached") is True and n_same == 1 and n_date == 2 and n_conf == 3
       and n_nocache == 4 and n_import == 5 and bounded, str([n_same, n_date, n_conf, n_nocache, n_import]))

    # DS9 last good, stale, the failure hold ------------------------------------------------------------------------
    calls = []
    import nba_injury_report as NR
    with _Env() as D:
        saved = dict(D._ADAPTERS)
        try:
            D._ADAPTERS[("espn", "nba.scores")] = _ctr(calls, "espn", G1)
            D.fetch("nba.scores", empty_ok=True, date="2026-12-13", cache=False)
            D._ADAPTERS[("espn", "nba.scores")] = _ctr(calls, "espn", RuntimeError("refused"))
            try:
                st = D.fetch("nba.scores", empty_ok=True, date="2026-12-13", cache=False)
            except D.NoSource as e:                      # fails the check below, never the file
                st = {"stale_reason": str(e)}
            n1 = len(calls)
            pp = NR.played_on("2026-12-13", now=2e9)
            n2 = len(calls)
            rep = NR.team_reports([{"home": "NY", "away": "PHI", "start_ts": 1797490800.0}], pp, now=1797440000.0)
            for k, v in list(D._LKG.items()):          # the window passed
                D._LKG[k] = D.Result(v, ts=v["ts"] - 7 * 3600)
            D._FAILS.clear()
            try:
                D.fetch("nba.scores", empty_ok=True, date="2026-12-13", cache=False)
                old = "answered"
            except D.NoSource:
                old = "nosource"
            D._ADAPTERS[("espn", "t.k")] = _ctr(calls, "tk", [1])
            D.DEFAULT_ORDER["t.k"] = ["espn"]
            D.fetch("t.k")
            D._ADAPTERS[("espn", "t.k")] = _ctr(calls, "tk", RuntimeError("x"))
            try:
                D.fetch("t.k")
                noschema = "answered"
            except D.NoSource:
                noschema = "nosource"
        finally:
            D._ADAPTERS.clear()
            D._ADAPTERS.update(saved)
            D.DEFAULT_ORDER.pop("t.k", None)
    ny = next((r for r in rep if r["espn"] == "NY"), {})
    ck("DS9 the last good answer: when no provider answers, a kind with a window serves its last fresh answer "
       "EXPLICITLY stale (stale, age, the reason, the original read time), the back-to-back read says so on the card; "
       "a read nobody answered is held a minute (the next ask calls no provider); past the window, or for a kind "
       "without one, nothing is served",
       st.get("stale") is True and st["data"] == G1 and st["source"] == "espn" and "refused" not in st["stale_reason"]
       and "failed (RuntimeError)" in st["stale_reason"] and isinstance(st.get("age_s"), float)
       and pp.get("stale") is True and pp["ok"] is True and pp["teams"] == sorted({"NY", "BOS", "LAL", "DEN"})
       and n2 == n1 and "last good read" in ny.get("text", "") and ny.get("b2b") is True
       and old == "nosource" and noschema == "nosource",
       json.dumps([st.get("stale_reason"), pp, ny.get("text"), n1, n2, old, noschema], default=str)[:800])

    # DS10 no silent fallback to a restricted source; per-kind switches -----------------------------------------------
    calls = []
    out = {}
    with _Env(VIGIL_BDL_KEY="k") as D:
        saved = dict(D._ADAPTERS)
        try:
            os.environ["VIGIL_SOURCES"] = json.dumps({"nba.scores": ["balldontlie", "espn"]})
            D._ADAPTERS[("balldontlie", "nba.scores")] = _ctr(calls, "bdl", RuntimeError("down"))
            D._ADAPTERS[("espn", "nba.scores")] = _ctr(calls, "espn", G1)
            try:
                D.fetch("nba.scores", empty_ok=True, date="2026-12-14", cache=False, stale_ok=False)
                out["blocked"] = "answered"
            except D.NoSource as e:
                out["blocked"] = [w for _p, w in e.tried]
            out["calls_blocked"] = list(calls)
            D._FAILS.clear()
            os.environ["VIGIL_SOURCES_RESTRICTED_FALLBACK"] = "1"
            out["allowed"] = D.fetch("nba.scores", empty_ok=True, date="2026-12-14", cache=False)
            os.environ.pop("VIGIL_SOURCES_RESTRICTED_FALLBACK")
            os.environ["VIGIL_SOURCES_OFF"] = "balldontlie"
            out["first"] = D.fetch("nba.scores", empty_ok=True, date="2026-12-14", cache=False)
            os.environ["VIGIL_SOURCES_OFF"] = "espn:nba.scores"
            os.environ.pop("VIGIL_SOURCES")
            D._ADAPTERS[("balldontlie", "nba.scores")] = _ctr(calls, "bdl", G2)
            out["kindoff"] = D.fetch("nba.scores", empty_ok=True, date="2026-12-14", cache=False)
            out["status"] = D.status()
        finally:
            D._ADAPTERS.clear()
            D._ADAPTERS.update(saved)
    st_nba = next(k for k in out["status"]["kinds"] if k["kind"] == "nba.scores")
    ck("DS10 no silent fallback to a restricted source: with BALLDONTLIE asked first and failing, ESPN is NOT asked "
       "(NoSource names why) unless the configuration allows it, and then the answer says restricted_fallback; "
       "BALLDONTLIE switched off makes ESPN simply first (no fallback); a provider is switched off for ONE kind "
       "('espn:nba.scores'); every answer carries its terms; the status says what the switches reach",
       isinstance(out["blocked"], list) and any("restricted source" in w for w in out["blocked"])
       and out["calls_blocked"] == ["bdl"] and out["allowed"]["source"] == "espn"
       and out["allowed"].get("restricted_fallback") is True and out["allowed"]["terms"] == "restricted"
       and out["first"]["source"] == "espn" and not out["first"].get("restricted_fallback")
       and out["kindoff"]["source"] == "balldontlie" and out["kindoff"]["terms"] == "permitted"
       and any(p["provider"] == "espn" and p["off"] for p in st_nba["providers"])
       and "not switched off here" in out["status"]["scope"],
       json.dumps({k: (v if not isinstance(v, dict) else {"s": v.get("source"), "rf": v.get("restricted_fallback")})
                   for k, v in out.items() if k != "status"}, default=str)[:700])

    # DS11 the owner's entries -------------------------------------------------------------------------------------
    errs = []
    with _Env() as D:
        saved = dict(D._ADAPTERS)
        try:
            now = 1.8e9
            for args, kw in ((("nba.bogus", G1, "x"), {"params": {}}),
                             (("nba.scores", G1, "x"), {"params": {}}),
                             (("nba.scores", G1, "x"), {"params": {"date": "12/15/2026"}}),
                             (("nba.scores", [{"home": "ZZZ", "away": "BOS"}], "x"), {"params": {"date": "2026-12-15"}}),
                             (("nba.scores", G1, " "), {"params": {"date": "2026-12-15"}}),
                             (("nba.scores", G1, "x"), {"params": {"date": "2026-12-15"}, "source_ts": now + 7200}),
                             (("nfl.current_week", 30, "x"), {})):
                try:
                    D.import_manual(*args, now=now, **kw)
                    errs.append("kept")
                except ValueError:
                    errs.append("refused")
            e1 = D.import_manual("nba.scores", G2 + [dict(G2[0])], "NBA.com box score",
                                 params={"date": "2026-12-15"}, source_ts=now - 600, note="ESPN down", now=now)
            D._ADAPTERS[("espn", "nba.scores")] = lambda date: (_ for _ in ()).throw(RuntimeError("down"))
            got = D.fetch("nba.scores", empty_ok=True, date="2026-12-15", cache=False, stale_ok=False)
            other = None
            try:
                D.fetch("nba.scores", empty_ok=True, date="2026-12-16", cache=False, stale_ok=False)
            except D.NoSource as e:
                other = [p for p, _w in e.tried]
            gone = D.delete_manual(e1["id"])
            after = D.manual_entries("nba.scores")
            import app as A
            c = A.app.test_client()
            auth = {}
            user, pw = os.environ.get("BASIC_AUTH_USER"), os.environ.get("BASIC_AUTH_PASS")
            if user and pw:
                import base64
                auth = {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}
            body = {"kind": "nba.scores", "params": {"date": "2026-12-20"}, "data": G1, "source": "TV"}
            r_tok = c.post("/api/data/import", json=body, headers=dict(auth, **{"X-Sim-Token": "t"}))
            r_txt = c.post("/api/data/import", data=json.dumps(body), headers=dict(auth, **{"Content-Type":
                                                                                           "text/plain"}))
            r_bad = c.post("/api/data/import", json=dict(body, kind="nba.bogus"), headers=auth)
            r_ok = c.post("/api/data/import", json=body, headers=auth)
            r_src = c.get("/api/data/sources", headers=auth)
        finally:
            D._ADAPTERS.clear()
            D._ADAPTERS.update(saved)
    js = r_src.get_json() or {}
    ck("DS11 your entries: refused unless the kind, its parameters (a YYYY-MM-DD date), every club code, the source "
       "and a time not in the future fit; a kept entry (duplicates counted) answers when the providers before it do "
       "not, named 'Your entry (<source>)' with your source, its time and note, for its own date only; it can be "
       "removed; the route refuses the automation token and non-JSON, refuses a bad kind, keeps a good one and the "
       "sources route lists it",
       errs == ["refused"] * 7 and e1["dupes"] == 1 and got["source"] == "owner"
       and got["attribution"] == "Your entry (NBA.com box score)" and got["data"] == G2
       and got["owner_entry"]["note"] == "ESPN down" and got["owner_entry"]["source_ts"] == now - 600
       and other is not None and "owner" in other and gone is True and after == []
       and r_tok.status_code == 403 and r_txt.status_code == 415 and r_bad.status_code == 400
       and r_ok.status_code == 200 and any(m.get("source") == "TV" for m in js.get("manual") or []),
       json.dumps([errs, got.get("source"), got.get("attribution"), r_tok.status_code, r_txt.status_code,
                   r_bad.status_code, r_ok.status_code, r_src.status_code], default=str)[:600])

    # DS12 validation against the last good answer from another provider ---------------------------------------------
    with _Env(VIGIL_BDL_KEY="k") as D:
        saved = dict(D._ADAPTERS)
        try:
            D._ADAPTERS[("espn", "nba.scores")] = lambda date: G1
            D._ADAPTERS[("balldontlie", "nba.scores")] = lambda date: G2
            D.fetch("nba.scores", empty_ok=True, date="2026-12-17", cache=False)
            os.environ["VIGIL_SOURCES"] = json.dumps({"nba.scores": ["balldontlie"]})
            c1 = D.fetch("nba.scores", empty_ok=True, date="2026-12-17", cache=False)
            c2 = D.fetch("nba.scores", empty_ok=True, date="2026-12-17", cache=False)
            D._ADAPTERS[("balldontlie", "nba.scores")] = lambda date: G1
            os.environ["VIGIL_SOURCES"] = json.dumps({"nba.scores": ["espn"]})
            D.fetch("nba.scores", empty_ok=True, date="2026-12-18", cache=False)
            os.environ["VIGIL_SOURCES"] = json.dumps({"nba.scores": ["balldontlie"]})
            c3 = D.fetch("nba.scores", empty_ok=True, date="2026-12-18", cache=False)
        finally:
            D._ADAPTERS.clear()
            D._ADAPTERS.update(saved)
    conf = c1.get("conflict") or {}
    ck("DS12 validation against existing records: a fresh answer that disagrees with the last good one from ANOTHER "
       "provider for the same read carries the disagreement (which games only each has) and is ledgered, never "
       "silently resolved; the same provider again, or providers that agree, carry none",
       conf.get("with") == "espn" and conf.get("only_here") == ["PHX@GS"] and conf.get("only_there") == ["DEN@LAL"]
       and not c2.get("conflict") and not c3.get("conflict"), json.dumps([conf, c2.get("conflict"),
                                                                          c3.get("conflict")], default=str))

    # DS13 the card ------------------------------------------------------------------------------------------------
    root = os.path.join(_ROOT)
    html = open(os.path.join(root, "templates", "index.html"), encoding="utf-8").read()
    js_src = open(os.path.join(root, "static", "datasources.js"), encoding="utf-8").read()
    app_js = open(os.path.join(root, "static", "research.js"), encoding="utf-8").read()     # the tab's opener
    i = html.index('<div id="tab-research"')
    research = html[i:html.index("<!-- /tab-research -->", i)]
    urls = set(re_findall(r'fetch\("([^"]+)"', js_src))
    ck("DS13 the Data sources card sits on the Research tab (Tools), loads with it, and the page talks to nothing "
       "but /api/data/sources and /api/data/import (no other site, no provider); entries are written as JSON",
       'id="dsCard"' in research and 'id="dsForm"' in research and "/static/datasources.js" in html
       and "initDataSources()" in app_js and urls == {"/api/data/sources", "/api/data/import"}
       and '"Content-Type": "application/json"' in js_src and not re_findall(r"https?://", js_src), str(urls))

    # DS14: the review's findings (Fable, 2026-12-16), each pinned
    class _Clock(object):
        t = 1.8e9

        def time(self):
            return self.t
    calls = []
    out = {}
    import data_sources as D0
    real_time = D0.time
    with _Env(VIGIL_BDL_KEY="k") as D:
        saved = dict(D._ADAPTERS)
        try:
            clk = _Clock()
            D.time = clk
            state = {"up": False}
            D._ADAPTERS[("espn", "nba.scores")] = (lambda date: (calls.append("espn"), G1 if state["up"] else
                                                                 (_ for _ in ()).throw(RuntimeError("down")))[1])
            seq = []
            for dt, up in ((0, False), (30, True), (59, True), (61, True)):
                clk.t = 1.8e9 + dt
                state["up"] = up
                n0 = len(calls)
                try:
                    D.fetch("nba.scores", empty_ok=True, date="2026-12-19", cache=False, stale_ok=False)
                    seq.append(("answered", len(calls) - n0))
                except D.NoSource:
                    seq.append(("nosource", len(calls) - n0))
            out["hold"] = seq
            D.time = real_time
            # a missing key made ESPN first: said on the answer
            os.environ.pop("VIGIL_BDL_KEY")
            os.environ["VIGIL_SOURCES"] = json.dumps({"nba.scores": ["balldontlie", "espn"]})
            D._ADAPTERS[("espn", "nba.scores")] = lambda date: G1
            out["first"] = D.fetch("nba.scores", empty_ok=True, date="2026-12-20", cache=False)
            os.environ.pop("VIGIL_SOURCES")
            # a removed entry is never served stale; a switched-off provider's last good is not served
            e = D.import_manual("nba.scores", G2, "TV", params={"date": "2026-12-21"})
            D._ADAPTERS[("espn", "nba.scores")] = lambda date: (_ for _ in ()).throw(RuntimeError("x"))
            got = D.fetch("nba.scores", empty_ok=True, date="2026-12-21", cache=False)
            D.delete_manual(e["id"])
            D._FAILS.clear()
            try:
                D.fetch("nba.scores", empty_ok=True, date="2026-12-21", cache=False)
                out["after_delete"] = "served"
            except D.NoSource:
                out["after_delete"] = "nosource"
            D._ADAPTERS[("espn", "nba.scores")] = lambda date: G1
            D.fetch("nba.scores", empty_ok=True, date="2026-12-22", cache=False)
            os.environ["VIGIL_SOURCES_OFF"] = "espn"
            D._FAILS.clear()
            try:
                D.fetch("nba.scores", empty_ok=True, date="2026-12-22", cache=False)
                out["off_lkg"] = "served"
            except D.NoSource:
                out["off_lkg"] = "nosource"
            os.environ.pop("VIGIL_SOURCES_OFF")
            try:
                D.import_manual(["nba.scores"], G1, "x", params={"date": "2026-12-21"})
                out["kind"] = "kept"
            except ValueError:
                out["kind"] = "refused"
            import app as A
            c = A.app.test_client()
            tok = c.get("/api/data/sources", headers={"X-Sim-Token": "t"}).get_json() or {}
            D.import_manual("nba.scores", G2, "TV", params={"date": "2026-12-23"})
            mine = c.get("/api/data/sources").get_json() or {}
            tok2 = c.get("/api/data/sources", headers={"X-Sim-Token": "t"}).get_json() or {}
        finally:
            D.time = real_time
            D._ADAPTERS.clear()
            D._ADAPTERS.update(saved)
    ck("DS14 the review's findings: a read nobody answered is held 60 s from the ask that FAILED, not re-stamped by "
       "held asks (fail at 0, held at +30 and +59 with no provider asked, asked again at +61 and answered); a missing "
       "key that makes ESPN first is said on the answer; a removed entry is never served stale; a switched-off "
       "provider's last good answer is not served; a kind that is not a string is refused in words; the sources "
       "table read with the automation token leaves out the owner's entries",
       out["hold"] == [("nosource", 1), ("nosource", 0), ("nosource", 0), ("answered", 1)]
       and out["first"]["source"] == "espn" and out["first"].get("restricted_first_because") == ["balldontlie"]
       and got["source"] == "owner" and out["after_delete"] == "nosource" and out["off_lkg"] == "nosource"
       and out["kind"] == "refused" and tok2.get("manual") == [] and len(mine.get("manual") or []) >= 1
       and "manual_note" in tok, json.dumps({k: v for k, v in out.items() if k != "first"}, default=str)[:600])

    # DS15: the Opus review's findings
    out = {}
    with _Env(VIGIL_BDL_KEY="k") as D:
        saved = dict(D._ADAPTERS)
        try:
            D._ADAPTERS[("espn", "nba.scores")] = lambda date: G1
            D.fetch("nba.scores", empty_ok=True, date="2026-12-24", cache=False)      # ESPN's last good copy
            os.environ["VIGIL_SOURCES"] = json.dumps({"nba.scores": ["balldontlie", "espn"]})
            D._ADAPTERS[("balldontlie", "nba.scores")] = lambda date: (_ for _ in ()).throw(RuntimeError("down"))
            try:
                r = D.fetch("nba.scores", empty_ok=True, date="2026-12-24", cache=False)
                out["behind"] = r.get("source")
            except D.NoSource:
                out["behind"] = "nosource"
            try:                                    # the second ask, inside the 60 s hold (Fable's review)
                r = D.fetch("nba.scores", empty_ok=True, date="2026-12-24", cache=False)
                out["behind_held"] = r.get("source")
            except D.NoSource:
                out["behind_held"] = "nosource"
            os.environ.pop("VIGIL_SOURCES")
            D._FAILS.clear()
            D._ADAPTERS[("espn", "nba.scores")] = lambda date: (_ for _ in ()).throw(RuntimeError("down"))
            os.environ.pop("VIGIL_BDL_KEY")         # nobody permitted is asked: only the exclusion can hold it back
            try:
                r = D.fetch("nba.scores", empty_ok=True, date="2026-12-24", cache=False, exclude=("espn",))
                out["excluded"] = r.get("source")
            except D.NoSource:
                out["excluded"] = "nosource"
            # an entry removed by ANOTHER worker (the shared file rewritten behind this process's back)
            D._FAILS.clear()
            D.import_manual("nba.scores", G2, "TV", params={"date": "2026-12-25"})
            D.fetch("nba.scores", empty_ok=True, date="2026-12-25", cache=False)        # the owner's answer, kept
            with open(D.manual_path(), "w") as fh:
                json.dump([], fh)
            D._FAILS.clear()
            try:
                r = D.fetch("nba.scores", empty_ok=True, date="2026-12-25", cache=False)
                out["other_worker"] = r.get("source")
            except D.NoSource:
                out["other_worker"] = "nosource"
            st = D.status()
        finally:
            D._ADAPTERS.clear()
            D._ADAPTERS.update(saved)
    with _Env() as D:
        os.environ["VIGIL_SOURCES"] = json.dumps({"nba.scores": ["owner", "espn"]})
        st2 = D.status()
        os.environ.pop("VIGIL_SOURCES")
    esp2 = next(p for k in st2["kinds"] if k["kind"] == "nba.scores" for p in k["providers"] if p["provider"] == "espn")
    ck("DS15 the stale path keeps the rules (Opus's review): ESPN's last good copy is NOT served behind a permitted "
       "provider that failed -- on the asking call and on a held one inside the 60 s hold -- nor for a caller that excluded ESPN; an entry removed in another worker (the shared "
       "file) is not served stale; the status page marks ESPN blocked only behind a provider fetch would ask (the "
       "owner's entries or a keyless provider ahead do not count)",
       out["behind"] == "nosource" and out["behind_held"] == "nosource" and out["excluded"] == "nosource"
       and out["other_worker"] == "nosource"
       and esp2["blocked_as_fallback"] is False, json.dumps(out))


def re_findall(pat, s):
    import re
    return re.findall(pat, s)

if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
