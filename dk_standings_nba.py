"""DraftKings NBA contest standings: the field that actually entered an NBA contest, summarized -- never kept.

The owner (sections 1 and 13): "allow historical DraftKings NBA standings CSV imports to improve future
estimates", and measure NBA ownership and duplication. dk_standings does this for football and was PINNED (until
the classic field's second registered read, cl_field2, 2026-12-07), so it was not edited; this module is its NBA
twin and imports everything of it that is sport-agnostic:

  dk_standings.read_text   the export's CSV text from DraftKings' .zip or the .csv inside, and its sha256.
  dk_standings.parse       BOTH halves of the export: every entry's rank, points and entry count (the
                           EntryName column is read for "(k/n)" and held in memory only), and the player table
                           (Player, Roster Position, %Drafted, FPTS) with its showdown rule -- a player is listed
                           twice, a CPT row and a UTIL row, and the base score is the non-captain row's. Its
                           lineup parser is football's and rejects every NBA lineup, so the Lineup column alone
                           is read again here (parse_lineup), entry for entry in the same order.
  dk_standings.summarize   the rank / points knots (geometric in rank, any score placed in the field later),
                           the points block and the cash line (from the contest's places paid), duplication --
                           distinct lineups, max copies, entries in duplicated lineups, the distinct-pair
                           collision, the 20 most-copied builds (player names and counts) and the copies
                           histogram -- the top five lineups (rank, points, players) and the share of entries
                           from 150-entry users. A classic build is its set of players (slots aside), a showdown
                           build its captain then the rest, exactly as football's.
                           Dropped from its output: "model" (the football classic field model's constants) and
                           its 40-row "ownership" (football's pool fields), replaced by NBA's below.

NBA's own:

  Lineups      Classic: PG SG SF PF C G F UTIL, eight slots, a player's eligibility multi-position (DraftKings'
               rules, read 2026-12-02; nba_dfs on the review branch states them). Showdown Captain Mode: CPT
               (1.5x salary and points) and five UTIL. The export's Lineup column lists slot then player for every
               slot ("C Nikola Jokic F Jayson Tatum G ..."); parse_lineup reads it by DraftKings' slot words and,
               where a name holds one of those words, by the player table's own names.
  Ownership    every player any lineup holds: his share of the entries (any slot), the share by slot (classic:
               PG..UTIL; showdown: CPT and UTIL), DraftKings' own %Drafted per roster position, his base points.
  Salary       with the draft group's pool (dk.players): salary used per lineup (a showdown captain at his CPT
               price), mean, median, 10th / 90th, the share at the $50,000 cap. Without a pool, said so.
  Shape        with the pool: classic, the most players from one team and the games a lineup spans; showdown,
               the team split (5-1, 4-2, 3-3).
  Duplication  dk_standings' block plus the share of entries holding a lineup nobody else held.

NO ENTRANT. A summary holds player names, counts and DraftKings' contest facts -- never a handle, an entry id or
a time remaining. `summarize` refuses to return a summary in which any entrant's handle appears as a value
(check_no_handles, the handles taken from the export in memory). Summaries live in the deep store on the PC
(intake, from pc-standings-nba/, gitignored) or are made away from the PC from an export the owner sends
(research/nba_fields_build.py) and committed under research/data/dk_fields_nba/. The export itself never enters
git (scripts/secret-scan.sh refuses one by name, by header, gzipped or zipped).

Nothing here changes a board or a projection: there is no NBA field or ownership model yet. These summaries are
what one will be fitted and judged on, by a rule written before the exports it reads.
"""
import collections
import csv
import json
import os
import re

import dk_standings as S
import errlog

DROP_DIR = os.environ.get("VIGIL_STANDINGS_NBA_DIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "pc-standings-nba")
KEY = "dk_field_nba_{cid}"
INDEX = "dk_field_nba_index"
BAD = "dk_field_nba_bad"
COMMITTED_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "research", "data", "dk_fields_nba")
SCHEMA = 1
# A committed (or published) summary of a SMALL contest ties its lineups to the owner by elimination: the file says
# he entered it and lists its top five lineups and most-copied builds, and in a head-to-head or a ten-entry league
# one of them is his -- no handle needed (the review of 6133673, 2026-12-02). Git and the sim-history branch are
# public, so nothing under this many entries is written where it could be committed or published
# (research/nba_fields_build.py refuses; the PC's deep store is private and keeps every size). The football GPPs
# summarized so far all ran 47,000+ entries.
COMMIT_MIN_ENTRIES = 1000
CAP = 50000
CPT_MULT = 1.5
CLASSIC_ORDER = ("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL")
CLASSIC_NEED = collections.Counter({s: 1 for s in CLASSIC_ORDER})
SHOWDOWN_NEED = collections.Counter({"CPT": 1, "UTIL": 5})
SLOT_WORDS = frozenset(CLASSIC_ORDER + ("CPT",))
_SPLIT = re.compile(r"\s(?=(?:PG|SG|SF|PF|C|G|F|UTIL|CPT)\s)")
# Keys no summary may carry at any depth: what an entrant could be named under.
FORBIDDEN_KEYS = frozenset(("user", "users", "entry_name", "entryname", "handle", "handles", "entrant", "entrants",
                            "entry_id", "entryid", "time_remaining", "timeremaining"))


class HandleLeak(ValueError):
    """A summary in which an entrant's handle appears: refused, never saved."""


# ---- one lineup -----------------------------------------------------------------------------------------------
def _ordered(pairs):
    """[(slot, name)] in DraftKings' roster order (classic PG..UTIL; showdown the captain first), the export's own
    order kept within a slot."""
    if any(s == "CPT" for s, _ in pairs):
        return [p for p in pairs if p[0] == "CPT"] + [p for p in pairs if p[0] != "CPT"]
    return sorted(pairs, key=lambda p: CLASSIC_ORDER.index(p[0]))


def _shape_ok(pairs):
    c = collections.Counter(s for s, _ in pairs)
    return c in (CLASSIC_NEED, SHOWDOWN_NEED) and all(n for _, n in pairs)


def _by_names(words, names):
    """Segment ['C', 'Nikola', 'Jokic', 'F', ...] into (slot, name) pairs whose names are all in `names`: the
    split that a name holding a slot word ("G", "F", "C") breaks. Depth-first, longest name first; None when no
    segmentation of the whole string exists."""
    n = len(words)
    memo = {}

    def go(i):
        if i == n:
            return []
        if i in memo:
            return memo[i]
        memo[i] = None
        if words[i] not in SLOT_WORDS:
            return None
        for j in range(n, i + 1, -1):
            if j < n and words[j] not in SLOT_WORDS:
                continue
            nm = " ".join(words[i + 1:j])
            if nm in names:
                rest = go(j)
                if rest is not None:
                    memo[i] = [(words[i], nm)] + rest
                    return memo[i]
        return None
    return go(0)


def parse_lineup(text, names=None):
    """'PG A SG B ... UTIL H' (classic) or 'CPT A UTIL B ...' (showdown), in any slot order -> [(slot, name)] in
    DraftKings' roster order; None for a blank lineup; ValueError for any other shape. `names` (the player
    table's) settles a name that holds a slot word."""
    t = S._norm(text)
    if not t:
        return None
    pairs = []
    for p in (q.strip() for q in _SPLIT.split(" " + t)):
        if p:
            s, _, nm = p.partition(" ")
            pairs.append((s, S._norm(nm)))
    if _shape_ok(pairs) and (not names or all(nm in names for _, nm in pairs)):
        return _ordered(pairs)
    if names:
        seg = _by_names(t.split(" "), names)
        if seg and _shape_ok(seg):
            return _ordered(seg)
    raise ValueError(f"lineup is neither NBA classic nor showdown: {t[:80]!r}")


# ---- the export -----------------------------------------------------------------------------------------------
def parse(text):
    """dk_standings.parse's two halves with every lineup read as an NBA one. {"entries": [{rank, points, user,
    user_entries, lineup}], "dk_own", "fpts", "malformed", "malformed_lineups", "handles"} -- `user` and
    `handles` exist in memory only (summarize checks against them and never copies them)."""
    base = S.parse(text)
    names = set(base["fpts"]) | {nm for (nm, _slot) in base["dk_own"]}
    E = base["entries"]
    k = 0
    bad_lu = rank_bad = nonblank = 0
    remaining = []                        # each entry's TimeRemaining (NBA: player-minutes left), aggregated only
    for r in csv.reader(text.splitlines()[1:]):
        if len(r) < 6:
            continue
        if S._norm(r[5]):
            nonblank += 1
        try:
            remaining.append(float(r[3]))
        except ValueError:
            remaining.append(None)
        try:
            rank = int(r[0])
            float(r[4] or 0.0)
        except ValueError:
            rank_bad += 1
            continue
        if k >= len(E) or E[k]["rank"] != rank:
            raise ValueError(f"entry {k}: the lineup pass and dk_standings.parse disagree on the rows")
        try:
            E[k]["lineup"] = parse_lineup(r[5], names)
        except ValueError:
            E[k]["lineup"] = None
            bad_lu += 1
        k += 1
    if k != len(E):
        raise ValueError(f"the lineup pass read {k} entries, dk_standings.parse {len(E)}")
    # dk_standings.parse counted every non-blank lineup as malformed (football's parser rejects them all) plus
    # the rows whose rank or points would not read plus the player-table rows that would not; the table's are
    # what is left of its count.
    table_bad = max(0, base["malformed"] - nonblank - rank_bad)
    handles = {e["user"] for e in E if e.get("user")}
    known = [x for x in remaining if x is not None]
    # FINAL: every entry's time remaining reads 0 (a download taken during the games is not the field's last word)
    final = bool(remaining) and len(known) == len(remaining) and max(known) == 0
    return {"entries": E, "dk_own": base["dk_own"], "fpts": base["fpts"],
            "malformed": bad_lu + rank_bad + table_bad, "malformed_lineups": bad_lu, "handles": handles,
            "final": final}


def pool_from(players):
    """{name: {positions, team, opp, salary, cpt_salary, game}} from dk.players rows (NBA: "PG/SG" positions,
    the showdown captain's own price when the feed lists one)."""
    out = {}
    for p in players or []:
        g = S._norm(S._norm(p.get("game")).replace("@", " @ "))
        away, _, home = g.partition(" @ ")
        team = (p.get("team") or "").strip().upper()
        sal = int(p.get("salary") or 0)
        out[S._norm(p.get("name"))] = {
            "positions": [x for x in (p.get("position") or "").upper().split("/") if x], "team": team,
            "opp": home.upper() if team == away.upper() else away.upper() if team == home.upper() else "",
            "salary": sal, "cpt_salary": int(p.get("cpt_salary") or round(sal * CPT_MULT)), "game": g}
    return out


# ---- the summary ----------------------------------------------------------------------------------------------
def _pct(a, b):
    return round(100.0 * a / b, 2) if b else None


def ownership(parsed, pool=None):
    """One row a player any lineup holds (and every player of DraftKings' table), most owned first: share of the
    entries with a lineup (any slot), the share by slot, DraftKings' own %Drafted by roster position, his points."""
    with_lu = [e["lineup"] for e in parsed["entries"] if e["lineup"]]
    N = len(with_lu)
    showdown = bool(with_lu) and any(s == "CPT" for s, _ in with_lu[0])
    anys, slots = collections.Counter(), collections.defaultdict(collections.Counter)
    for lu in with_lu:
        for s, nm in lu:
            anys[nm] += 1
            slots[nm][s] += 1
    dk = collections.defaultdict(dict)
    for (nm, rp), v in parsed["dk_own"].items():
        dk[nm][rp] = round(100.0 * v, 2)
    names = set(anys) | set(dk)
    rows = []
    for nm in names:
        row = {"name": nm, "pct": _pct(anys[nm], N), "fpts": parsed["fpts"].get(nm), "dk_pct": dk.get(nm) or {}}
        if showdown:
            row["cpt_pct"] = _pct(slots[nm]["CPT"], N)
            row["util_pct"] = _pct(slots[nm]["UTIL"], N)
        else:
            row["slots"] = {s: _pct(c, N) for s, c in sorted(slots[nm].items(), key=lambda x: CLASSIC_ORDER.index(x[0]))}
        p = (pool or {}).get(nm)
        if p:
            row.update(positions=p["positions"], team=p["team"], salary=p["salary"])
        rows.append(row)
    rows.sort(key=lambda r: (-(r["pct"] or 0.0), r["name"]))
    return rows


def _salary(with_lu, pool, showdown):
    E = [lu for lu in with_lu if all(nm in pool for _, nm in lu)]
    if not E:
        return {"resolved": 0, "unresolved": len(with_lu)}
    sal = sorted(sum(pool[nm]["cpt_salary"] if s == "CPT" else pool[nm]["salary"] for s, nm in lu) for lu in E)
    n = len(sal)
    return {"resolved": n, "unresolved": len(with_lu) - n, "mean": round(sum(sal) / n, 1),
            "median": S._q(sal, 0.5), "p10": S._q(sal, 0.10), "p90": S._q(sal, 0.90),
            "at_cap_pct": _pct(sum(1 for x in sal if x == CAP), n), "over_cap": sum(1 for x in sal if x > CAP)}


def _shape(with_lu, pool, showdown):
    E = [lu for lu in with_lu if all(nm in pool for _, nm in lu)]
    if not E:
        return {"resolved": 0}
    n = len(E)
    if showdown:
        split = collections.Counter()
        cpt_team_win = 0
        for lu in E:
            tc = collections.Counter(pool[nm]["team"] for _, nm in lu)
            split["-".join(str(v) for v in sorted(tc.values(), reverse=True))] += 1
            cpt_team_win += tc[pool[lu[0][1]]["team"]] >= 4
        return {"resolved": n, "team_split_pct": {k: _pct(v, n) for k, v in split.most_common()},
                "captain_team_4plus_pct": _pct(cpt_team_win, n)}
    most, games = collections.Counter(), collections.Counter()
    for lu in E:
        tc = collections.Counter(pool[nm]["team"] for _, nm in lu)
        most[min(5, max(tc.values()))] += 1
        games[len({pool[nm]["game"] for _, nm in lu})] += 1
    return {"resolved": n, "most_from_one_team_pct": {("5+" if k == 5 else str(k)): _pct(most[k], n)
                                                      for k in sorted(most)},
            "games_spanned_pct": {str(k): _pct(v, n) for k, v in sorted(games.items())}}


def _walk_strings(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from (("key", str(k), path),)
            yield from _walk_strings(v, path + "/" + str(k))
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _walk_strings(v, path)
    elif isinstance(x, str):
        yield ("value", x, path)


def check_no_handles(summary, handles=(), player_names=()):
    """Raise HandleLeak when a summary carries a forbidden key at any depth, or any string VALUE equal to an
    entrant's handle that is not also a player's name (a handle may be "LeBron James"; a player's name is not a
    handle). Returns the summary."""
    hs = {S._norm(h) for h in handles if S._norm(h)} - {S._norm(n) for n in player_names}
    for kind, s, path in _walk_strings(summary):
        if kind == "key" and s.lower() in FORBIDDEN_KEYS:
            raise HandleLeak(f"forbidden key {s!r} at {path or '/'}")
        if kind == "value" and S._norm(s) in hs:
            raise HandleLeak(f"an entrant's handle at {path or '/'}")
    return summary


def summarize(parsed, pool=None, detail=None, cid=None, sha=None):
    """The NBA field summary: dk_standings.summarize's sport-agnostic figures (knots, cash line, duplication,
    most-copied builds, copies histogram, top lineups, 150-entry share) without its football parts, and NBA's
    ownership, salary and shape. Refuses (HandleLeak) a summary carrying any entrant."""
    out = S.summarize({"entries": parsed["entries"], "dk_own": parsed["dk_own"], "fpts": parsed["fpts"],
                       "malformed": parsed["malformed"]}, pool=None, detail=detail, cid=cid, sha=sha)
    out.pop("model", None)              # football's classic field-model constants: not NBA's
    out.pop("ownership", None)          # football's top-40 list (its pool fields): NBA's full table below
    out.pop("shape", None)
    with_lu = [e["lineup"] for e in parsed["entries"] if e["lineup"]]
    showdown = out["kind"] == "showdown"
    d = out["duplicates"]
    n_lu = len(with_lu)
    d["unique_entries_pct"] = round(100.0 - d["entries_in_duplicated_lineups_pct"], 2) if n_lu else None
    out.update(sport="nba", schema=SCHEMA, malformed_lineups=parsed.get("malformed_lineups", 0),
               final=bool(parsed.get("final")), ownership=ownership(parsed, pool))
    if pool:
        out["salary"] = _salary(with_lu, pool, showdown)
        out["shape"] = _shape(with_lu, pool, showdown)
    else:
        out["salary"] = {"why": "no player pool for the draft group: salaries were not read"}
    names = {r["name"] for r in out["ownership"]}
    return check_no_handles(out, parsed.get("handles") or (), names)


# ---- the PC's intake (pc_worker._task_standings) ---------------------------------------------------------------
def intake(drop_dir=None, detail_fn=None, players_fn=None, log=print):
    """Every NBA export in pc-standings-nba/ not summarized yet (by sha256) is read, summarized and saved as
    dk_field_nba_<cid>, the index updated; dk_standings.intake's rules (a file read once, skipped by name, size
    and mtime before it is hashed; one bad file ledgered and skipped). A contest DraftKings files under another
    sport, or an export with no NBA lineup in it, is refused as unreadable. Returns the contest ids written."""
    import deep_cache
    drop_dir = drop_dir or DROP_DIR
    try:
        os.makedirs(drop_dir, exist_ok=True)
    except OSError as e:
        errlog.note("STANDNBA-dir", e, path=drop_dir)
        return []
    if detail_fn is None or players_fn is None:
        import dk
        detail_fn = detail_fn or dk.contest_detail
        players_fn = players_fn or dk.players
    index, _ts = deep_cache.load(INDEX)
    index = dict(index or {})
    # {sha256: contest id} of every summary held: identical bytes are a duplicate only for the SAME contest (a
    # "(1)" re-download, a CSV beside its zip); another contest's id on them is that contest's own file to judge
    done = {v.get("sha256"): str(k) for k, v in index.items()}
    seen = {(v.get("file"), v.get("size"), v.get("mtime")) for v in index.values()}
    # every file a contest was read from (football's rule, dk_standings._seen_files): a zip and its extracted CSV
    # would otherwise re-read each other every pass now the folders are read one level down
    seen |= {tuple(f) for v in index.values() for f in (v.get("seen_files") or []) if len(f) == 3}
    bad, _ts = deep_cache.load(BAD)
    bad = dict(bad or {})
    wrote = []
    for fn in S.export_names(drop_dir):               # the top of the folder and one folder down, as football's
        path = os.path.join(drop_dir, fn)
        cid = S.contest_id(fn)
        if not cid or not fn.lower().endswith((".csv", ".zip")):
            continue
        try:
            st = os.stat(path)
            if (fn, st.st_size, int(st.st_mtime)) in seen or bad.get(fn) == [st.st_size, int(st.st_mtime)]:
                continue
            text, sha = S.read_text(path)
            if done.get(sha) == str(cid):
                continue
            summ, detail = build_summary(text, sha, cid, detail_fn, players_fn)
            del text
            deep_cache.save(KEY.format(cid=cid), summ)
            prev = index.get(str(cid))
            index[str(cid)] = index_row(summ, detail, fn, st)
            index[str(cid)]["seen_files"] = S._seen_files(prev, fn, st)
            deep_cache.save(INDEX, index)
            wrote.append(cid)
            done[sha] = str(cid)            # an identical copy later in this pass is a duplicate
            log(f"[vigil-pc] NBA standings: {fn} -> {summ['entries']:,} entries ({summ['kind']})")
        except Exception as e:
            errlog.note("STANDNBA-intake", e, path=fn)
            log(f"[vigil-pc] NBA standings: {fn} unreadable ({type(e).__name__}: {e})")
            try:
                st = os.stat(path)
                bad[fn] = [st.st_size, int(st.st_mtime)]
                deep_cache.save(BAD, bad)
            except OSError as e2:
                errlog.note("STANDNBA-bad", e2, path=fn)
    return wrote


def build_summary(text, sha, cid, detail_fn=None, players_fn=None, handles_out=None):
    """(summary, detail) of one export's text: the intake's and the away script's one path. A contest DraftKings
    files under another sport, or an export in which no lineup reads as an NBA one, raises ValueError. A set passed
    as `handles_out` receives the entrants' handles (in memory only), so a caller that builds more from the summary
    (the away script's postgame) can hold that to the same check."""
    parsed = parse(text)
    if handles_out is not None:
        handles_out.update(parsed.get("handles") or ())
    if parsed["entries"] and not any(e["lineup"] for e in parsed["entries"]):
        raise ValueError(f"no NBA lineup in {len(parsed['entries'])} entries (another sport's export?)")
    detail = (detail_fn(cid) if detail_fn else None) or {}
    sport = str(detail.get("sport") or "").upper()
    if sport and sport != "NBA":
        raise ValueError(f"contest {cid} is DraftKings' {sport}, not NBA")
    dg = detail.get("draft_group_id")
    pool = pool_from(players_fn(dg)) if (dg and players_fn) else None
    return summarize(parsed, pool=pool, detail=detail, cid=cid, sha=sha), detail


def committable(summ):
    """(ok, why): may this summary be written where it could be committed or published? Only a field of
    COMMIT_MIN_ENTRIES or more (see the constant)."""
    n = int((summ or {}).get("entries") or 0)
    if n < COMMIT_MIN_ENTRIES:
        return False, (f"{n:,} entries, under {COMMIT_MIN_ENTRIES:,}: a field this small ties its lineups to the owner "
                       f"by elimination -- keep it on the PC (pc-standings-nba/), never in git")
    return True, None


def index_row(summ, detail, fn=None, st=None):
    row = {"sha256": summ.get("sha256"), "name": (detail or {}).get("name"), "kind": summ["kind"], "sport": "nba",
           "final": summ.get("final"),
           "draft_group_id": (detail or {}).get("draft_group_id"), "entries": summ["entries"],
           "starts": (detail or {}).get("starts"), "first": summ["points"]["first"],
           "cash_line": summ["points"].get("cash_line")}
    if fn is not None:
        row.update(file=fn, size=st.st_size, mtime=int(st.st_mtime))
    return row


# ---- reading (the server, the PC, research) -------------------------------------------------------------------
def _committed_index():
    try:
        with open(os.path.join(COMMITTED_DIR, "index.json")) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        errlog.note("STANDNBA-committed", e)
        return {}


def listing():
    """Every summarized NBA contest, newest start first: the PC's intake and the committed ones."""
    import deep_cache
    index, ts = deep_cache.load(INDEX)
    merged = dict(index or {})
    merged.update(_committed_index())
    rows = [dict(v, contest_id=int(k)) for k, v in merged.items()]
    rows.sort(key=lambda r: str(r.get("starts") or ""), reverse=True)
    return {"contests": rows, "ts": ts}


def summary(cid):
    """(summary, ts): the committed summary when there is one (made from the FINAL export on purpose), else the
    deep store's."""
    path = os.path.join(COMMITTED_DIR, f"dk_field_nba_{int(cid)}.json")
    if os.path.exists(path):
        try:
            with open(path) as f:
                return json.load(f), int(os.path.getmtime(path))
        except (OSError, ValueError) as e:
            errlog.note("STANDNBA-committed", e, path=path)
    import deep_cache
    return deep_cache.load(KEY.format(cid=int(cid)))
