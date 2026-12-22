"""Guards for the NBA real fields (2026-12-02; dk_standings_nba.py, dk_postgame_nba.py, research/nba_fields_build.py,
research/reports/nba_fields.md). The owner's sections 1 and 13: DraftKings NBA standings exports summarized to
improve future estimates, NBA ownership and duplication measured, the recommended lineups scored after the game.

SYNTHETIC EXPORTS ONLY: every export here is generated (made-up players, fake handles "synthhandle_<n>"); no real
export is read and none is written outside a temporary directory. Section NF:

  NF1  one lineup: classic and showdown, in DraftKings' slot order and alphabetical, a name holding a slot word
       settled by the player table, malformed shapes refused, blank is None.
  NF2  the export: entry for entry against the generator (ranks, points, lineups), malformed rows counted, the
       final flag, dk_standings.parse's halves reused (the player table's showdown rule).
  NF3  the summary against a brute force: ownership any slot and by slot, DraftKings' %Drafted, unique share,
       copies histogram, pair collision, most-copied builds, knots, cash line, salary used, the shape.
  NF4  showdown: captain / UTIL ownership, base points from the UTIL rows, the captain's price, the team split.
  NF5  no entrant: no handle in any summary or postgame, a planted handle or key refused, a handle equal to a
       player's name allowed; every committed NBA summary carries no forbidden key and no name outside its own
       player table.
  NF6  the PC's intake (sandboxed): summaries and index, a file read once, another sport refused and recorded.
  NF7  the postgame: lineups scored on the real points (the captain 1.5x), ranked by the knots, paid from the
       table; duplication against the most-copied builds; ownership "not modelled yet" until one is given; the
       showdown best lineup against a brute force; the classic best said to be not computed; the PC's tick.
  NF8  the secret scan refuses a synthetic NBA export by name, by header, gzipped and in a renamed .zip, and
       passes a clean file; the ignore rules; the PC's task runs NBA apart from football; the route reads only.

    python3 tests/guards_auto_nba_fields.py      # exits 1 on any failed check
"""
import collections
import contextlib
import gzip
import io
import itertools
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import zipfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_HEADER = ["Rank", "EntryId", "EntryName", "TimeRemaining", "Points", "Lineup", "", "Player", "Roster Position",
           "%Drafted", "FPTS"]
_CLASSIC_ORDER = ("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL")
_ELIG = {"PG": {"PG"}, "SG": {"SG"}, "SF": {"SF"}, "PF": {"PF"}, "C": {"C"}, "G": {"PG", "SG"}, "F": {"SF", "PF"},
         "UTIL": {"PG", "SG", "SF", "PF", "C"}}


@contextlib.contextmanager
def _sandbox():
    import deep_cache
    tmp = tempfile.mkdtemp()
    saved = deep_cache.CACHE_DIR
    try:
        deep_cache.CACHE_DIR = os.path.join(tmp, "deep")
        os.makedirs(deep_cache.CACHE_DIR, exist_ok=True)
        yield tmp
    finally:
        deep_cache.CACHE_DIR = saved
        shutil.rmtree(tmp, ignore_errors=True)


def _classic_pool(rng):
    """24 made-up players over two games; one name holds the slot word "G", one the word "C"."""
    teams = [("AAA", "AAA@BBB"), ("BBB", "AAA@BBB"), ("CCC", "CCC@DDD"), ("DDD", "CCC@DDD")]
    posn = [["PG"], ["SG"], ["SF"], ["PF"], ["C"], ["PG", "SG"]]
    first = ["Ari", "Bo", "Cy", "Dax", "Eli", "Fin"]
    pool = []
    for t, g in teams:
        for k, pos in enumerate(posn):
            name = f"{first[k]} {t.title()}son"
            if t == "AAA" and k == 5:
                name = "Jalen G Smithe"            # a slot word inside a name
            if t == "CCC" and k == 4:
                name = "Big C Center"
            pool.append({"name": name, "position": "/".join(pos), "team": t, "game": g,
                         "salary": 3000 + 500 * rng.randrange(0, 13), "fpts": round(rng.randrange(0, 240) / 4, 2)})
    return pool


def _classic_lineup(rng, pool):
    for _try in range(1000):
        used, lu = set(), []
        for slot in _CLASSIC_ORDER:
            cands = [p for p in pool if p["name"] not in used and set(p["position"].split("/")) & _ELIG[slot]]
            if not cands:
                break
            p = rng.choice(cands)
            used.add(p["name"])
            lu.append((slot, p["name"]))
        if len(lu) == 8 and len({p["game"] for p in pool if p["name"] in used}) >= 2 \
                and sum(p["salary"] for p in pool if p["name"] in used) <= 50000:
            return lu
    raise RuntimeError("no lineup")


def _showdown_pool(rng):
    pool = []
    for t in ("EEE", "FFF"):
        for k in range(7):
            pool.append({"name": f"Sd{k} {t.title()}man", "position": "PG", "team": t, "game": "EEE@FFF",
                         "salary": 2000 + 600 * rng.randrange(0, 15), "fpts": round(rng.randrange(0, 200) / 4, 2)})
    return pool


def _showdown_lineup(rng, pool):
    while True:
        picks = rng.sample(pool, 6)
        if len({p["team"] for p in picks}) == 2:
            return [("CPT", picks[0]["name"])] + [("UTIL", p["name"]) for p in picks[1:]]


def _export(rng, pool, lineups, showdown=False, alpha_every=2, pmr=None, extra_rows=()):
    """(csv text, truth): the export DraftKings writes for these lineups (one an entry), fake handles, the player
    table beside the first rows; the truth the parser must reproduce."""
    fp = {p["name"]: p["fpts"] for p in pool}
    pts = [round(sum(fp[n] * (1.5 if s == "CPT" else 1) for s, n in lu), 2) if lu else 0.0 for lu in lineups]
    order = sorted(range(len(lineups)), key=lambda i: -pts[i])
    rank = {i: 1 + sum(1 for j in range(len(lineups)) if pts[j] > pts[i]) for i in order}
    with_lu = [lu for lu in lineups if lu]
    own = collections.Counter()
    for lu in with_lu:
        for s, n in lu:
            own[(n, s if showdown else "X")] += 1
    table = []
    for p in pool:
        if showdown:
            for slot in ("CPT", "UTIL"):
                c = own[(p["name"], slot)]
                if c:
                    table.append([p["name"], slot, f"{100.0 * c / len(with_lu):.2f}%",
                                  f"{p['fpts'] * (1.5 if slot == 'CPT' else 1):g}"])
        else:
            c = own[(p["name"], "X")]
            if c:
                table.append([p["name"], p["position"], f"{100.0 * c / len(with_lu):.2f}%", f"{p['fpts']:g}"])
    rows = [_HEADER]
    users = {}
    for k, i in enumerate(order):
        lu = lineups[i]
        u = f"synthhandle_{i % 37}"
        users.setdefault(u, 0)
        users[u] += 1
        if lu is None:
            txt = ""
        elif (k % alpha_every) == 0:
            txt = " ".join(f"{s} {n}" for s, n in sorted(lu, key=lambda x: x[0]))
        else:
            txt = " ".join(f"{s} {n}" for s, n in lu)
        rows.append([str(rank[i]), str(9000000 + i), f"{u} (k/n)", str(pmr if pmr is not None else 0), f"{pts[i]:g}",
                     txt, ""] + (table[k] if k < len(table) else ["", "", "", ""]))
    for r in extra_rows:
        rows.append(r)
    n_of = collections.Counter()
    for r in rows[1:]:
        if r[2].endswith("(k/n)"):
            u = r[2][:-6]
            n_of[u] += 1
            r[2] = f"{u} ({n_of[u]}/{users.get(u, 1)})"
    buf = io.StringIO()
    csv_w = __import__("csv").writer(buf, lineterminator="\n")
    csv_w.writerows(rows)
    truth = {"ranked": [(rank[i], pts[i], lineups[i]) for i in order], "own": own, "with_lu": with_lu,
             "handles": set(users), "fp": fp}
    return buf.getvalue(), truth


def _canon(lu):
    if lu is None:
        return None
    if any(s == "CPT" for s, _ in lu):
        return [p for p in lu if p[0] == "CPT"] + [p for p in lu if p[0] != "CPT"]
    return sorted(lu, key=lambda p: _CLASSIC_ORDER.index(p[0]))


def _classic_set(rng, n=600):
    pool = _classic_pool(rng)
    base = [_classic_lineup(rng, pool) for _ in range(n // 3)]
    lineups = []
    for k in range(n):
        lineups.append(base[0] if k < 40 else base[1] if k < 55 else base[2] if k < 60 else rng.choice(base[3:]))
    lineups.append(None)                                     # an entry with no lineup
    return pool, lineups


def _dk_players(pool):
    return [{"name": p["name"], "salary": p["salary"], "position": p["position"], "team": p["team"],
             "game": p["game"].replace("@", " @ "), "cpt_salary": int(round(p["salary"] * 1.5))
             if p["game"] == "EEE@FFF" else None} for p in pool]


def run(ck):
    import dk_standings as S
    import dk_standings_nba as SN
    import dk_postgame as PG
    import dk_postgame_nba as PGN
    rng = random.Random(20261202)

    # ==== NF1: one lineup ================================================================================
    names = {"Jalen G Smithe", "Big C Center", "Ari Aaason", "Bo Bbbson", "Cy Cccson", "Dax Dddson", "Eli Eee",
             "Fin Fff"}
    dk_order = "PG Ari Aaason SG Bo Bbbson SF Cy Cccson PF Dax Dddson C Big C Center G Jalen G Smithe F Eli Eee UTIL Fin Fff"
    alpha = "C Big C Center F Eli Eee G Jalen G Smithe PF Dax Dddson PG Ari Aaason SF Cy Cccson SG Bo Bbbson UTIL Fin Fff"
    want = [("PG", "Ari Aaason"), ("SG", "Bo Bbbson"), ("SF", "Cy Cccson"), ("PF", "Dax Dddson"),
            ("C", "Big C Center"), ("G", "Jalen G Smithe"), ("F", "Eli Eee"), ("UTIL", "Fin Fff")]
    sd = "UTIL Bo Bbbson CPT Ari Aaason UTIL Cy Cccson UTIL Dax Dddson UTIL Eli Eee UTIL Fin Fff"
    refused = []
    for bad in ("PG Ari Aaason SG Bo Bbbson", "CPT Ari Aaason CPT Bo Bbbson UTIL Cy Cccson UTIL Dax Dddson UTIL Eli Eee "
                "UTIL Fin Fff", "QB Ari Aaason RB Bo Bbbson", dk_order + " UTIL Extra Man"):
        try:
            SN.parse_lineup(bad, names)
            refused.append(False)
        except ValueError:
            refused.append(True)
    ck("NF1 an NBA lineup reads in DraftKings' slot order and in alphabetical order alike, into PG SG SF PF C G F UTIL "
       "(a showdown's captain first); a name holding a slot word ('Jalen G Smithe', 'Big C Center') is settled by the "
       "player table; a short lineup, two captains, a football lineup and a ninth man are refused; a blank is None",
       SN.parse_lineup(dk_order, names) == want and SN.parse_lineup(alpha, names) == want
       and SN.parse_lineup(sd, names)[0] == ("CPT", "Ari Aaason") and len(SN.parse_lineup(sd, names)) == 6
       and all(refused) and SN.parse_lineup("  ", names) is None,
       str((SN.parse_lineup(dk_order, names), refused)))

    # ==== NF2: the export, entry for entry ===============================================================
    pool, lineups = _classic_set(rng)
    bad_row = ["17", "9999999", "synthhandle_bad (1/1)", "0", "1.5", "PG Nobody Here SG Nor Here", "", "", "", "", ""]
    text, truth = _export(rng, pool, lineups, extra_rows=[bad_row, ["notarank", "1", "synthhandle_x (1/1)", "0", "2",
                                                                    "", "", "", "", "", ""]])
    parsed = SN.parse(text)
    E = parsed["entries"]
    got = [(e["rank"], e["points"], e["lineup"]) for e in E[:len(truth["ranked"])]]
    want_rows = [(r, p, _canon(lu)) for r, p, lu in truth["ranked"]]
    text_live, _t = _export(random.Random(5), pool, lineups[:50], pmr=12)
    base = S.parse(text)
    ck("NF2 the export reads entry for entry as the generator wrote it (rank, points, every lineup in roster order, "
       "the blank one None), a lineup of the wrong shape and a row whose rank will not read are counted malformed "
       "(2), the player table is dk_standings.parse's own, the handles stay in memory, and a download whose "
       "entries still have time remaining is not final",
       got == want_rows and len(E) == len(truth["ranked"]) + 1 and E[-1]["lineup"] is None
       and parsed["malformed"] == 2 and parsed["malformed_lineups"] == 1
       and parsed["fpts"] == base["fpts"] and parsed["dk_own"] == base["dk_own"]
       and truth["handles"] <= parsed["handles"] and parsed["final"] is True
       and SN.parse(text_live)["final"] is False,
       str((got[:2], want_rows[:2], parsed["malformed"], parsed["malformed_lineups"])))

    # ==== NF3: the summary against a brute force =========================================================
    detail = {"name": "NBA $5K Synthetic", "entry_fee": 5, "places_paid": 120, "draft_group_id": 777,
              "payouts": [{"from": 1, "to": 1, "prize": 500.0}, {"from": 2, "to": 10, "prize": 50.0},
                          {"from": 11, "to": 120, "prize": 10.0}], "sport": "NBA", "starts": "2026-12-01T00:00:00Z"}
    spool = SN.pool_from(_dk_players(pool))
    summ = SN.summarize(parsed, pool=spool, detail=detail, cid=4242, sha="x")
    wl = truth["with_lu"]
    N = len(wl)
    any_c = collections.Counter(n for lu in wl for _s, n in lu)
    slot_c = collections.defaultdict(collections.Counter)
    for lu in wl:
        for s, n in lu:
            slot_c[n][s] += 1
    own_bad = []
    for r in summ["ownership"]:
        if r["pct"] != round(100.0 * any_c[r["name"]] / N, 2):
            own_bad.append((r["name"], "pct"))
        if r["slots"] != {s: round(100.0 * c / N, 2) for s, c in sorted(slot_c[r["name"]].items(),
                                                                         key=lambda x: _CLASSIC_ORDER.index(x[0]))}:
            own_bad.append((r["name"], "slots"))
        dkp = {k: v for k, v in r["dk_pct"].items()}
        if any_c[r["name"]] and list(dkp.values()) != [round(100.0 * any_c[r["name"]] / N, 2)]:
            own_bad.append((r["name"], "dk_pct", dkp))
    keys = collections.Counter(tuple(sorted(n for _s, n in lu)) for lu in wl)
    cnts = sorted(keys.values(), reverse=True)
    uniq = round(100.0 * sum(c for c in cnts if c == 1) / N, 2)
    coll = sum(c * (c - 1) for c in cnts) / (N * (N - 1))
    hist = {str(k): v for k, v in sorted(collections.Counter(cnts).items())}
    pts_sorted = sorted((p for _r, p, _l in truth["ranked"]), reverse=True) + [0.0]
    pts_sorted.sort(reverse=True)
    sal = sorted(sum(spool[n]["salary"] for _s, n in lu) for lu in wl)
    most = collections.Counter(max(collections.Counter(spool[n]["team"] for _s, n in lu).values()) for lu in wl)
    d = summ["duplicates"]
    by_rank = sorted(E, key=lambda e: e["rank"])
    ck("NF3 the summary equals a brute force over the generator's 600 lineups: every player's share (any slot and "
       "slot by slot) and DraftKings' own %Drafted, the unique-entry share, the copies histogram, the pair collision "
       "and the most-copied build (40 copies), the knots (every listed rank's score), the cash line (the 120th "
       "entry's score), salary used and the most players from one team; the football parts are gone",
       not own_bad and d["unique_entries_pct"] == uniq and d["copies_histogram"] == hist
       and abs(d["distinct_pair_collision"] - coll) < 1e-15 and d["most_copied"][0]["copies"] == 40
       and sorted(d["most_copied"][0]["lineup"]) == sorted(n for _s, n in lineups[0])
       and all(abs(v - sorted((e["points"] for e in E), reverse=True)[r - 1]) < 1e-9 for r, v in summ["rank_points"])
       and summ["points"]["cash_line"] == by_rank[119]["points"]
       and summ["salary"]["mean"] == round(sum(sal) / N, 1) and summ["salary"]["median"] == sal[int(0.5 * N)]
       and summ["salary"]["at_cap_pct"] == round(100.0 * sum(1 for x in sal if x == 50000) / N, 2)
       and summ["shape"]["most_from_one_team_pct"] == {("5+" if k >= 5 else str(k)): round(100.0 * v / N, 2)
                                                         for k, v in sorted(most.items())}
       and "model" not in summ and summ["sport"] == "nba" and summ["final"] is True and summ["kind"] == "classic",
       str((own_bad[:3], d.get("unique_entries_pct"), uniq, summ.get("salary"))))

    # ==== NF4: showdown ==================================================================================
    sdpool = _showdown_pool(rng)
    sdl = [_showdown_lineup(rng, sdpool) for _ in range(150)]
    sdl += [sdl[0]] * 9
    sdtext, sdtruth = _export(rng, sdpool, sdl, showdown=True)
    sdp = SN.parse(sdtext)
    sdspool = SN.pool_from(_dk_players(sdpool))
    sds = SN.summarize(sdp, pool=sdspool, detail=dict(detail, places_paid=30), cid=4343, sha="y")
    sw = sdtruth["with_lu"]
    cpt = collections.Counter(lu[0][1] for lu in sw)
    utl = collections.Counter(n for lu in sw for s, n in lu if s == "UTIL")
    sd_bad = [r["name"] for r in sds["ownership"] if r["cpt_pct"] != round(100.0 * cpt[r["name"]] / len(sw), 2)
              or r["util_pct"] != round(100.0 * utl[r["name"]] / len(sw), 2)]
    fp_ok = all(abs(sdp["fpts"][p["name"]] - p["fpts"]) < 1e-9 for p in sdpool if p["name"] in sdp["fpts"])
    ssal = sorted(int(round(sdspool[lu[0][1]]["salary"] * 1.5)) + sum(sdspool[n]["salary"] for _s, n in lu[1:])
                  for lu in sw)
    split = collections.Counter("-".join(str(v) for v in sorted(collections.Counter(sdspool[n]["team"] for _s, n in lu)
                                                                 .values(), reverse=True)) for lu in sw)
    ck("NF4 a showdown export: captain and UTIL ownership equal the brute force, each player's base points come from "
       "his UTIL row though DraftKings lists him twice (the captain row 1.5x), salary used prices the captain at his "
       "CPT salary, the team split (5-1, 4-2, 3-3) is the lineups', and the most-copied build keys on the captain",
       not sd_bad and fp_ok and sds["kind"] == "showdown" and sds["salary"]["mean"] == round(sum(ssal) / len(ssal), 1)
       and sds["shape"]["team_split_pct"] == {k: round(100.0 * v / len(sw), 2) for k, v in split.most_common()}
       and sds["duplicates"]["most_copied"][0]["copies"] == 10
       and sds["duplicates"]["most_copied"][0]["lineup"][0] == sdl[0][0][1],
       str((sd_bad[:3], fp_ok, sds["salary"], sds["duplicates"]["most_copied"][:1])))

    # ==== NF5: no entrant =================================================================================
    blob = json.dumps(summ) + json.dumps(sds)
    leaked = [h for h in truth["handles"] | sdtruth["handles"] if h in blob]
    planted_key = planted_val = name_ok = False
    try:
        SN.check_no_handles(dict(summ, user="someone"), (), ())
    except SN.HandleLeak:
        planted_key = True
    try:
        SN.check_no_handles(dict(summ, note="synthhandle_3"), truth["handles"], ())
    except SN.HandleLeak:
        planted_val = True
    try:
        SN.check_no_handles({"top": [["PG", "Ari Aaason"]]}, {"Ari Aaason"}, {"Ari Aaason"})
        name_ok = True
    except SN.HandleLeak:
        name_ok = False
    committed_bad = []
    cdir = SN.COMMITTED_DIR
    for fn in sorted(os.listdir(cdir)) if os.path.isdir(cdir) else []:
        if not fn.endswith(".json"):
            continue
        doc = json.load(open(os.path.join(cdir, fn)))
        if fn == "index.json":
            for k, row in doc.items():
                if not os.path.exists(os.path.join(cdir, f"dk_field_nba_{k}.json")):
                    committed_bad.append((fn, k, "no summary file"))
            continue
        try:
            SN.check_no_handles(doc, (), ())
        except SN.HandleLeak as e:
            committed_bad.append((fn, str(e)))
        players = {r["name"] for r in doc.get("ownership") or []}
        for tl in doc.get("top_lineups") or []:
            for _s, nm in tl["lineup"]:
                if nm not in players:
                    committed_bad.append((fn, "top lineup name outside the player table"))
        for m in (doc.get("duplicates") or {}).get("most_copied") or []:
            if any(nm not in players for nm in m["lineup"]):
                committed_bad.append((fn, "most-copied name outside the player table"))
    ck("NF5 no entrant ever: none of the synthetic exports' handles appears in either summary; a summary carrying a "
       "'user' key or a handle's value is refused (HandleLeak); a handle that is also a player's name is a name; and "
       f"every committed NBA summary ({cdir}) carries no forbidden key and no lineup name outside its own player table",
       not leaked and planted_key and planted_val and name_ok and not committed_bad, str((leaked[:3], committed_bad[:3])))

    # ==== NF6: the PC's intake ============================================================================
    import errlog
    notes = []
    with _sandbox() as tmp:
        drop = os.path.join(tmp, "drop")
        os.makedirs(drop)
        with open(os.path.join(drop, "contest-standings-4242.csv"), "w") as f:
            f.write(text)
        with zipfile.ZipFile(os.path.join(drop, "contest-standings-4343.zip"), "w") as z:
            z.writestr("contest-standings-4343.csv", sdtext)
        with open(os.path.join(drop, "contest-standings-5555.csv"), "w") as f:
            f.write(text)
        nfl = ("Rank,EntryId,EntryName,TimeRemaining,Points,Lineup,,Player,Roster Position,%Drafted,FPTS\n"
               "1,1,synthhandle_n (1/1),0,100,QB A RB B RB C WR D WR E WR F TE G FLEX H DST I,,A,QB,10%,20\n")
        with open(os.path.join(drop, "contest-standings-6666.csv"), "w") as f:
            f.write(nfl)
        det = {4242: detail, 4343: dict(detail, draft_group_id=778), 5555: dict(detail, sport="NHL"), 6666: {}}
        pl = {777: _dk_players(pool), 778: _dk_players(sdpool)}
        orig = errlog.note
        errlog.note = lambda code, *a, **k: notes.append(code)
        try:
            w1 = SN.intake(drop_dir=drop, detail_fn=lambda c: det.get(c), players_fn=lambda g: pl.get(g), log=lambda m: None)
            w2 = SN.intake(drop_dir=drop, detail_fn=lambda c: det.get(c), players_fn=lambda g: pl.get(g), log=lambda m: None)
            lst = SN.listing()
            s1, _ts = SN.summary(4242)
            import deep_cache
            badrec, _t = deep_cache.load(SN.BAD)
        finally:
            errlog.note = orig
    ck("NF6 the PC's intake (sandboxed): the classic .csv and the showdown .zip are summarized into the deep store "
       "with their index rows, a second pass reads nothing again, a contest DraftKings files under another sport and "
       "a football export are refused, ledgered STANDNBA-intake and recorded so they are not retried every cycle",
       sorted(w1) == [4242, 4343] and w2 == [] and {r["contest_id"] for r in lst["contests"]} >= {4242, 4343}
       and s1 and s1["entries"] == len(E) and set(badrec or {}) == {"contest-standings-5555.csv",
                                                                    "contest-standings-6666.csv"}
       and notes.count("STANDNBA-intake") == 2, str((w1, w2, notes, sorted(badrec or {}))))

    # ==== NF7: the postgame ==============================================================================
    # a build in nba_dfs.build's shape: the field's most-copied lineup, one more, and one holding an unknown player
    def _row(lu, proj):
        return {"lineup": [{"slot": s, "name": n, "salary": 0, "mean": 1.0} for s, n in lu], "sum_mean": proj,
                "objective": "mean"}
    build = {"lineups": [_row(lineups[0], 250.0), _row(lineups[70], 240.0),
                         _row([("PG", "Nobody Known")] + lineups[1][1:], 230.0)], "ownership": "not modelled yet"}
    pts_map = PG.points_from_export(text)
    pg = PGN.compute(summ, build, detail=detail, points=pts_map, points_source="synthetic")
    fpk = {PG._norm(k): v for k, v in truth["fp"].items()}
    real0 = round(sum(fpk[PG._norm(n)] for _s, n in lineups[0]), 2)
    pl0 = PG.place(real0, summ, detail["payouts"])
    sdbuild = {"lineups": [_row(sdl[0], 200.0)]}
    sdpg = PGN.compute(sds, sdbuild, detail=dict(detail, places_paid=30), pool=_dk_players(sdpool),
                       points=PG.points_from_export(sdtext), points_source="synthetic")
    sfp = {PG._norm(p["name"]): p["fpts"] for p in sdpool}
    sd_real = round(1.5 * sfp[PG._norm(sdl[0][0][1])] + sum(sfp[PG._norm(n)] for _s, n in sdl[0][1:]), 2)
    best_bf = None
    for c in sdpool:
        for combo in itertools.combinations([p for p in sdpool if p is not c], 5):
            sal_ = int(round(c["salary"] * 1.5)) + sum(p["salary"] for p in combo)
            if sal_ > 50000 or len({c["team"]} | {p["team"] for p in combo}) < 2:
                continue
            v = round(1.5 * c["fpts"] + sum(p["fpts"] for p in combo), 4)
            best_bf = v if best_bf is None else max(best_bf, v)
    proj_own = {r["name"]: (r["pct"] or 0) + 5.0 for r in summ["ownership"]}
    pg_own = PGN.compute(summ, None, detail=detail, points=pts_map, projected_own=proj_own)
    L = pg["lineups"]
    ck("NF7 the postgame scores the recommended lineups (nba_dfs.build's shape) on the real points -- the field's "
       f"most-copied build at {real0}, ranked {pl0['rank']} by the knots and paid {pl0['prize']} from DraftKings' "
       "table -- counts a lineup with an unknown player as not scored, matches our build to the field's 40 copies, "
       "says the ownership is 'not modelled yet' (and with a projection given, its misses: every one 5 points "
       "under), scores a showdown captain at 1.5x, finds the showdown's best lineup equal to a brute force over every "
       "captain and five, and says the classic best is not computed",
       L["scored"] == 2 and L["not_scored"] == 1 and any(e["points"] == real0 and e["rank"] == pl0["rank"]
                                                        and e["prize"] == pl0["prize"] for e in L["entries"])
       and L["fees"] == 10.0 and pg["duplication"]["ours"][0]["real_copies"] == 40
       and pg["duplication"]["ours"][1]["real_copies"] is None and "most-copied" in pg["duplication"]["ours"][1]["note"]
       and pg["ownership"]["projected"] == PGN.NOT_MODELLED and "not computed" in pg["best"]["why"]
       and pg_own["ownership"]["mae_pct_points"] == 5.0 and pg_own["lineups"].get("why")
       and sdpg["lineups"]["entries"][0]["points"] == sd_real
       and abs(sdpg["best"]["points"] - best_bf) < 0.006,      # reported to the cent; the search is exact in 1/200ths
       str((L.get("scored"), L.get("not_scored"), pg["duplication"]["ours"][:2], sdpg.get("best"), best_bf)))
    with _sandbox() as tmp:
        drop = os.path.join(tmp, "drop")
        os.makedirs(drop)
        with open(os.path.join(drop, "contest-standings-4242.csv"), "w") as f:
            f.write(text)
        SN.intake(drop_dir=drop, detail_fn=lambda c: detail, players_fn=lambda g: _dk_players(pool), log=lambda m: None)
        t1 = PGN.tick(drop_dir=drop, lineups_fn=lambda dg, kind: build, detail_fn=lambda c: detail,
                      players_fn=lambda g: _dk_players(pool), log=lambda m: None)
        t2 = PGN.tick(drop_dir=drop, lineups_fn=lambda dg, kind: build, detail_fn=lambda c: detail,
                      players_fn=lambda g: _dk_players(pool), log=lambda m: None)
        pgl, _ts = PGN.load(4242)
    ck("NF7 the PC's postgame tick (sandboxed) writes one postgame per summarized contest from the export's player "
       "table, once, and the server's load reads it back; no handle in it",
       t1 == [4242] and t2 == [] and pgl and pgl["lineups"]["scored"] == 2
       and not any(h in json.dumps(pgl) for h in truth["handles"]), str((t1, t2)))

    # ==== NF8: the scan, the ignore rules, the PC's task, the route ================================================
    scan_ok, scan_out = None, ""
    if shutil.which("git") and shutil.which("python3"):
        tmp = tempfile.mkdtemp()
        try:
            env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
            run_ = lambda *a: subprocess.run(list(a), cwd=tmp, capture_output=True, text=True, env=env)   # noqa: E731
            run_("git", "init", "-q")
            os.makedirs(os.path.join(tmp, "scripts"))
            shutil.copy(os.path.join(_ROOT, "scripts", "secret-scan.sh"), os.path.join(tmp, "scripts"))
            files = {"exports/contest-standings-4242.csv": text.encode(), "data/slate_notes.csv": text.encode(),
                     "data/slate.csv.gz": gzip.compress(text.encode())}
            zbuf = io.BytesIO()
            with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("inner.csv", text)
            files["data/renamed_slate.zip"] = zbuf.getvalue()
            for rel, data in files.items():
                os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
                with open(os.path.join(tmp, rel), "wb") as f:
                    f.write(data)
            run_("git", "add", "-A")
            r1 = run_("sh", "scripts/secret-scan.sh")
            run_("git", "rm", "-q", "--cached", *files)
            with open(os.path.join(tmp, "data", "clean.csv"), "w") as f:
                f.write("player,points\nAri,12\n")
            run_("git", "add", "data/clean.csv", "scripts/secret-scan.sh")
            r2 = run_("sh", "scripts/secret-scan.sh")
            scan_out = (r1.stdout + r1.stderr)[-600:] + " || " + (r2.stdout + r2.stderr)[-200:]
            scan_ok = r1.returncode != 0 and all(rel in r1.stdout for rel in files) and r2.returncode == 0
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    ss = open(os.path.join(_ROOT, "scripts", "secret-scan.sh")).read()
    # the credential pattern line, pinned by its sha256: quoting it here would put the historically leaked key
    # prefixes into a staged file, and the scan (rightly) refuses that
    pat_line = next((ln for ln in ss.splitlines() if ln.startswith("PAT=")), "")
    pat_same = __import__("hashlib").sha256(pat_line.encode()).hexdigest() == \
        "882193592a52951cd7b3839960ac69a53887b1879c8ee3d0ca7a55ae96ce39e6"
    gi = open(os.path.join(_ROOT, ".gitignore")).read()
    pcw = open(os.path.join(_ROOT, "pc_worker.py")).read()
    task = pcw[pcw.index("def _task_standings"):pcw.index("def _ship_boards")]
    app_src = open(os.path.join(_ROOT, "app.py")).read()
    route = app_src[app_src.index('@app.route("/api/nba/fields")'):app_src.index('@app.route("/api/dfs/fields")')]
    no_git = "" if scan_ok is not None else "(skipped for a stated reason: git or python3 is not on this machine's path) "
    ck(no_git + "NF8 the pre-commit scan refuses a synthetic NBA export staged by its DraftKings name, renamed with its "
       "header, gzipped and inside a renamed .zip (the zip members are read now), and passes a clean file; its old "
       "patterns all stand; pc-standings-nba/ is ignored but its README; the PC runs the NBA intake and postgame "
       "after football's and apart from them; the route only reads",
       scan_ok is not False and all(p in ss for p in ("*contest-standings*", "EntryId,EntryName", "gzip -dc"))
       and pat_same
       and "pc-standings-nba/*\n!pc-standings-nba/README.txt" in gi
       and os.path.exists(os.path.join(_ROOT, "pc-standings-nba", "README.txt"))
       and task.index("dk_postgame.tick()") < task.index("dk_standings_nba.intake()")
       and 'errlog.note("STANDNBA-task", e)' in task
       and "dk_standings_nba.summary(" in route and "dk_postgame_nba.load(" in route
       and not any(x in route for x in ("intake(", "compute(", "summarize(", "read_text(", "tick(")),
       scan_out)


    # ==== NF9: the away script never writes a small field, and its postgame's handle check is real ================
    import research.nba_fields_build as nfb
    tmp9 = tempfile.mkdtemp()
    try:
        out_d, pg_d = os.path.join(tmp9, "fields"), os.path.join(tmp9, "postgame")
        pool9, lus9 = _classic_set(random.Random(9), n=600)
        small, _t = _export(random.Random(9), pool9, lus9)
        pool10, lus10 = _classic_set(random.Random(10), n=1200)
        big, truth10 = _export(random.Random(10), pool10, lus10)
        live, _t = _export(random.Random(10), pool10, lus10, pmr=12)
        paths = {}
        for name, text in (("small", small), ("big", big), ("live", live)):
            paths[name] = os.path.join(tmp9, f"contest-standings-{ {'small': 9090, 'big': 9191, 'live': 9292}[name]}.csv")
            with open(paths[name], "w") as f:
                f.write(text)
        common = ["--out-dir", out_d, "--postgame-dir", pg_d]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc_small = nfb.main([paths["small"]] + common)
            wrote_small = os.path.exists(out_d) and os.listdir(out_d)
            rc_live = nfb.main([paths["live"]] + common)
            wrote_live = os.path.exists(out_d) and os.listdir(out_d)
            rc_live_dry = nfb.main([paths["live"], "--dry-run"] + common)
            rc_dry = nfb.main([paths["small"], "--dry-run"] + common)
            rc_big = nfb.main([paths["big"]] + common)
        wrote_big = sorted(os.listdir(out_d)) if os.path.exists(out_d) else []
        # the postgame is held to the export's own handles: a postgame that carried one is refused, nothing written
        build_p = os.path.join(tmp9, "build.json")
        with open(build_p, "w") as f:
            f.write('{"lineups": []}')
        leaked_handle = sorted(truth10["handles"])[0]
        saved_compute = PGN.compute
        PGN.compute = lambda *a, **k: {"contest_id": 9191, "note": leaked_handle}
        refused_pg = False
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                nfb.main([paths["big"], "--build", build_p] + common)
        except SN.HandleLeak:
            refused_pg = True
        finally:
            PGN.compute = saved_compute
        pg_written = os.path.exists(pg_d) and os.listdir(pg_d)
    finally:
        shutil.rmtree(tmp9, ignore_errors=True)
    ck("NF9 the away script refuses a field under dk_standings_nba.COMMIT_MIN_ENTRIES (601 entries: exit 2, nothing "
       "written -- a small contest's summary ties its lineups to the owner by elimination) while --dry-run still prints "
       "it; a 1,201-entry field is written with its index row; and the postgame is checked against the export's OWN "
       "handles (a postgame carrying one is refused, nothing written) -- it was checked against none",
       SN.COMMIT_MIN_ENTRIES == 1000 and rc_small == 2 and not wrote_small and rc_dry == 0 and rc_big == 0
       and wrote_big == ["dk_field_nba_9191.json", "index.json"] and refused_pg and not pg_written
       and SN.committable({"entries": 999})[0] is False and SN.committable({"entries": 1000})[0] is True,
       f"{rc_small} {wrote_small} {rc_dry} {rc_big} {wrote_big} {refused_pg} {pg_written}")

    # ==== NF11: a committed field is the field's LAST word (2026-12-22) ===============================================
    fdir = os.path.join(_ROOT, "research", "data", "dk_fields_nba")
    idx_n = json.load(open(os.path.join(fdir, "index.json")))
    docs_n = {f[len("dk_field_nba_"):-len(".json")]: json.load(open(os.path.join(fdir, f)))
              for f in os.listdir(fdir) if f.startswith("dk_field_nba_")}
    bad_n = [c for c, d in docs_n.items() if not d.get("final") or not (idx_n.get(c) or {}).get("final")
             or d["sha256"] != idx_n[c]["sha256"] or d["entries"] != idx_n[c]["entries"]
             or d["points"]["cash_line"] != idx_n[c]["cash_line"]]
    ck("NF11 an export taken while entries still have time remaining is refused by the away script (exit 2, nothing "
       "written; --dry-run still prints it), and every committed NBA field is final with its index row saying the same "
       "file, entries and cash line -- 198863468 was committed on 2026-12-17 from a fourth-quarter copy and stood as "
       "the field's last word for five days: nothing refused it and no guard read the flag",
       rc_live == 2 and not wrote_live and rc_live_dry == 0 and set(docs_n) == set(idx_n) and len(docs_n) >= 8
       and not bad_n, f"{rc_live} {wrote_live} {rc_live_dry} {bad_n} {sorted(set(docs_n) ^ set(idx_n))}")

    # ==== NF10: no workflow publishes the NBA fields (sim-history is public; the small-field rule lives in the away
    # script only -- the review of acc4737, N4) ======================================================================
    wf_dir = os.path.join(_ROOT, ".github", "workflows")
    named = [f for f in sorted(os.listdir(wf_dir)) if f.endswith((".yml", ".yaml"))
             and "/api/nba/fields" in open(os.path.join(wf_dir, f)).read()]
    ck("NF10 no workflow pulls /api/nba/fields to the public data branch: the PC's deep store keeps every field size, "
       "and only the away script refuses a field under COMMIT_MIN_ENTRIES -- a workflow that published the route "
       "would put small contests (lineups tied to the owner by elimination) in public; filter through "
       "dk_standings_nba.committable first", not named, str(named))

if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
