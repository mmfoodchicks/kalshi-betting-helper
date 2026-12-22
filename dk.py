"""DraftKings slate loader — salaries and contest metadata straight from DK's
public endpoints, so the DFS builder never needs a hand-pasted CSV.

Everything here is the same public, unauthenticated data the DK lobby serves to
a logged-out browser: which slates exist, each slate's player pool with salaries
and roster positions, and the posted contests (entry fee, field size, prize
pool). No login, no scraping of a member area.

Two endpoints do the work:
  lobby/getcontests?sport=X                  -> draft groups + contests for a sport
  draftgroups/v1/draftgroups/{id}/draftables -> the player pool with salaries

What we take from DK, and what we deliberately don't:
  * SALARIES / roster slots / the bout-or-game key — only DK has these, and the
    optimizer can't run without them. This is the reason the module exists.
  * Contest metadata — entry fee, field size, prize pool and top prize, so the
    contest simulator's parameters match the contest you're actually entering
    instead of being typed in by hand.
  * Player status (IL / OUT / DTD) — used ONLY to flag and optionally drop
    unavailable players, never to rate them.
  * NOT their AvgPointsPerGame as a projection. It's a lagging season average;
    our own simulators project every player and are strictly better. It rides
    along in the CSV only because the DK format has the column.
"""

import csv
import re
import io
import time
import urllib.error

import errlog
import racing

_LOBBY = "https://www.draftkings.com/lobby/getcontests?sport={sport}"
_DRAFTABLES = "https://api.draftkings.com/draftgroups/v1/draftgroups/{dg}/draftables?format=json"

# Our sport keys -> DK's lobby sport codes. Read off the live lobby: F1 is
# "F1" (SportId 27), and a code the lobby does not know ("MOTOR", the first
# guess) is not an error -- DK answers with EVERY sport it has open, 45 draft
# groups on 2026-09-06, and the picker took the soonest one: a DP World Tour
# golf showdown, served as the Italian GP's player pool ("I don't even know
# who those guys are"). slates() now also keeps only groups whose own Sport
# label is the one asked for, so a lobby that ignores the filter can never
# hand another sport's pool to a builder.
SPORTS = {
    "ufc": "MMA", "mlb": "MLB", "nfl": "NFL", "nba": "NBA", "nhl": "NHL",
    "golf": "GOLF", "nascar": "NAS", "f1": "F1", "soccer": "SOC", "lol": "LOL",
}
_AVG_PPG_ATTR = 408          # DK's "AvgPointsPerGame" stat id (MLB and most)
_AVG_PPG_ATTR_NFL = 90       # ...NFL files it under 90 (read off the live
                             # week-1 draftables: [(90, '8.6'), (-2, '22nd')])
# DK lobby ContestTypeIds, read off the live NFL lobby (Sep 2026): Classic is
# the full-slate game the optimizer is built for; Showdown (96) is a one-game
# captain format; Sit & Go (145) is a rebranded Classic; 158/159 are "Madden
# Stream" contests -- a VIDEO-GAME simulation, with fake "SF @ NE" games and
# real player names, that the picker chose over week 1 because it started
# "tonight". Never a real slate for any sport.
_CLASSIC_TYPES = {"nfl": {21}, "nba": {70}}
_NEVER_TYPES = {158, 159}
# The formats a builder here can make a lineup for, where the sport's ids are
# known: an ALLOWLIST, because the lobby keeps inventing formats and a
# blocklist only learns about each one after it has been served. The week-6
# NFL lobby (2026-10-16) carried, beside Classic (21) and Showdown (96):
# Snake (189, UNTAGGED -- listed exactly like the 10-game main slate, same
# kickoff, same game count), Single Stat "(Touchdowns)" (353), Tiers (51,
# tagged only "(Afternoon Only)"), Snake Showdown (192, tagged "(BUF @ LV)"
# like any showdown), In-Game 2H / 4Q showdowns (108 / 110: half a game, not
# the game the projections are for) and Best Ball (145, "Sit + Go"). Every one
# would have built a salary-cap lineup for a contest that takes none.
# NBA (the lobby's own GameTypes list, 2026-12-02): Classic 70 ("Create an 8-player lineup ... Includes Late
# Swap.") and Showdown Captain Mode 81 take a salary-cap lineup of whole games; the same lobby carried Tiers (73),
# Single Stat - Points (343), In-Game Showdown (H2) (112: the second half only), Snake (188) and Snake Showdown
# (193), none of which nba_dfs can build for. Snake (188) came UNTAGGED beside the 9-game main slate, exactly as
# the NFL's did.
_LINEUP_TYPES = {"nfl": {21, 96}, "nba": {70, 81}}
# For sports whose ids are not pinned yet: a draft group whose contests are ALL
# one of these formats (read off the contest names, which say it plainly:
# "NFL Snake $10,600 3-Player", "NFL Single Stat ... (Touchdowns)", "NFL In-Game
# ... (2H DAL @ GB)", "NFL Best Ball ...") is not a salary-cap slate.
_NEVER_NAMES = ("snake", "tiers", "single stat", "in-game", "best ball", "pick'em", "pick 'em", "madden")
# Draft-group tags for DK formats that are not salary-cap lineups at all --
# snake drafts, Tiers, Total Yards, best ball, pick'em -- read off the live
# NFL lobby ("(NE @ SEA Snake)", "(NE @ SEA Total Yards)"). A builder fed one
# would optimize a roster shape the contest does not have.
_NEVER_TAGS = ("madden", "snake", "tiers", "total yards", "best ball", "pick'em", "pick 'em")
_OPP_PITCHER_ATTR = 112      # MLB: opposing starter + handedness
_OPENER_ATTR = 135           # MLB: "PO" badge -- listed pitcher is an OPENER
_BULK_ATTR = 136             # MLB: "PLR" badge -- the probable long reliever
# DK's statuses meaning "will not play". Baseball writes IL; football writes IR
# (and OUT, PUP, NFI, SUS): with only the baseball words here, the week-6 NFL
# main slate (2026-10-16) kept 65 injured-reserve players "available" -- A.J.
# Brown at $6,100 among them -- and only Sleeper's roster stood between them and
# a lineup. Questionable and Doubtful are NOT here: DK has not ruled them out,
# and the builders decide (the CSV's Status column carries them).
_UNAVAILABLE = {"IL", "IR", "OUT", "O", "PUP", "NFI", "NA", "SUSP", "SUS"}


# What a failed DraftKings read was, for the relay and for the routes' wording (2026-12-04). Every failure used
# to be a "refusal": dk_relay.want ran on ANY exception, so a 404 for a closed contest or a timeout was reported
# by /api/dfs/contest as "DraftKings refused this server's request ... (it did not say the contest is closed)" --
# when it had said exactly that -- and the PC re-fetched the url every 5 minutes for 48 hours.
#   "refused"    HTTP 403, 429 or 451: DraftKings will not serve THIS address (2026-11-28 on, 403 on every draftables
#                read) or is rate-limiting it. The only failure the PC can fix by reading from its own address, so
#                the only one that records a want.
#   "answered"   any other 4xx: DraftKings' own answer (no such contest, a closed one, a bad id). It stands: no
#                want, and no relayed copy -- a copy from the last half hour would bring a closed contest back.
#   "unanswered" a timeout, a dropped connection, a 5xx, an unreadable body: DraftKings said nothing. No want
#                (one slow answer is not a reason to relay a url for two days), but a relayed copy that already
#                arrived inside dk_relay.MAX_AGE_S is served: it is the same copy a refusal would get, never older,
#                and it beats an error for a read that is not DraftKings' answer.
_FAILURES_MAX = 64          # urls remembered (oldest out): numeric ids that never repeat must not grow a cache
_last_failure = {}            # {url: (ts, kind, why)}, this process only, beside its own read cache


def read_failure_kind(e):
    if isinstance(e, urllib.error.HTTPError):
        # 451 (unavailable for legal reasons) is a refusal of THIS address too -- a geo-block the PC, in the
        # owner's own state, can read past; a 401 is not (the PC holds no DraftKings login either)
        if e.code in (403, 429, 451):
            return "refused"
        if 400 <= e.code < 500:
            return "answered"
    return "unanswered"


def _note_failure(url, kind, e):
    _last_failure.pop(url, None)
    _last_failure[url] = (time.time(), kind, f"{type(e).__name__}: {e}"[:160])
    while len(_last_failure) > _FAILURES_MAX:
        _last_failure.pop(next(iter(_last_failure)))


def last_failure(url, window_s=900, now=None):
    """{"kind", "why", "ts"} for `url`'s last read when it FAILED inside `window_s` (a read that answered since
    clears it), else None. The routes say what happened: a refusal, DraftKings' own no, or no answer at all."""
    hit = _last_failure.get(url)
    now = time.time() if now is None else now
    if not hit or now - hit[0] > window_s:
        return None
    return {"ts": hit[0], "kind": hit[1], "why": hit[2]}


def _get(url, timeout=25, meta=None):
    """DraftKings' JSON. A REFUSED read (HTTP 403/429, read_failure_kind) of an api.draftkings.com url the relay
    allows (draftables, contest detail) falls back to the copy the PC relayed (dk_relay: DraftKings refused the
    server's address from 2026-11-28 while it answered the PC) and asks the PC for a fresh one; an unanswered
    read (timeout, 5xx) takes a copy already here but asks for none; DraftKings' own answer (404, 400) stands.
    With no copy the error stands.

    `meta` (a dict) is told where the answer came from: {"source": "draftkings", "age_s": 0.0} for a direct
    read, {"source": "pc-relay", "age_s": seconds since that copy reached this server} for a relayed one --
    a reader that dates what it keeps (dfs_field_capture's frozen rows) must date a relayed copy by its
    arrival, never by the moment it was read back off the disk."""
    try:
        d = racing._get_json(url, timeout=timeout)
        _last_failure.pop(url, None)
        if meta is not None:
            meta.update(source="draftkings", age_s=0.0)
        return d
    except Exception as e:
        import dk_relay
        kind = read_failure_kind(e)
        _note_failure(url, kind, e)
        if kind == "answered" or not (dk_relay.enabled() and dk_relay.allowed(url)):
            raise
        try:
            if kind == "refused":
                dk_relay.want(url)
            got, aged = dk_relay.get_aged(url)
        except OSError as e2:
            errlog.note("DK-relay", e2, path=url[-60:])
            got, aged = None, None
        if got is None:
            if kind == "refused":
                errlog.note("DK-refused", e, path=url[-60:])
            raise
        if meta is not None:
            meta.update(source="pc-relay", age_s=float(aged))
        return got


# A single-game slate's teams, off DraftKings' own contest names ("NFL
# Showdown $1.25M Thursday Night Showdown [$300K to 1st] (NE @ CHI)"). The
# slate list used to say only "1 game": on 2026-10-22 the 14-game Thu-Mon
# classic sorted above the Thursday showdown at the same 8:15 PM ET start,
# was the tab's default, and the owner's Build meant for NE @ CHI queued it.
_MATCHUP = re.compile(r"\(([A-Z]{2,4}) (?:@|vs\.?) ([A-Z]{2,4})\)")


def slates(sport):
    """[{draft_group_id, starts, games, sport}] for a sport, soonest first.
    Empty when DK has nothing posted (offseason / no slate today)."""
    code = SPORTS.get((sport or "").lower())
    if not code:
        return []

    def build():
        try:
            d = _get(_LOBBY.format(sport=code))
        except Exception as e:
            errlog.note("DK-lobby-fetch", e, path=f"slates:{sport}")
            return None
        out = []
        allowed = _LINEUP_TYPES.get((sport or "").lower())
        names, matchup = {}, {}
        for c in d.get("Contests") or []:
            names.setdefault(c.get("dg"), []).append((c.get("n") or "").lower())
            m = _MATCHUP.search(c.get("n") or "")
            if m and c.get("dg") not in matchup:
                matchup[c.get("dg")] = f"{m.group(1)} @ {m.group(2)}"
        for g in d.get("DraftGroups") or []:
            dg = g.get("DraftGroupId")
            if not dg:
                continue
            label = (g.get("Sport") or "").strip().upper()
            if label and label != code:
                continue                      # another sport's group (see SPORTS)
            tag = (g.get("ContestStartTimeSuffix") or "").strip() or None
            ctype = g.get("ContestTypeId")
            if ctype in _NEVER_TYPES or any(k in (tag or "").lower() for k in _NEVER_TAGS):
                continue
            if allowed is not None and ctype not in allowed:
                continue                      # a format no builder here makes (see _LINEUP_TYPES)
            nm = names.get(dg) or []
            if nm and all(any(k in n for k in _NEVER_NAMES) for n in nm):
                continue                      # every contest on it is a non-lineup format
            out.append({"draft_group_id": dg, "sport": sport,
                        "starts": g.get("StartDateEst"),
                        "games": g.get("GameCount"),
                        "contest_type": ctype,
                        "tag": tag,
                        "matchup": matchup.get(dg) if g.get("GameCount") == 1 else None})
        out.sort(key=lambda s: (str(s["starts"] or ""), -(s["games"] or 0)))
        if not out:
            # A throttled or mangled lobby response parses to an EMPTY list,
            # and an empty list is a cacheable "success" -- which pinned "DK
            # has nothing posted" for 15 minutes over a one-request blink.
            # In August, mid-slate, that is never the truth; treat empty as a
            # failed fetch so the next call retries.
            errlog.note("DK-lobby-empty",
                        msg=f"{sport}: lobby answered with no draft groups")
            return None
        try:
            # while DraftKings refuses this server's pool reads, ask the PC for the soonest slates' pools
            # before anything here reads them (dk_relay.prewant: nothing without a standing refusal, or on the PC)
            import dk_relay
            dk_relay.prewant([_DRAFTABLES.format(dg=s["draft_group_id"]) for s in out
                              if isinstance(s["draft_group_id"], int)])
        except Exception as e:
            errlog.note("DK-relay-prewant", e, path=f"slates:{sport}")
        return out
    return _lobby_cached(("dk_slates", sport), 900, build) or []


# racing._cached keeps a None for the full TTL like any answer, so the "next call retries" the comments above
# promise never happened: one failed or empty lobby read hid every slate for 10-15 minutes. A failed read --
# the lobby, a pool, a contest, a shape -- is kept this long, so a copy the PC relays (dk_relay, within its
# 5-minute pass) is read a minute later, not ten.
_LOBBY_RETRY_S = 60


def _lobby_cached(key, ttl, build):
    val = racing._cached(key, ttl, build)
    if val is None:
        hit = racing._form_cache.get(key)
        if hit and hit[1] is None:
            racing._form_cache[key] = (hit[0], None, min(ttl, _LOBBY_RETRY_S))
    return val


# Two Sunday main slates start seven days apart; any two untagged main-size
# slates closer than this belong to the same week.
_MAIN_WEEK_S = 3 * 86400
# The fewest games a main slate has. It was ten: 2026's Thanksgiving week has
# NINE Sunday-afternoon games, so its Millionaire slate would not have counted
# and the nearest-week rule would have handed that Saturday to week 13's slate
# (the Fable review, 2026-10-28). Every smaller classic slate DraftKings posts
# carries a tag (Early Only, Afternoon Only, Turbo).
_MAIN_MIN_GAMES = 8


def main_slate(slates, now=None):
    """The NFL Sunday main slate among `slates` (slates() rows), or None: an
    untagged classic slate of _MAIN_MIN_GAMES-plus games (the Early Only /
    Afternoon Only / Sun-Mon / Thu-Mon slates carry tags) starting from four
    hours ago to eight days ahead -- the NEAREST week's, and of that week's
    the most games.

    The most games used to win outright, across weeks. DraftKings posts next
    Sunday's main slate days early, and from 2026-10-24 week 8's (11 games)
    outranked week 7's (10): the PC's Saturday-night window and the tab's
    "built automatically" entry both took next Sunday's, week 7's Millionaire
    board was never rebuilt, and the owner's Build queued week 8's slate. The
    PC (pc_worker._main_slate) and the tab (app._tourney_auto) both read this
    one rule."""
    import time
    import nfl_dfs
    now = time.time() if now is None else now
    rows = []
    for sl in slates or []:
        if sl.get("contest_type") != 21 or (sl.get("games") or 0) < _MAIN_MIN_GAMES or sl.get("tag"):
            continue
        # Epoch on both sides: the lobby string is EASTERN (nfl_dfs.iso_ts)
        st = nfl_dfs.iso_ts(sl.get("starts"))
        if st is None or not (now - 4 * 3600 <= st <= now + 8 * 86400):
            continue
        rows.append((st, sl))
    if not rows:
        return None
    first = min(st for st, _sl in rows)
    week = [(st, sl) for st, sl in rows if st < first + _MAIN_WEEK_S]
    return max(week, key=lambda r: ((r[1].get("games") or 0), -r[0]))[1]


def contests(sport, draft_group_id=None):
    """Posted contests, richest first: [{name, entry_fee, entries, max_entries,
    prize_pool, first_prize, draft_group_id}]. Lets the contest simulator use the
    real field size and payout instead of hand-typed numbers."""
    code = SPORTS.get((sport or "").lower())
    if not code:
        return []

    def build():
        try:
            d = _get(_LOBBY.format(sport=code))
        except Exception as e:
            errlog.note("DK-lobby-fetch", e, path=f"contests:{sport}")
            return None
        out = []
        for c in d.get("Contests") or []:
            try:
                out.append({
                    "name": c.get("n"), "draft_group_id": c.get("dg"),
                    "entry_fee": float(c.get("a") or 0),
                    "entries": int(c.get("m") or 0),          # max field size
                    "entered": int(c.get("nt") or 0),
                    "prize_pool": float(c.get("po") or 0),
                    "max_entries_per_user": c.get("mec"),
                    "id": c.get("id")})
            except (TypeError, ValueError):
                continue
        if not out:
            # The same blink slates() refuses to cache: an empty contest list cached for ten minutes gave
            # every slate n_contests 0, and the tab's slate picker -- which lists only slates with contests --
            # read "no DraftKings slate posted for NFL" while DraftKings showed the Sunday slate (2026-11-28).
            # A posted slate always carries contests; treat none as a failed fetch so the next call retries.
            errlog.note("DK-contests-empty", msg=f"{sport}: lobby answered with no contests")
            return None
        out.sort(key=lambda x: -(x["prize_pool"] or 0))
        return out
    rows = _lobby_cached(("dk_contests", sport), 600, build) or []
    if draft_group_id:
        rows = [r for r in rows if str(r.get("draft_group_id")) == str(draft_group_id)]
    return rows


_CONTEST = "https://api.draftkings.com/contests/v1/contests/{cid}?format=json"


def contest_detail(contest_id):
    """One contest from DK's contest endpoint: the payout table the lobby row
    lacks (first prize, places paid, every tier), the field cap, the fee, the
    start time and the draft group. This is what lets the contest picker fill
    the builder's entries / entry $ / 1st $ / pool $ from the contest you are
    actually entering, instead of numbers typed from memory. None when DK has
    no such contest."""
    try:
        cid = int(contest_id)
    except (TypeError, ValueError):
        return None

    def build():
        try:
            d = _get(_CONTEST.format(cid=cid))
        except Exception as e:
            errlog.note("DK-contest", e, path=str(cid))
            return None
        c = (d or {}).get("contestDetail") or d or {}
        if not c.get("name"):
            return None
        tiers, first, paid = [], 0.0, 0
        for t in c.get("payoutSummary") or []:
            try:
                lo, hi = int(t.get("minPosition") or 0), int(t.get("maxPosition") or 0)
            except (TypeError, ValueError):
                continue
            val = 0.0
            for pd in t.get("payoutDescriptions") or []:
                try:
                    val = max(val, float(pd.get("value") or 0))
                except (TypeError, ValueError):
                    pass
            if not lo or not hi:
                continue
            tiers.append({"from": lo, "to": hi, "prize": val})
            if val > 0:
                paid = max(paid, hi)
                if lo == 1:
                    first = max(first, val)

        def _num(k, cast=float):
            try:
                return cast(c.get(k) or 0)
            except (TypeError, ValueError):
                return cast(0)
        fee, pool = _num("entryFee"), _num("totalPayouts")
        mx, entered = _num("maximumEntries", int), _num("entries", int)
        # A double-up pays about half the field a little under twice the fee;
        # a GPP pays a top-heavy table. The contest sim runs a different
        # payout curve for each, so the picker has to say which this is.
        kind = ("double_up" if mx and paid / mx >= 0.4 and fee and first <= 2.5 * fee
                else "gpp")
        # The ladder must account for the whole pool. On the 27 contests the
        # S6 capture pinned it does so EXACTLY; a mismatch means DK changed the
        # shape, a tier was dropped, or the pool is not what the lobby said,
        # and every payout column downstream would be wrong by the gap.
        try:
            ladder = sum((int(t["to"]) - int(t["from"]) + 1) * float(t["prize"]) for t in tiers)
            if pool > 0 and abs(ladder - pool) > 0.01 * pool:
                errlog.note("DK-payout-sum", msg=f"ladder sums to {ladder:,.0f} against a "
                            f"{pool:,.0f} pool ({len(tiers)} tiers)", path=str(cid))
        except (TypeError, ValueError, KeyError) as e:
            errlog.note("DK-payout-sum", e, path=str(cid))
        return {"id": cid, "name": c.get("name"), "sport": c.get("sport"),
                "draft_group_id": c.get("draftGroupId"),
                "entry_fee": fee, "prize_pool": pool, "first_prize": first,
                "places_paid": paid, "max_entries": mx, "entered": entered,
                "max_entries_per_user": c.get("maximumEntriesPerUser"),
                "starts": c.get("contestStartTime"), "state": c.get("contestState"),
                "game_type_id": c.get("gameTypeId"), "kind": kind,
                # every tier: a cap of 60 used to truncate deeper ladders
                # silently, and payout_grid would have priced the schedule
                # short with nothing saying so
                "payouts": tiers}
    return _lobby_cached(("dk_contest", cid), 600, build)


# Sports where DK sells Showdown (one game, a 1.5x captain plus flex) as a
# product distinct from the default lineup. F1, NASCAR and LoL are captain
# formats by default, so a captain row there is the normal slate, not a
# Showdown; UFC has no captain at all.
_SHOWDOWN_SPORTS = {"nfl", "mlb", "nba", "nhl", "soccer", "golf"}


def slate_shape(draft_group_id, sport=None):
    """{showdown, captain_rows, n_games, n_players, n_rows} for a draft
    group. A name under two roster slots (or at two salaries) is a captain
    row: DK's NFL Showdown (54 names, 108 rows, one salary, two slots on the
    live NE @ SEA group), its everyday F1 Classic (33 names, 55 rows: drivers
    at two salaries), and even classic NFL (position + FLEX). Showdown is
    captain rows on a ONE-game slate, in a sport that sells Showdown as a
    separate product; the picker flips the builder's mode on that alone."""
    def build():
        try:
            d = _get(_DRAFTABLES.format(dg=draft_group_id), timeout=30)
        except Exception:
            return None
        rows = [x for x in (d.get("draftables") or []) if x.get("displayName")]
        slots, sal, games = {}, {}, set()
        for x in rows:
            slots.setdefault(x["displayName"], set()).add(x.get("rosterSlotId"))
            sal.setdefault(x["displayName"], set()).add(x.get("salary"))
            comp = x.get("competition") or {}
            games.add(comp.get("competitionId") or comp.get("name") or 0)
        if not slots:
            return None
        cap = any(len(v) > 1 for v in slots.values()) or any(len(v) > 1 for v in sal.values())
        # Two slots per name is ALSO classic NFL (position + FLEX: 813 names,
        # 1,486 rows on the live 16-game group), so the captain rows alone say
        # nothing. Showdown is one game: captain rows on a one-game slate, in a
        # sport that sells Showdown as its own product.
        n_games = len(games)
        return {"captain_rows": cap, "n_games": n_games,
                "showdown": bool(cap and n_games == 1
                                 and (sport or "").lower() in _SHOWDOWN_SPORTS),
                "n_players": len(slots), "n_rows": len(rows)}
    return _lobby_cached(("dk_shape", draft_group_id, (sport or "").lower()), 600, build)


_PLAYERS_READ = {}            # {draft group: (when DraftKings answered, who asked)} for the pool players() last returned


def players_read(draft_group_id):
    """(when DraftKings answered the pool players() returns for this group, "draftkings" or "pc-relay"), or (None,
    None). A copy the PC relayed is dated by its arrival (_get's `meta`), which can be half an hour before it was
    served: "statuses read 12:35" over a 12:15 copy is worse than no time at all (the NFL late swap's review,
    2026-12-22)."""
    return _PLAYERS_READ.get(str(draft_group_id), (None, None))


def players(draft_group_id):
    """The slate's player pool: [{name, salary, position, roster_pos, game, team,
    avg_ppg, status, opp_pitcher, available, cpt_salary}] — de-duplicated (DK
    lists a player once per roster slot). `salary` is the BASE price; in a
    captain format (F1, Showdown) the 1.5x captain price is `cpt_salary`."""
    def build():
        meta = {}
        try:
            d = _get(_DRAFTABLES.format(dg=draft_group_id), timeout=30, meta=meta)
        except Exception:
            return None
        _PLAYERS_READ.pop(str(draft_group_id), None)
        _PLAYERS_READ[str(draft_group_id)] = (time.time() - float(meta.get("age_s") or 0.0), meta.get("source") or "draftkings")
        while len(_PLAYERS_READ) > _FAILURES_MAX:
            _PLAYERS_READ.pop(next(iter(_PLAYERS_READ)))
        seen = {}
        for x in d.get("draftables") or []:
            nm = x.get("displayName")
            if not nm:
                continue
            if nm in seen:
                # A second row for the same name at a DIFFERENT salary is the
                # captain row of a captain format (DK lists it FIRST: Antonelli
                # 19,500 then 13,000 on the Italian GP group, Drake Maye 15,000
                # then 10,000 on the NE @ SEA Showdown). Keeping the first row
                # gave every driver his 1.5x price and "no valid lineup fits
                # the salary cap". The pool carries the base salary; the
                # captain price rides along for the CSV's CPT row.
                prev = seen[nm]
                try:
                    a, b = float(prev.get("salary") or 0), float(x.get("salary") or 0)
                except (TypeError, ValueError):
                    continue
                if a and b and a != b:
                    prev["salary"] = int(min(a, b))
                    prev["cpt_salary"] = int(max(a, b))
                continue
            attrs = {a.get("id"): a.get("value") for a in (x.get("draftStatAttributes") or [])}
            gattrs = {a.get("id"): a.get("value") for a in (x.get("playerGameAttributes") or [])}
            pattrs = {a.get("name"): a.get("value") for a in (x.get("playerAttributes") or [])}
            comp = x.get("competition") or {}
            status = (x.get("status") or "").upper()
            # DK's pitcher-role badges, verified against the app's own labels:
            # game attribute 135 = "PO" (OPENER -- a reliever scripted for 1-2
            # innings before handing off) and 136 = "PLR" (the probable LONG
            # reliever / bulk arm who inherits the real innings behind him).
            # An opener at the P slot is a trap the lineup card must call out.
            role = ("opener" if str(gattrs.get(_OPENER_ATTR)).lower() == "true"
                    else "bulk" if str(gattrs.get(_BULK_ATTR)).lower() == "true"
                    else None)
            seen[nm] = {
                "name": nm, "salary": x.get("salary"),
                "position": x.get("position"), "roster_pos": x.get("position"),
                "game": comp.get("name") or "",
                "starts": comp.get("startTime"),
                "team": x.get("teamAbbreviation") or "",
                "avg_ppg": attrs.get(_AVG_PPG_ATTR, attrs.get(_AVG_PPG_ATTR_NFL)),
                "status": status or None,
                "opp_pitcher": gattrs.get(_OPP_PITCHER_ATTR),
                "role": role,
                "hand": pattrs.get("Handedness"),
                "bats": pattrs.get("Bat-Handedness"),
                "dk_id": x.get("playerDkId"),
                "cpt_salary": None,
                # DK marks the injured/inactive; a player on the IL can still be
                # listed, so this is what lets us drop him from the pool.
                "available": not (x.get("isDisabled") or status in _UNAVAILABLE)}
        return list(seen.values()) or None
    return _lobby_cached(("dk_players", draft_group_id), 600, build) or []


def _export_game(game, starts):
    """A feed game ("CHI @ ATL", kickoff "2026-10-18T17:00:00.0000000Z") in
    DraftKings' own export shape, "CHI@ATL 10/18/2026 01:00PM ET": the date and
    the Eastern kickoff ride inside Game Info, so a sheet built from the pasted
    box dates ITSELF (nfl_dfs._slate_dates / _csv_kickoff read exactly this).
    The tab pastes the feed's CSV into the box and posts it back without the
    slate's kickoff, so the build fell back to the calendar's week: right on
    the weekend, wrong for a Thursday slate built on Monday. The game as it
    was when the kickoff cannot be read."""
    import datetime as _dt
    import re as _re
    m = _re.match(r"\s*([A-Za-z0-9]+)\s*@\s*([A-Za-z0-9]+)\s*$", game or "")
    st = _re.match(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})", str(starts or ""))
    if not m or not st or not str(starts).rstrip().endswith("Z"):
        return game
    import clock
    t = _dt.datetime(*(int(x) for x in st.groups()), tzinfo=_dt.timezone.utc).astimezone(clock.ET)
    return f"{m.group(1).upper()}@{m.group(2).upper()} {t.strftime('%m/%d/%Y %I:%M%p')} ET"


def salaries_csv(draft_group_id, drop_unavailable=True, exclude_games=None, dated=False):
    """The slate as a DraftKings-format CSV string — the exact shape
    simulate.parse_dk_csv already reads, so it drops straight into the DFS
    builder with no pasting.

    drop_unavailable: leave out players DK flags IL/OUT/inactive.
    exclude_games:    iterable of game/bout substrings to drop entirely (a
                      postponed fight or a rained-out game DK hasn't pulled yet).
    dated:            write Game Info in DK's export shape with the date and
                      the Eastern kickoff (_export_game) -- NFL, whose builder
                      reads the week and the lock off it.
    """
    pool = players(draft_group_id)
    if not pool:
        return None
    skip = [s.lower() for s in (exclude_games or []) if s]
    # Status rides as a tenth column (DK's own export has none): the builders
    # read it (simulate.parse_dk_csv) to tag a Questionable player and to KNOW
    # the pool was checked. Without it every auto-loaded NFL build said "DK's
    # Status column isn't in this paste, so OUT and IR players could NOT be
    # excluded" about DK's own pool. A healthy player is ACTIVE, never blank, so
    # a slate with nobody questionable still reads as checked.
    rows = [["Position", "Name + ID", "Name", "ID", "Roster Position", "Salary",
             "Game Info", "TeamAbbrev", "AvgPointsPerGame", "Status"]]
    for p in pool:
        if drop_unavailable and not p["available"]:
            continue
        if skip and any(s in (p["game"] or "").lower() for s in skip):
            continue
        if not p.get("salary"):
            continue
        ppg = p["avg_ppg"] if p["avg_ppg"] not in (None, "-") else ""
        st = p["status"] if p["status"] not in (None, "", "NONE") else "ACTIVE"
        gm = _export_game(p["game"], p.get("starts")) if dated else p["game"]
        if p.get("cpt_salary"):
            # DK's own export lists the captain row first: Roster Position
            # CPT at the 1.5x price. The F1 builder needs it (it picks the
            # captain from CPT rows) and the Showdown builders read it as
            # the showdown tell.
            rows.append([p["position"] or "", f"{p['name']} ({p['dk_id']})", p["name"],
                         p["dk_id"], "CPT", p["cpt_salary"], gm, p["team"], ppg, st])
        rows.append([p["position"] or "", f"{p['name']} ({p['dk_id']})", p["name"],
                     p["dk_id"], p["roster_pos"] or "", p["salary"], gm,
                     p["team"], ppg, st])
    if len(rows) < 2:
        return None
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue()


def slate_for(sport, draft_group_id=None, exclude_games=None):
    """One call for the DFS builder: pick a slate (the soonest with the most
    games unless one is named) and return
    {csv, draft_group_id, players, n_players, dropped, contests}."""
    sl = slates(sport)
    if not sl:
        return None
    candidates = [draft_group_id] if draft_group_id else []
    if not candidates:
        # DK's StartDateEst strings are EASTERN time. Comparing them against
        # the server's local clock (UTC on the host) read tonight's entire
        # slate as already started and picked next week's -- whose player pool
        # DK had not posted yet, so the auto-load returned nothing at all.
        import clock
        now = clock.now_et().strftime("%Y-%m-%dT%H:%M:%S")
        today = now[:10]
        upcoming = [s for s in sl if str(s.get("starts") or "") >= now] or sl
        # Tonight first: the biggest slate STARTING TODAY beats a bigger one
        # next Tuesday. Then walk the list -- a group with no players posted
        # yet (DK lists future groups early) must not end the search.
        # The MAIN slate first where the sport has one: for NFL that is the
        # Classic full-slate group, and a Thursday-night Showdown (one game,
        # captain slots) or a Madden Stream that happens to start "tonight"
        # must not outrank Sunday's thirteen games. Sports without a known
        # Classic id keep the tonight-first rule as it was.
        main = _CLASSIC_TYPES.get((sport or "").lower())
        if main:
            classic = [s for s in upcoming if s.get("contest_type") in main]
            if classic:
                upcoming = classic
        tonight = [s for s in upcoming if str(s.get("starts") or "")[:10] == today]
        ordered = (sorted(tonight, key=lambda s: -(s.get("games") or 0))
                   + sorted((s for s in upcoming if s not in tonight),
                            key=lambda s: (str(s.get("starts") or ""),
                                           -(s.get("games") or 0))))
        candidates = [s["draft_group_id"] for s in ordered[:6]]
    pool, dg = None, None
    for cand in candidates:
        pool = players(cand)
        if pool:
            dg = cand
            break
    if not pool:
        return None
    csv_text = salaries_csv(dg, exclude_games=exclude_games, dated=(sport or "").lower() == "nfl")
    if not csv_text:
        return None
    dropped = [p["name"] for p in pool if not p["available"]]
    # The slate's first kickoff, in the draftables feed's own UTC ("...Z").
    # Nothing carried it before: build_nfl_classic asked slate.get("starts")
    # for its lock-relative roster allowance and always got None (the 1-hour
    # unknown-lock allowance on every classic board), and the live CSV has no
    # dates, so an auto-loaded NFL sheet could not tell which week it was.
    _starts = sorted(str(p.get("starts")) for p in pool if p.get("available") and p.get("starts"))
    return {"csv": csv_text, "draft_group_id": dg, "sport": sport,
            "starts": (_starts[0] if _starts else None),
            "n_players": sum(1 for p in pool if p["available"]),
            "dropped": dropped[:40], "n_dropped": len(dropped),
            # Pitcher roles the CSV format can't carry (opener / bulk badges);
            # the DFS builder tags its pool from this so the card can warn.
            "roles": {p["name"]: p["role"] for p in pool if p.get("role")},
            "contests": contests(sport, dg)[:10],
            "slates": sl[:10]}
