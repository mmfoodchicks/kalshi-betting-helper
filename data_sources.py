"""Provider-independent data ingestion (2026-12-16; research/reports/data_sources.md).

The owner (2026-12-16): "Build a provider-independent data ingestion architecture so Vigil is not permanently
dependent on one provider. Add source attribution and configurable provider selection. Do not bypass access
restrictions or begin any paid subscriptions without my approval."

ESPN's terms bar automated access (Disney Terms of Use 2.B(x), read 2026-12-16), and about 29 production modules
read ESPN directly (the audit, data_sources.md section 2). This module is the seam a migration goes through: a read
is asked for by WHAT it is -- (sport, kind), e.g. ("nba", "scores") -- and answered by the first configured provider
that can, each answer carrying its source and the attribution to show beside it.

  PROVIDERS   every source Vigil reads or may read: its label, its terms status as last read (permitted /
              restricted / unverified / owner), what that rests on, the attribution line, whether it needs a key.
  ORDER       per "sport.kind", the providers to try in order. The DEFAULTS reproduce what the code did before this
              module (ESPN first where ESPN was the source), so nothing changes until the configuration does.
  Config      VIGIL_SOURCES        JSON {"sport.kind": ["provider", ...]} replacing an order;
              VIGIL_SOURCES_OFF    comma list of providers never to call (e.g. "espn" -- a switch-off rehearsal);
              VIGIL_SOURCES_FILE   a JSON file with "order" and "off" (the same shapes), read once a minute.
              A key-needing provider is skipped without its key (VIGIL_BDL_KEY in the environment).
  fetch()     tries the order; returns Result(data, source, attribution, ts, tried) -- `tried` says why each provider
              before the one that answered did not (off, no key, no adapter, failed, empty) -- or raises NoSource with
              every reason. Never retries a refused provider under another identity: a refusal is a failure.
  status()    the table a page shows: each kind's order, each provider's terms and its last success / failure.

Adapters register with @adapter(provider, "sport.kind"); each is a thin call into the module that already reads
that source, so the reading code stays where its guards are. Adding a provider is an adapter and a PROVIDERS row;
making it the default is a configuration change the owner sees, never a code default flipped quietly.
"""
import json
import os
import threading
import time

import errlog

PROVIDERS = {
    "espn": {"label": "ESPN (site and core APIs)", "terms": "restricted",
             "terms_note": "Disney Terms of Use (2024-05-24) 2.B(x) bar access by 'robot, spider, script, or other "
                           "automated means', with no personal-use exception (read 2026-12-16); the owner is "
                           "deciding the migration", "attribution": "Data: ESPN", "key": None},
    "sleeper": {"label": "Sleeper API", "terms": "unverified",
                "terms_note": "api.sleeper.app/v1 is documented (state, players); the projections and stats "
                              "endpoints Vigil reads (api.sleeper.com) are not; terms not yet read",
                "attribution": "Data: Sleeper", "key": None},
    "nhle": {"label": "NHL (api-web.nhle.com)", "terms": "unverified",
             "terms_note": "the league's own public API; terms not yet read", "attribution": "Data: NHL",
             "key": None},
    "statsapi": {"label": "MLB Stats API (statsapi.mlb.com)", "terms": "unverified",
                 "terms_note": "terms not yet read", "attribution": "Data: MLB", "key": None},
    "nflverse": {"label": "nflverse", "terms": "permitted",
                 "terms_note": "play-by-play CC BY 4.0; FTN charting CC BY-SA 4.0 (credited)",
                 "attribution": "Data: nflverse (CC BY 4.0); FTN Data via nflverse (CC BY-SA 4.0)", "key": None},
    "kalshi": {"label": "Kalshi", "terms": "unverified", "terms_note": "market data Vigil prices against",
               "attribution": "Prices: Kalshi", "key": None},
    "balldontlie": {"label": "BALLDONTLIE", "terms": "permitted",
                    "terms_note": "terms (2026-10-20) section 6: 'any lawful personal or commercial purpose', "
                                  "fantasy and lawful wagering named, caching allowed, no attribution required; "
                                  "FREE tier = teams, players, games at 5 requests a minute; box scores and "
                                  "injuries are ALL-STAR ($9.99/month a league: the owner's approval first)",
                    "attribution": "Data: BALLDONTLIE", "key": "VIGIL_BDL_KEY"},
    "owner": {"label": "the owner's own entry", "terms": "owner",
              "terms_note": "typed or pasted by the owner, with his source and its time",
              "attribution": "Your entry", "key": None},
}

# The defaults reproduce the code as it was: the first provider is the one the existing reader used.
DEFAULT_ORDER = {
    "nfl.current_week": ["espn", "sleeper"],
    "nba.scores": ["espn", "balldontlie"],
}

FILE_TTL_S = 60
BDL_BASE = "https://api.balldontlie.io/v1"
SLEEPER_STATE = "https://api.sleeper.app/v1/state/nfl"
# BALLDONTLIE's NBA abbreviations -> ESPN's (the codes the rest of Vigil keys on; nba_pbp.FRANCHISES)
_BDL_TO_ESPN = {"GSW": "GS", "NOP": "NO", "NYK": "NY", "SAS": "SA", "UTA": "UTAH", "WAS": "WSH"}

_ADAPTERS = {}
_health = {}                       # (provider, kind) -> {"ok_ts", "fail_ts", "fail_why"}
_lock = threading.Lock()
_file_cache = [0.0, {}]


class NoSource(Exception):
    """No configured provider answered; `tried` lists each with why."""

    def __init__(self, kind, tried):
        self.kind, self.tried = kind, tried
        super().__init__(f"no source answered {kind}: " + "; ".join(f"{p}: {w}" for p, w in tried))


class Result(dict):
    """data, source, attribution, ts, tried -- a dict, so it serializes as it is."""

    @property
    def data(self):
        return self["data"]


def adapter(provider, kind):
    def deco(fn):
        _ADAPTERS[(provider, kind)] = fn
        return fn
    return deco


def _file_conf():
    path = os.environ.get("VIGIL_SOURCES_FILE")
    if not path:
        return {}
    now = time.time()
    if now - _file_cache[0] < FILE_TTL_S:
        return _file_cache[1]
    conf = {}
    try:
        with open(path, encoding="utf-8") as fh:
            conf = json.load(fh) or {}
    except FileNotFoundError:
        conf = {}
    except Exception as e:                      # a broken file is ledgered and ignored: the defaults stand
        errlog.note("SOURCES-config", e, path=path)
        conf = {}
    _file_cache[0], _file_cache[1] = now, conf if isinstance(conf, dict) else {}
    return _file_cache[1]


def off():
    """Providers switched off by configuration (env and file together)."""
    s = {x.strip() for x in (os.environ.get("VIGIL_SOURCES_OFF") or "").split(",") if x.strip()}
    s |= {str(x) for x in (_file_conf().get("off") or [])}
    return s


def order(kind):
    """The configured provider order for `kind` ("sport.kind"): the environment's, else the file's, else the
    default; unknown providers dropped."""
    env = os.environ.get("VIGIL_SOURCES")
    o = None
    if env:
        try:
            o = (json.loads(env) or {}).get(kind)
        except ValueError as e:
            errlog.note("SOURCES-config", e, path="VIGIL_SOURCES")
    if o is None:
        o = (_file_conf().get("order") or {}).get(kind)
    if o is None:
        o = DEFAULT_ORDER.get(kind, [])
    return [p for p in o if p in PROVIDERS]


def _key(provider):
    name = PROVIDERS[provider].get("key")
    return os.environ.get(name) if name else None


def attribution(provider):
    return (PROVIDERS.get(provider) or {}).get("attribution") or provider


def fetch(kind, exclude=(), empty_ok=False, **params):
    """The first configured provider that answers `kind` with something non-empty (or, with `empty_ok`, anything
    but None -- "no NBA games that day" is an answer): a Result. Raises NoSource with every provider's reason when
    none does."""
    tried = []
    dead = off()
    for p in order(kind):
        if p in exclude:
            tried.append((p, "excluded by the caller"))
            continue
        if p in dead:
            tried.append((p, "switched off by configuration"))
            continue
        fn = _ADAPTERS.get((p, kind))
        if fn is None:
            tried.append((p, "no adapter for this kind"))
            continue
        if PROVIDERS[p].get("key") and not _key(p):
            tried.append((p, f"no API key ({PROVIDERS[p]['key']})"))
            continue
        try:
            data = fn(**params)
        except Exception as e:                      # one provider failing is a reason, never a crash
            _mark(p, kind, False, f"{type(e).__name__}: {e}"[:200])
            tried.append((p, f"failed ({type(e).__name__})"))
            continue
        if data is None or (not empty_ok and hasattr(data, "__len__") and len(data) == 0):
            tried.append((p, "answered nothing"))
            continue
        _mark(p, kind, True)
        return Result(data=data, source=p, attribution=attribution(p), ts=time.time(), tried=tried)
    raise NoSource(kind, tried)


def _mark(provider, kind, ok, why=None):
    with _lock:
        h = _health.setdefault((provider, kind), {})
        if ok:
            h["ok_ts"] = time.time()
        else:
            h["fail_ts"], h["fail_why"] = time.time(), why


def status():
    """Every kind with its order, and every provider with its terms and (this process's) last result."""
    kinds = sorted(set(DEFAULT_ORDER) | {k for _p, k in _ADAPTERS})
    dead = off()
    rows = []
    for k in kinds:
        rows.append({"kind": k, "order": order(k), "default": DEFAULT_ORDER.get(k, []),
                     "providers": [{"provider": p, "adapter": (p, k) in _ADAPTERS, "off": p in dead,
                                    "key_needed": PROVIDERS[p].get("key"),
                                    "key_present": bool(_key(p)) if PROVIDERS[p].get("key") else None,
                                    "terms": PROVIDERS[p]["terms"], **(_health.get((p, k)) or {})}
                                   for p in order(k)]})
    return {"providers": PROVIDERS, "kinds": rows, "off": sorted(dead)}


# ---- adapters ---------------------------------------------------------------------------------------------------
@adapter("espn", "nba.scores")
def _espn_nba_scores(date):
    """[{home, away}] ESPN codes, franchise games, for the ET date (nba_matchup.fetch_games)."""
    import nba_matchup as NM
    return [{"home": g.get("home"), "away": g.get("away")} for g in (NM.fetch_games(str(date)[:10]) or [])]


@adapter("balldontlie", "nba.scores")
def _bdl_nba_scores(date, get=None):
    """[{home, away}] in ESPN's codes from BALLDONTLIE's free Games endpoint (one request; the key in the
    Authorization header, as its docs say)."""
    get = get or _bdl_get
    d = get(f"{BDL_BASE}/games?dates[]={str(date)[:10]}&per_page=100")
    out = []
    for g in (d or {}).get("data") or []:
        h = ((g.get("home_team") or {}).get("abbreviation") or "").upper()
        a = ((g.get("visitor_team") or {}).get("abbreviation") or "").upper()
        if h and a:
            out.append({"home": _BDL_TO_ESPN.get(h, h), "away": _BDL_TO_ESPN.get(a, a)})
    return out


def _bdl_get(url):
    import urllib.request
    req = urllib.request.Request(url, headers={"Authorization": _key("balldontlie") or "",
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))


@adapter("sleeper", "nfl.current_week")
def _sleeper_week(get=None, **_):
    """Sleeper's documented NFL state: {"week", "season", "season_type"} -> the week (int), regular season only."""
    if get is None:
        import racing
        get = racing._get_json
    d = get(SLEEPER_STATE) or {}
    if str(d.get("season_type") or "") != "regular":
        return None
    wk = d.get("week") or d.get("display_week")
    return int(wk) if isinstance(wk, (int, float)) and 1 <= int(wk) <= 18 else None
