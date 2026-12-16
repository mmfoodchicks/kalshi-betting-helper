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

_ENV = ("VIGIL_SOURCES", "VIGIL_SOURCES_OFF", "VIGIL_SOURCES_FILE", "VIGIL_BDL_KEY")


class _Env(object):
    def __init__(self, **kv):
        self.kv = kv

    def __enter__(self):
        import data_sources as D
        self.saved = {k: os.environ.get(k) for k in _ENV}
        for k in _ENV:
            os.environ.pop(k, None)
        os.environ.update({k: v for k, v in self.kv.items() if v is not None})
        D._file_cache[0], D._file_cache[1] = 0.0, {}
        return D

    def __exit__(self, *a):
        import data_sources as D
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        D._file_cache[0], D._file_cache[1] = 0.0, {}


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


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
