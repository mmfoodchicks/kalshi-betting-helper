"""Provider-independent data ingestion (2026-12-16; research/reports/data_sources.md).

The owner (2026-12-16): "Build a provider-independent data ingestion architecture so Vigil is not permanently
dependent on one provider. Add source attribution and configurable provider selection. Do not bypass access
restrictions or begin any paid subscriptions without my approval."

ESPN's terms bar automated access (Disney Terms of Use 2.B(x), read 2026-12-16), and about 29 production modules
read ESPN directly (the audit, data_sources.md section 2). This module is the seam a migration goes through: a read
is asked for by WHAT it is -- (sport, kind), e.g. ("nba", "scores") -- and answered by the first configured provider
that can, each answer carrying its source and the attribution to show beside it.

  PROVIDERS   every source Vigil reads or may read: its label, its terms status as last read (permitted /
              unclear / restricted / unverified / owner), what that rests on, the attribution line, whether it needs a key.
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

The owner's second note (2026-12-16, "Reduce single-provider dependency") asked for the rest of an ingestion layer;
each piece lives here, around the same fetch():

  SCHEMAS     each kind's ONE internal shape, whatever the provider: rows with typed fields and a key, or a scalar
              in a range. An answer that does not fit is that provider's failure (the next one is asked); a club code
              that is not a franchise refuses the WHOLE answer (a mapping gap would read a club's game as "no game");
              rows repeated by key are kept once and counted (`dupes`).
  identity    canon_team(sport, provider, code) (each provider's club codes into the ones Vigil keys on),
              game_key(sport, date, home, away), player_key(name) (the contest center's name rule, accents folded).
  cache       a kind with `ttl_s` keeps its answer that long, per parameters AND configuration (a changed order, a
              switched-off provider or a new manual entry is a new read); bounded (CACHE_MAX entries).
  last good   a kind with `max_stale_s` keeps its last fresh answer; when no provider answers, that answer is served
              EXPLICITLY stale -- `stale`, `age_s`, `stale_reason` -- never as if fresh, and never past its window.
  validation  a fresh answer is compared with the last good one from ANOTHER provider for the same read; a
              disagreement is carried on the answer (`conflict`) and ledgered, never silently resolved.
  manual      the owner's own entries (import_manual, POST /api/data/import), validated by the same schema, with his
              source, its time and a note; the "owner" provider answers from them, named "Your entry (<source>)".
  controls    VIGIL_SOURCES_OFF / the file's "off" take a provider ("espn") or one provider for one kind
              ("espn:nba.scores").
  restricted  a provider whose terms are "restricted" (ESPN) is NEVER reached as a fallback -- after a provider whose
              terms are not restricted was ASKED and did not answer (one switched off, excluded or without its key
              was not asked: then the restricted one is simply first) -- unless the configuration says so ("allow_restricted_fallback" in the file, or
              VIGIL_SOURCES_RESTRICTED_FALLBACK=1) -- and then the answer says `restricted_fallback` and the ledger
              records it. Every answer carries its provider's `terms`. (The owner: "Do not introduce silent fallback
              to a restricted source.")
"""
import contextlib
import hashlib
import json
import os
import re
import threading
import time
import unicodedata
from collections import OrderedDict

import errlog

PROVIDERS = {
    "espn": {"label": "ESPN (site and core APIs)", "terms": "restricted",
             "terms_note": "Disney Terms of Use (2024-05-24) 2.B(x) bar access by 'robot, spider, script, or other "
                           "automated means', with no personal-use exception (read 2026-12-16). The owner KEPT "
                           "the integration for now (2026-12-16) while he investigates authorized alternatives; no "
                           "new bulk collection, no circumvention", "attribution": "Data: ESPN", "key": None},
    "sleeper": {"label": "Sleeper API", "terms": "unclear",
                "terms_note": "docs.sleeper.com: 'free to use for non-commercial purposes', under ~1,000 calls a "
                              "minute, documents state / players / leagues only. Its Terms of Use were updated "
                              "2026-12-14: section 12 bars automated access 'without the express written consent of "
                              "Sleeper' unless 'other approval given by Sleeper' (read from page summaries, not "
                              "verbatim). The projections and stats endpoints Vigil reads are NOT documented: "
                              "nothing covers them (the owner's question to Sleeper)",
                "attribution": "Data: Sleeper", "key": None},
    "nhle": {"label": "NHL (api-web.nhle.com)", "terms": "unclear",
             "terms_note": "undocumented league feed; nhl.com terms (2025-10-29) allow 'non-commercial, "
                           "informational, personal use' but bar 'unauthorized spidering, scraping, or harvesting' "
                           "and copying content 'into a database'", "attribution": "Data: NHL", "key": None},
    "statsapi": {"label": "MLB Stats API (statsapi.mlb.com)", "terms": "unclear",
                 "terms_note": "MLBAM's notice: 'Only individual, non-commercial, non-bulk use'; MLB.com's full "
                               "terms would not load (HTTP 406)", "attribution": "Data: MLB", "key": None},
    "nflverse": {"label": "nflverse", "terms": "unclear",
                 "terms_note": "FTN charting and participation: CC BY-SA 4.0, credited ('FTN Data via nflverse') -- "
                               "permitted. Play-by-play, stats, schedules, rosters, injuries: the repo is CC BY 4.0 "
                               "but nflreadr says NFL data 'belong to their respective owners, and are governed by "
                               "their terms of use' -- unclear. NGS and PFR sets: derivative of restricted sources",
                 "attribution": "Data: nflverse (CC BY 4.0); FTN Data via nflverse (CC BY-SA 4.0)", "key": None},
    "kalshi": {"label": "Kalshi", "terms": "unverified", "terms_note": "market data Vigil prices against",
               "attribution": "Prices: Kalshi", "key": None},
    "balldontlie": {"label": "BALLDONTLIE", "terms": "permitted",
                    "terms_note": "terms (2026-10-20) section 6: 'any lawful personal or commercial purpose', "
                                  "fantasy and lawful wagering named, caching allowed, no attribution required; "
                                  "FREE tier = teams, players, games at 5 requests a minute; box scores and "
                                  "injuries are ALL-STAR ($9.99/month a league: the owner's approval first)",
                    "attribution": "Data: BALLDONTLIE", "key": "VIGIL_BDL_KEY"},
    # read 2026-12-16 and judged usable; NO adapter yet (each needs the owner's sign-up for a free key)
    "cfbd": {"label": "CollegeFootballData.com", "terms": "permitted",
             "terms_note": "terms (2026-08-12): 'Commercial use is permitted.'; free key, 1,000 calls a month; no "
                           "scraping or excessive polling; no redistribution as a standalone dataset",
             "attribution": "Data: CollegeFootballData.com", "key": "VIGIL_CFBD_KEY"},
    "oddsapi": {"label": "The Odds API", "terms": "permitted",
                "terms_note": "terms (2026-08-31): display and model training permitted, no resale as a data "
                              "product; free plan 500 credits a month; DraftKings listed",
                "attribution": "Odds: The Odds API", "key": "VIGIL_ODDS_KEY"},
    "sportsdataio": {"label": "SportsDataIO Discovery Lab", "terms": "permitted",
                     "terms_note": "'licensed for personal, non-commercial use only'; free = last season, a day "
                                   "late; whether betting research is personal use is unanswered (ask in writing)",
                     "attribution": "Data: SportsDataIO", "key": "VIGIL_SDIO_KEY"},
    "owner": {"label": "the owner's own entry", "terms": "owner",
              "terms_note": "typed or pasted by the owner, with his source and its time",
              "attribution": "Your entry", "key": None},
}

# The defaults reproduce the code as it was: the first provider is the one the existing reader used.
DEFAULT_ORDER = {
    "nfl.current_week": ["espn", "sleeper", "owner"],
    "nba.scores": ["espn", "balldontlie", "owner"],
}

# Each kind's internal shape (whatever the provider), its parameters, how long an answer is kept (ttl_s) and how old
# a last good answer may be when it is served stale (max_stale_s). A kind not listed passes through unchecked,
# uncached and with no last good copy (that is how every kind behaved before 2026-12-16's second note).
SCHEMAS = {
    "nba.scores": {"shape": "rows", "params": ("date",), "sport": "nba",
                   "fields": {"home": "team", "away": "team"}, "key": ("home", "away"),
                   "ttl_s": 600, "max_stale_s": 6 * 3600,
                   "help": "one row a game: the ESPN club codes of the home and away sides, for one ET date"},
    "nfl.current_week": {"shape": "scalar", "params": (), "type": "int", "range": (1, 18),
                         "ttl_s": 600, "max_stale_s": 6 * 3600,
                         "help": "the regular season's current week, 1-18"},
}

FILE_TTL_S = 60
# What the switches reach (Fable's review: "off: espn" read as a site-wide switch). Only the kinds listed here go
# through the seam; every other ESPN read is still made directly by its module (research/reports/data_sources.md
# section 2 lists them), so switching a provider off here does NOT stop those.
SCOPE_NOTE = ("These settings govern only the kinds listed. The other ESPN reads (27 modules name espn.com; "
              "research/reports/data_sources.md section 2) are still made directly by their modules and are not "
              "switched off here.")
FAIL_HOLD_S = 60                 # a read nobody answered is not asked again for a minute (schema kinds only)
CACHE_MAX = 256                  # answers kept a process (cache and last good each): bounded, Render is small
MANUAL_MAX = 500                 # the owner's entries kept in the file, newest first
MANUAL_BYTES = 64_000            # one entry's data, serialized
BDL_BASE = "https://api.balldontlie.io/v1"
SLEEPER_STATE = "https://api.sleeper.app/v1/state/nfl"
# BALLDONTLIE's NBA abbreviations -> ESPN's (the codes the rest of Vigil keys on; nba_pbp.FRANCHISES)
_BDL_TO_ESPN = {"GSW": "GS", "NOP": "NO", "NYK": "NY", "SAS": "SA", "UTA": "UTAH", "WAS": "WSH"}

_ADAPTERS = {}
_health = {}                       # (provider, kind) -> {"ok_ts", "fail_ts", "fail_why"}
_lock = threading.Lock()
_file_cache = [0.0, {}]
_CACHE = OrderedDict()             # (kind, params, config) -> (time kept, Result)
_LKG = OrderedDict()               # (kind, params) -> Result (the last FRESH answer)
_FAILS = OrderedDict()             # cache key -> (time no provider answered, a permitted one was asked)
_manual_cache = [None, None]       # (mtime, entries)
_counts = {}                       # (kind, what) -> n this process ("restricted", "stale", "conflict", "cached")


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
    """Providers switched off by configuration (env and file together): a provider ("espn") or one provider for one
    kind ("espn:nba.scores")."""
    s = {x.strip() for x in (os.environ.get("VIGIL_SOURCES_OFF") or "").split(",") if x.strip()}
    s |= {str(x) for x in (_file_conf().get("off") or [])}
    return s


def _is_off(provider, kind, dead):
    return provider in dead or f"{provider}:{kind}" in dead


def allow_restricted_fallback():
    """True only when the configuration says a restricted provider may answer behind one that is not."""
    env = (os.environ.get("VIGIL_SOURCES_RESTRICTED_FALLBACK") or "").strip().lower()
    return env in ("1", "true", "yes") or _file_conf().get("allow_restricted_fallback") is True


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


def _terms(provider):
    return (PROVIDERS.get(provider) or {}).get("terms")


def _count(kind, what):
    with _lock:
        _counts[(kind, what)] = _counts.get((kind, what), 0) + 1


# ---- identity: one set of codes and keys, whoever answered --------------------------------------------------------
TEAM_MAPS = {("balldontlie", "nba"): _BDL_TO_ESPN}


def _teams(sport):
    """The club codes Vigil keys a sport on (ESPN's, the codes every stored record already uses); None when the sport
    has no table here (then a code is taken as given)."""
    if sport == "nba":
        import nba_pbp
        return nba_pbp.FRANCHISES
    return None


def canon_team(sport, provider, code):
    """A provider's club code in Vigil's codes (upper-cased; mapped where the provider spells it differently)."""
    c = str(code or "").strip().upper()
    return TEAM_MAPS.get((provider, sport), {}).get(c, c)


def game_key(sport, date, home, away):
    """One game, whoever reported it: sport, ET date, away @ home in Vigil's codes."""
    return f"{sport}:{str(date)[:10]}:{away}@{home}"


def player_key(name):
    """A player's name as matched across providers: the contest center's rule (letters and digits, lower case,
    hyphens as spaces, Jr/Sr/II-V dropped), with accents folded first (Jokić == Jokic)."""
    s = unicodedata.normalize("NFKD", str(name or ""))      # the accent becomes a separate mark the next line drops
    s = re.sub(r"[^a-z0-9 ]", "", s.lower().replace("-", " "))
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return " ".join(s.split())


# ---- the schema: one internal shape a kind ------------------------------------------------------------------------
class Malformed(ValueError):
    """An answer that does not fit its kind's schema: that provider's failure."""


def _typed(v, t, sport):
    if t == "team":
        if not isinstance(v, str) or not v.strip():
            return False
        known = _teams(sport)
        return known is None or v in known
    if t == "str":
        return isinstance(v, str) and bool(v.strip())
    if t == "int":
        return isinstance(v, int) and not isinstance(v, bool)
    if t in ("num", "ts"):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return False


def check(kind, data):
    """(data, dupes): `data` fitted to its kind's schema -- rows repeated by key kept once (`dupes` counted), a scalar
    in its range. Raises Malformed naming what does not fit. A kind with no schema passes through unchanged."""
    sc = SCHEMAS.get(kind)
    if sc is None or data is None:
        return data, 0
    if sc["shape"] == "scalar":
        if not _typed(data, sc["type"], sc.get("sport")):
            raise Malformed(f"{kind}: {data!r} is not a{'n' if sc['type'] == 'int' else ''} {sc['type']}")
        lo, hi = sc.get("range") or (None, None)
        if lo is not None and not (lo <= data <= hi):
            raise Malformed(f"{kind}: {data!r} is outside {lo}-{hi}")
        return data, 0
    if not isinstance(data, list):
        raise Malformed(f"{kind}: expected a list of rows, got {type(data).__name__}")
    out, seen, dupes = [], set(), 0
    for i, row in enumerate(data):
        if not isinstance(row, dict):
            raise Malformed(f"{kind}: row {i} is not an object")
        for f, t in sc["fields"].items():
            if not _typed(row.get(f), t, sc.get("sport")):
                raise Malformed(f"{kind}: row {i} field {f}={row.get(f)!r} is not a known {t}")
        k = tuple(row.get(f) for f in sc["key"])
        if k in seen:
            dupes += 1
            continue
        seen.add(k)
        out.append({f: row[f] for f in sc["fields"]})
    return out, dupes


def _params_key(kind, params):
    return (kind, tuple(sorted((str(k), str(v)) for k, v in params.items())))


def _row_keys(kind, data):
    sc = SCHEMAS.get(kind) or {}
    if sc.get("shape") != "rows":
        return None
    return {tuple(r.get(f) for f in sc["key"]) for r in data or []}


def _conflict(kind, fresh, prev):
    """How a fresh answer disagrees with the last good one from another provider, or None."""
    if prev is None or prev["source"] == fresh["source"]:
        return None
    a, b = _row_keys(kind, fresh["data"]), _row_keys(kind, prev["data"])
    if a is not None:
        if a == b:
            return None
        return {"with": prev["source"], "with_ts": prev["ts"],
                "only_here": sorted("@".join(map(str, k[::-1])) for k in a - b)[:10],
                "only_there": sorted("@".join(map(str, k[::-1])) for k in b - a)[:10]}
    if fresh["data"] == prev["data"]:
        return None
    return {"with": prev["source"], "with_ts": prev["ts"], "here": fresh["data"], "there": prev["data"]}


def _keep(store, key, value):
    with _lock:
        store[key] = value
        store.move_to_end(key)
        while len(store) > CACHE_MAX:
            store.popitem(last=False)


def fetch(kind, exclude=(), empty_ok=False, cache=True, stale_ok=True, **params):
    """The first configured provider that answers `kind` with something non-empty (or, with `empty_ok`, anything
    but None -- "no NBA games that day" is an answer) that fits the kind's schema: a Result. When none does, the last
    good answer within the kind's `max_stale_s`, marked stale (`stale_ok`), else NoSource with every provider's
    reason. A kind with `ttl_s` keeps a fresh answer that long (`cache`)."""
    sc = SCHEMAS.get(kind) or {}
    now = time.time()
    dead = off()
    o = order(kind)
    pk = _params_key(kind, params)
    ck = (pk, tuple(o), tuple(sorted(dead)), tuple(sorted(exclude)), allow_restricted_fallback(),
          tuple(id(_ADAPTERS.get((p, kind))) for p in o), _manual_sig())
    ttl = sc.get("ttl_s") or 0
    if cache and ttl:
        with _lock:
            hit = _CACHE.get(ck)
        if hit is not None and now - hit[0] < ttl:
            _count(kind, "cached")
            return Result(hit[1], cached=True)
    tried = []
    held = _FAILS.get(ck) if sc else None
    holding = held is not None and now - held[0] < FAIL_HOLD_S
    behind_unrestricted = False
    if holding:
        o, tried = [], [("all", f"no provider answered {int(now - held[0])} s ago (held {FAIL_HOLD_S} s)")]
        # what the asking call found stands for the whole hold (Fable: a held ask skipped the loop, so a restricted
        # provider's last good copy slipped through on the second ask)
        behind_unrestricted = held[1]
    skipped_ahead = []                 # permitted providers ahead that were never asked (switched off, no key)
    for p in o:
        terms = _terms(p)
        if p in exclude:
            tried.append((p, "excluded by the caller"))
        elif _is_off(p, kind, dead):
            tried.append((p, "switched off by configuration"))
            if terms not in ("restricted", "owner"):
                skipped_ahead.append(p)
        elif terms == "restricted" and behind_unrestricted and not allow_restricted_fallback():
            tried.append((p, "restricted source: not used as a fallback unless the configuration allows it"))
        elif p != "owner" and _ADAPTERS.get((p, kind)) is None:
            tried.append((p, "no adapter for this kind"))
        elif PROVIDERS[p].get("key") and not _key(p):
            tried.append((p, f"no API key ({PROVIDERS[p]['key']})"))
            if terms not in ("restricted", "owner"):
                skipped_ahead.append(p)
        else:
            res = _ask(p, kind, params, empty_ok, tried)
            if res is None and terms != "restricted" and p != "owner":
                behind_unrestricted = True          # a permitted provider was asked and did not answer
            if res is not None:
                res["tried"] = tried
                if terms == "restricted" and skipped_ahead and not behind_unrestricted:
                    # not a fallback (nobody ahead was asked), but the configuration put a permitted source ahead
                    # of it: a missing key or a switch made ESPN first -- said on the answer and in the ledger
                    res["restricted_first_because"] = list(skipped_ahead)
                    errlog.note("SOURCES-restricted-first", msg=f"{kind} answered by {p}: the permitted "
                                f"provider(s) ahead of it were not asked ({', '.join(skipped_ahead)})")
                if terms == "restricted" and behind_unrestricted:
                    res["restricted_fallback"] = True
                    _count(kind, "restricted_fallback")
                    errlog.note("SOURCES-restricted-fallback", msg=f"{kind} answered by {p} behind "
                                f"{[q for q, _w in tried]} (allowed by the configuration)")
                if sc:
                    prev = _LKG.get(pk)
                    win = sc.get("max_stale_s") or 0
                    if prev is not None and win and now - prev["ts"] > win:
                        prev = None    # an answer older than the window is history, not a record to contradict
                    conf = _conflict(kind, res, prev)
                    if conf:
                        res["conflict"] = conf
                        _count(kind, "conflict")
                        errlog.note("SOURCES-conflict", msg=f"{kind} {dict(params)}: {p} disagrees with "
                                    f"{conf['with']}: {json.dumps(conf, default=str)[:300]}")
                    if sc.get("max_stale_s"):
                        _keep(_LKG, pk, Result(res))
                    if cache and ttl:
                        _keep(_CACHE, ck, (now, Result(res)))
                return res
    if sc and not holding:
        _keep(_FAILS, ck, (now, behind_unrestricted))  # only a read that ASKED stamps the hold (Fable: re-stamping
        #                                                kept it forever), with what it found
    prev = _LKG.get(pk) if stale_ok else None
    if prev is not None and (_is_off(prev["source"], kind, dead) or prev["source"] in exclude):
        prev = None                    # a last good answer from a provider switched off or excluded is not served
    if (prev is not None and _terms(prev["source"]) == "restricted" and behind_unrestricted
            and not allow_restricted_fallback()):
        prev = None                    # nor a restricted one's behind a permitted provider that failed (Opus's review:
        #                                the stale path served ESPN's copy where the rule would not ask ESPN)
    if prev is not None and prev["source"] == "owner":
        eid = (prev.get("owner_entry") or {}).get("id")
        if not any(e.get("id") == eid for e in manual_entries(kind)):
            prev = None                # removed in ANOTHER worker: the shared file is the truth, not this process
    win = sc.get("max_stale_s") or 0
    if prev is not None and win and now - prev["ts"] <= win:
        _count(kind, "stale")
        why = str(NoSource(kind, tried))
        errlog.note("SOURCES-stale", msg=f"{kind} {dict(params)} served from {prev['source']}'s last good answer, "
                    f"{int(now - prev['ts'])} s old: {why}"[:400])
        return Result(prev, tried=tried, stale=True, age_s=round(now - prev["ts"], 1), max_stale_s=win,
                      stale_reason=why, conflict=None)
    raise NoSource(kind, tried)


def _ask(p, kind, params, empty_ok, tried):
    """One provider's answer as a Result (schema-checked), or None with the reason appended to `tried`."""
    extra = {}
    try:
        if p == "owner":
            e = manual_lookup(kind, params)
            data = None if e is None else e["data"]
            if e is not None:
                extra = {"owner_entry": {k: e.get(k) for k in ("id", "source", "source_ts", "entered_ts", "note")}}
        else:
            data = _ADAPTERS[(p, kind)](**params)
    except Exception as e:                      # one provider failing is a reason, never a crash
        _mark(p, kind, False, f"{type(e).__name__}: {e}"[:200])
        tried.append((p, f"failed ({type(e).__name__})"))
        return None
    if data is None or (not empty_ok and hasattr(data, "__len__") and len(data) == 0):
        tried.append((p, "answered nothing"))
        return None
    try:
        data, dupes = check(kind, data)
    except Malformed as e:
        _mark(p, kind, False, str(e)[:200])
        tried.append((p, f"answered data that does not fit the schema ({str(e)[:120]})"))
        return None
    _mark(p, kind, True)
    att = attribution(p)
    if p == "owner" and extra:
        att = f"Your entry ({extra['owner_entry']['source']})"
    res = Result(data=data, source=p, attribution=att, terms=_terms(p), ts=time.time(), **extra)
    if dupes:
        res["dupes"] = dupes
    return res


def _mark(provider, kind, ok, why=None):
    with _lock:
        h = _health.setdefault((provider, kind), {})
        if ok:
            h["ok_ts"] = time.time()
        else:
            h["fail_ts"], h["fail_why"] = time.time(), why


def _reset():
    """Forget every kept answer (tests; a configuration change needs nothing: it is part of the cache key)."""
    with _lock:
        _CACHE.clear()
        _LKG.clear()
        _FAILS.clear()
        _counts.clear()
        _manual_cache[0] = _manual_cache[1] = None


# ---- the owner's own entries --------------------------------------------------------------------------------------
def manual_path():
    """data_sources_manual.json beside the ledger database (VIGIL_SOURCES_MANUAL_PATH overrides)."""
    explicit = os.environ.get("VIGIL_SOURCES_MANUAL_PATH")
    if explicit:
        return explicit
    import store
    return os.path.join(os.path.dirname(os.path.abspath(store.DB_PATH)), "data_sources_manual.json")


def _manual_sig():
    try:
        st = os.stat(manual_path())
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def manual_entries(kind=None):
    """The owner's entries, newest first (a kind's only, when given)."""
    sig = _manual_sig()
    if sig is None:
        rows = []
    elif _manual_cache[0] == sig:
        rows = _manual_cache[1]
    else:
        try:
            with open(manual_path(), encoding="utf-8") as fh:
                rows = json.load(fh) or []
            if not isinstance(rows, list):
                rows = []
        except (OSError, ValueError) as e:
            errlog.note("SOURCES-manual-read", e, path=manual_path())
            rows = []
        _manual_cache[0], _manual_cache[1] = sig, rows
    return [r for r in rows if kind is None or r.get("kind") == kind]


def manual_lookup(kind, params):
    want = dict(_params_key(kind, params)[1])
    for r in manual_entries(kind):
        if dict(_params_key(kind, r.get("params") or {})[1]) == want:
            return r
    return None


def _clean_params(kind, params):
    names = SCHEMAS[kind]["params"]
    params = params or {}
    if not isinstance(params, dict) or set(params) != set(names):
        raise ValueError(f"{kind} takes exactly these parameters: {list(names) or 'none'}")
    out = {}
    for k in names:
        v = str(params[k]).strip()
        if k == "date":
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                raise ValueError("date: YYYY-MM-DD (the Eastern date of the games)")
        elif len(v) > 40:
            raise ValueError(f"{k}: 40 characters at most")
        out[k] = v
    return out


def import_manual(kind, data, source, params=None, source_ts=None, note="", now=None):
    """Keep one of the owner's entries for `kind` (validated by the kind's schema exactly as a provider's answer
    is): his `source` (where he read it), its time, a note. Returns the entry; raises ValueError naming what is
    wrong. A newer entry for the same read wins; the file keeps the newest MANUAL_MAX."""
    now = time.time() if now is None else now
    if not isinstance(kind, str) or kind not in SCHEMAS:
        raise ValueError(f"unknown kind {str(kind)[:40]!r}: one of {sorted(SCHEMAS)}")
    params = _clean_params(kind, params)
    try:
        data, dupes = check(kind, data)
    except Malformed as e:
        raise ValueError(str(e))
    if data is None or (isinstance(data, list) and not data and SCHEMAS[kind]["shape"] != "rows"):
        raise ValueError("no data")
    if len(json.dumps(data)) > MANUAL_BYTES:
        raise ValueError(f"data: {MANUAL_BYTES} bytes at most")
    source = str(source or "").strip()
    if not source or len(source) > 120:
        raise ValueError("source: where you read it (1-120 characters), e.g. 'NBA.com box score'")
    if source_ts is not None:
        if isinstance(source_ts, bool) or not isinstance(source_ts, (int, float)):
            raise ValueError("source_ts: an epoch time, or none")
        if not (now - 2 * 365 * 86400 <= source_ts <= now + 3600):
            raise ValueError("source_ts: within the last two years and not in the future")
    note = str(note or "").strip()
    if len(note) > 300:
        raise ValueError("note: 300 characters at most")
    entry = {"kind": kind, "params": params, "data": data, "dupes": dupes, "source": source,
             "source_ts": source_ts, "note": note, "entered_ts": now}
    entry["id"] = hashlib.sha1(json.dumps(entry, sort_keys=True, default=str).encode()).hexdigest()[:12]
    _manual_write(lambda rows: [entry] + rows)
    return entry


def delete_manual(entry_id):
    """Remove one of the owner's entries by id; True when it was there."""
    hit = []

    def f(rows):
        keep = [r for r in rows if r.get("id") != entry_id]
        hit.append(len(keep) != len(rows))
        return keep
    _manual_write(f)
    return bool(hit and hit[0])


@contextlib.contextmanager
def _file_lock(path):
    """An OS lock across the web workers on Linux (fcntl); elsewhere the process lock alone (the PC never writes)."""
    try:
        import fcntl
    except ImportError:
        yield
        return
    with open(path + ".lock", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _manual_write(change):
    path = manual_path()
    with _lock, _file_lock(path):
        _manual_cache[0] = _manual_cache[1] = None      # read the file as it is now, not this worker's copy
        rows = manual_entries()
        rows = change(list(rows))[:MANUAL_MAX]
        tmp = f"{path}.tmp{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
        os.replace(tmp, path)
        _manual_cache[0] = _manual_cache[1] = None
        _CACHE.clear()                 # a kept answer must not hide the entry just made (the key holds the file too)
        _FAILS.clear()
        for k in [k for k, v in _LKG.items() if v.get("source") == "owner"]:
            del _LKG[k]                # a removed entry is never served again as a stale last good answer


def status():
    """Every kind with its order, schema and windows, and every provider with its terms and (this process's) last
    result; the owner's entries (newest 50); the switches."""
    kinds = sorted(set(DEFAULT_ORDER) | {k for _p, k in _ADAPTERS} | set(SCHEMAS))
    dead = off()
    rows = []
    for k in kinds:
        sc = SCHEMAS.get(k) or {}
        provs = []
        o = order(k)
        behind = False
        for p in o:
            terms = PROVIDERS[p]["terms"]
            provs.append({"provider": p, "adapter": (p, k) in _ADAPTERS or (p == "owner" and k in SCHEMAS),
                          "off": _is_off(p, k, dead), "key_needed": PROVIDERS[p].get("key"),
                          "key_present": bool(_key(p)) if PROVIDERS[p].get("key") else None,
                          "terms": terms,
                          # fetch's rule: not asked once a permitted provider AHEAD of it was asked and did
                          # not answer (skipped ones -- off, no key -- do not count: then it is simply first)
                          "blocked_as_fallback": bool(terms == "restricted" and behind
                                                      and not allow_restricted_fallback()),
                          **(_health.get((p, k)) or {})})
            if (terms not in ("restricted", "owner") and not _is_off(p, k, dead) and (p, k) in _ADAPTERS
                    and not (PROVIDERS[p].get("key") and not _key(p))):
                behind = True              # only a provider fetch would actually ASK puts a restricted one behind it
        rows.append({"kind": k, "order": o, "default": DEFAULT_ORDER.get(k, []), "providers": provs,
                     "schema": sc.get("help"), "params": list(sc.get("params") or ()),
                     "ttl_s": sc.get("ttl_s"), "max_stale_s": sc.get("max_stale_s"),
                     "counts": {w: n for (kk, w), n in _counts.items() if kk == k},
                     "manual": len(manual_entries(k)) if k in SCHEMAS else 0})
    return {"scope": SCOPE_NOTE, "providers": PROVIDERS, "kinds": rows, "off": sorted(dead),
            "allow_restricted_fallback": allow_restricted_fallback(),
            "manual": manual_entries()[:50], "manual_path_set": bool(os.environ.get("VIGIL_SOURCES_MANUAL_PATH"))}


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
    import nba_pbp
    out = []
    for g in (d or {}).get("data") or []:
        h = canon_team("nba", "balldontlie", (g.get("home_team") or {}).get("abbreviation"))
        a = canon_team("nba", "balldontlie", (g.get("visitor_team") or {}).get("abbreviation"))
        status = str(g.get("status") or "").lower()
        if not (h and a) or "postpon" in status or "cancel" in status:
            continue
        if h not in nba_pbp.FRANCHISES and a not in nba_pbp.FRANCHISES:
            continue           # an exhibition (All-Star) game, as ESPN's franchise filter drops it; ONE unknown side
        out.append({"home": h, "away": a})     # stays, so the schema refuses a mapping gap instead of hiding it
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
