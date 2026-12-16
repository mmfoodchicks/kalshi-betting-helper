"""Guards for the NBA live contest center, part 1 (2026-12-16; nba_contest.py, section CC; the owner's handoff,
Phase 3.1, 3.2, 3.4, 3.5, 3.8).

Every export here is SYNTHETIC, written in DraftKings' column layout (Rank, EntryId, EntryName, TimeRemaining, Points,
Lineup, a blank column, then the player table: Player, Roster Position, %Drafted, FPTS -- the layout
tests/guards_auto_nba_fields.py reproduces from the real files) with made-up handles. No real export is in this
checkout: the word DraftKings writes for a hidden slot is taken to be "LOCKED" and a slot left out of the string is
handled too; both are guarded here, neither is verified against a real live file.

  CC1  the import: the contest id, every entry, the player table kept apart, blanks, the owner's entries by his
       username, live against final, the ZIP and the CSV alike
  CC2  a file is validated before anything is kept: not an export, no entry, no id, two game types, another sport,
       ranks that do not follow the points
  CC3  THE scorer: DraftKings' NBA rules in integer quarter points, equal to the engine's own dk_score, a triple-
       double earning both bonuses; a corrected line REPLACES the earlier one
  CC4  the owner's pasted box score: three shapes, a line that does not read returned unread, a later paste replacing
  CC5  a final export rescored: every entry's total equals DraftKings' own, ranks by the tie rule, EXACT, the gaps
  CC6  a live export: hidden slots are never named or guessed, the rank is RECONSTRUCTED under the stated
       assumption, and a pasted box score laid over re-ranks the field
  CC7  the remaining opportunity: who is ahead, who is within each range behind, what they hold, their hidden
       players, DraftKings' time remaining against the owner's, what each needs -- and no probability anywhere
  CC8  the final grade: points, rank, the prize with ties split, fee and net, duplicates, the projection beside the
       score, and a late-swap counterfactual only with the original lineup
  CC9  privacy: no handle, entry id or username in a snapshot (a leak is refused); the route refuses the automation
       token; no workflow pulls it
  CC10 the PC's intake: several snapshots of one contest in time order, a file read once, an older file never
       replacing a newer snapshot or a final one, a bad file skipped, dk_standings_nba's intake undisturbed; a
       17,647-entry field's snapshot is small and rescored fast

    python3 tests/guards_auto_nba_contest.py      # exits 1 on any failed check
"""
import collections
import csv
import io
import os
import pickle
import random
import shutil
import sys
import tempfile
import time
import zipfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_HEADER = ["Rank", "EntryId", "EntryName", "TimeRemaining", "Points", "Lineup", "", "Player", "Roster Position",
           "%Drafted", "FPTS"]
_ORDER = ("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL")
OWNER = "mmfoodchicks"
CID = 198821701


def _dk(line):
    """DraftKings' NBA rules worked by hand (never the module's code): the reference CC3 holds the scorer to."""
    base = (line["pts"] + 0.5 * line["tpm"] + 1.25 * line["reb"] + 1.5 * line["ast"] + 2 * line["stl"]
            + 2 * line["blk"] - 0.5 * line["tov"])
    tens = sum(1 for k in ("pts", "reb", "ast", "stl", "blk") if line[k] >= 10)
    return base + (1.5 if tens >= 2 else 0.0) + (3.0 if tens >= 3 else 0.0)


def _pool(rng, n=40):
    pool = []
    for i in range(n):
        tpm = rng.randrange(0, 6)
        line = {"pts": 3 * tpm + rng.randrange(0, 28), "reb": rng.randrange(0, 15), "ast": rng.randrange(0, 13),
                "tpm": tpm, "stl": rng.randrange(0, 4), "blk": rng.randrange(0, 4), "tov": rng.randrange(0, 6)}
        pool.append({"name": f"Player {chr(65 + i // 26)}{chr(97 + i % 26)}{chr(97 + (i * 7) % 26)}son",
                     "pos": _ORDER[i % 5], "line": line, "fp": _dk(line), "game": i % 4})
    return pool


def _lineups(rng, pool, n, dupes=12):
    lus = []
    for _ in range(n - dupes):
        lus.append([p["name"] for p in rng.sample(pool, 8)])
    for _ in range(dupes):
        lus.append(list(lus[rng.randrange(0, 20)]))
    rng.shuffle(lus)
    return lus


def _export(lineups, pool, started=None, mask="word", mine=(), blanks=(), handle_extra=None):
    """(csv text, truth) for these classic lineups: `started` = the games already locked (None = all, a FINAL
    export); a player of a game not started is hidden ("LOCKED", or the slot left out with mask="omit") and scores
    0 so far. truth: {"points": [...], "rank": [...], "handles", "entry_ids"}."""
    fp = {p["name"]: p["fp"] for p in pool}
    game = {p["name"]: p["game"] for p in pool}
    final = started is None
    live = (lambda nm: final or game[nm] in started)
    pts, txts, trs = [], [], []
    for i, lu in enumerate(lineups):
        if i in blanks:
            pts.append(0.0)
            txts.append("")
            trs.append(0 if final else 384)
            continue
        pts.append(sum(fp[nm] for nm in lu if live(nm)))
        cells = []
        for s, nm in zip(_ORDER, lu):
            if live(nm):
                cells.append(f"{s} {nm}")
            elif mask == "word":
                cells.append(f"{s} LOCKED")
        txts.append(" ".join(cells))
        trs.append(0 if final else 48 * sum(1 for nm in lu if not live(nm)) + 12 * sum(1 for nm in lu if live(nm)
                                                                                         and game[nm] == max(started)))
    rank = [1 + sum(1 for q in pts if q > p) for p in pts]
    held = collections.Counter(nm for i, lu in enumerate(lineups) if i not in blanks for nm in lu if live(nm))
    n_lu = len(lineups) - len(blanks)
    table = [[p["name"], p["pos"], f"{100.0 * held[p['name']] / n_lu:.2f}%", f"{p['fp']:g}"]
             for p in pool if held[p["name"]]]
    order = sorted(range(len(lineups)), key=lambda i: (rank[i], i))
    rows = [_HEADER]
    handles, ids = set(), []
    mine = list(mine)
    for k, i in enumerate(order):
        if i in mine:
            h = f"{OWNER} ({mine.index(i) + 1}/{len(mine)})"
        else:
            u = (handle_extra if (handle_extra and i == 0) else f"synthhandle_{i % 53}")
            handles.add(u)
            h = f"{u} (1/3)" if i % 5 == 0 else u
        ids.append(str(4000000000 + i))
        rows.append([str(rank[i]), ids[-1], h, str(trs[i]), f"{pts[i]:g}", txts[i], ""]
                    + (table[k] if k < len(table) else ["", "", "", ""]))
    for extra in table[len(order):]:
        rows.append(["", "", "", "", "", "", ""] + extra)
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows(rows)
    return buf.getvalue(), {"points": pts, "rank": rank, "handles": handles, "entry_ids": ids, "fp": fp, "game": game}


def _walk(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield ("key", str(k))
            yield from _walk(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _walk(v)
    elif isinstance(x, str):
        yield ("str", x)
    elif isinstance(x, (int, float)) and not isinstance(x, bool):
        yield ("num", x)


def run(ck):
    for fn in (_import_checks, _scorer_checks, _paste_checks, _final_checks, _showdown_checks, _live_checks, _grade_checks,
               _privacy_checks, _intake_checks):
        try:
            fn(ck)
        except Exception as e:
            import traceback
            ck(f"CC {fn.__name__} (the checks raised)", False,
               f"{type(e).__name__}: {e} " + traceback.format_exc()[-1100:])


def _fixture(seed=3, n=300):
    rng = random.Random(seed)
    pool = _pool(rng)
    lus = _lineups(rng, pool, n)
    mine = [17, 101, 240]
    lus[101] = list(lus[17][:6]) + [pool[38]["name"], pool[39]["name"]]
    blanks = {55, 56}
    return rng, pool, lus, mine, blanks


def _import_checks(ck):
    import dk_standings as S
    import nba_contest as C
    rng, pool, lus, mine, blanks = _fixture()
    text, truth = _export(lus, pool, mine=mine, blanks=blanks)
    live_text, ltruth = _export(lus, pool, started={0, 1}, mine=mine, blanks=blanks)
    tmp = tempfile.mkdtemp(prefix="nbacon_")
    try:
        zp = os.path.join(tmp, f"contest-standings-{CID}.zip")
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(f"contest-standings-{CID}.csv", "﻿" + text)
        cp = os.path.join(tmp, f"contest-standings-{CID} (1).csv")
        with open(cp, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        zt, zsha = S.read_text(zp)
        ct, csha = S.read_text(cp)
        ids = (S.contest_id(os.path.basename(zp)), S.contest_id(os.path.basename(cp)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    P = C.read_export(zt)
    Pc = C.read_export(ct)
    L = C.read_export(live_text)
    snap = C.snapshot(P, ids[0], sha=zsha, username=OWNER.upper())
    order = sorted(range(len(lus)), key=lambda i: (truth["rank"][i], i))
    same = all(e["rank"] == truth["rank"][i] and abs(e["points"] - truth["points"][i]) < 1e-9
               and ((e["lineup"] is None) == (i in blanks))
               and (e["lineup"] is None or [nm for _s, nm in e["lineup"]] == lus[i])
               for e, i in zip(P["entries"], order))
    mine_ok = sorted((m["k"], m["of"], m["rank"]) for m in snap["mine"]) == sorted(
        (k + 1, 3, truth["rank"][i]) for k, i in enumerate(mine))
    held = collections.Counter(nm for i, lu in enumerate(lus) if i not in blanks for nm in lu)
    tab_ok = (set(P["table"]) == set(held) and all(
        abs(P["table"][p["name"]]["fpts"] - p["fp"]) < 1e-9 and list(P["table"][p["name"]]["slots"]) == [p["pos"]]
        for p in pool if held[p["name"]]))
    ck("CC1 the import reads DraftKings' ZIP (BOM and all) and the CSV inside alike: the contest id from the file's "
       "name, EVERY entry (its rank, points and lineup in DraftKings' slot order), a blank lineup as a blank entry, "
       "the player table (roster position, %Drafted, FPTS) kept apart from the standings, the owner's three entries "
       "found by his username whatever its case and kept by their (k/n) number; an export whose every time "
       "remaining is 0 is FINAL and one taken during the games is not",
       [int(x) for x in ids] == [CID, CID] and zt == ct and zsha != csha and len(P["entries"]) == len(lus) == 300 and same
       and P["kind"] == "classic" and P["final"] is True and L["final"] is False and Pc["entries"] == P["entries"]
       and mine_ok and snap["owner_found"] and snap["report"]["blank"] == 2 and snap["entries"] == 300 and tab_ok
       and snap["report"]["masked_slots"] == 0 and sum(r["n"] for r in snap["rows"]) == 300,
       str((ids, len(P["entries"]), same, mine_ok, tab_ok, snap["report"])))

    # ---- CC2 validation ----------------------------------------------------------------------------------------
    def refused(fn):
        try:
            fn()
            return None
        except ValueError as e:
            return str(e)
    rows = list(csv.reader(text.splitlines()))
    def dump(rs):
        b = io.StringIO()
        csv.writer(b, lineterminator="\r\n").writerows(rs)
        return b.getvalue()
    swapped = [list(r) for r in rows]
    for r in swapped[1:40]:
        r[0] = str(300 - int(r[0]))
    nfl = dump([_HEADER] + [[str(i + 1), str(i), f"h{i}", "0", str(200 - i),
                             "QB A B RB C D RB E F WR G H WR I J WR K L TE M N FLEX O P DST Q", "", "", "", "", ""]
                            for i in range(20)])
    sd_rows = [list(r) for r in rows]
    for r in sd_rows[1:60]:
        r[5] = "CPT Player Aaason UTIL Player Abhson UTIL Player Acoson UTIL Player Advson UTIL Player Aecson UTIL Player Afjson"
    res = {"header": refused(lambda: C.read_export("Rank,Name\n1,x\n")),
           "empty": refused(lambda: C.validate(C.read_export(dump([_HEADER])), CID)),
           "no_id": refused(lambda: C.validate(P, None)),
           "ranks": refused(lambda: C.validate(C.read_export(dump(swapped)), CID)),
           "sport": refused(lambda: C.validate(C.read_export(nfl), CID)),
           "mixed": refused(lambda: C.validate(C.read_export(dump(sd_rows)), CID)),
           "good": refused(lambda: C.validate(P, CID))}
    ck("CC2 a file is validated before anything is kept of it: a file that is not a standings export, one with no "
       "entry, no contest id, ranks that do not follow the points under DraftKings' tie rule (rank = 1 + the entries "
       "strictly ahead), another sport's lineups, and classic and showdown lineups in one file are each refused "
       "with the reason; the real shape passes",
       res["good"] is None and all(res[k] for k in ("header", "empty", "no_id", "ranks", "sport", "mixed"))
       and "tie rule" not in (res["ranks"] or "x") and "ranks do not follow" in res["ranks"]
       and "no NBA lineup" in res["sport"] and "classic and showdown" in res["mixed"], str(res))


def _scorer_checks(ck):
    import nba_contest as C
    import nba_dfs_proj as X
    hand = [({"pts": 20, "reb": 5, "ast": 4, "tpm": 2, "stl": 1, "blk": 0, "tov": 3}, 33.75),
            ({"pts": 22, "reb": 11, "ast": 4, "tpm": 0, "stl": 0, "blk": 1, "tov": 2}, 44.25),      # a double-double
            ({"pts": 30, "reb": 12, "ast": 10, "tpm": 3, "stl": 2, "blk": 1, "tov": 4}, 70.0),      # both bonuses: 4.5
            ({"pts": 0, "reb": 0, "ast": 0, "tpm": 0, "stl": 0, "blk": 0, "tov": 3}, -1.5),
            ({"pts": 9, "reb": 10, "ast": 10, "tpm": 3, "stl": 0, "blk": 0, "tov": 0}, 39.5)]       # reb + ast only
    ok_hand = all(C.score_q(ln) == int(v * 4) and _dk(ln) == v for ln, v in hand)
    rng = random.Random(9)
    ok_rand = True
    for _ in range(2000):
        tpm = rng.randrange(0, 12)
        ln = {"pts": 3 * tpm + rng.randrange(0, 50), "reb": rng.randrange(0, 25), "ast": rng.randrange(0, 20),
              "tpm": tpm, "stl": rng.randrange(0, 12), "blk": rng.randrange(0, 12), "tov": rng.randrange(0, 10)}
        q = C.score_q(ln)
        ok_rand = ok_rand and isinstance(q, int) and q == _dk(ln) * 4 == X.dk_score(ln) * 4

    def bad(ln):
        try:
            C.score_q(ln)
            return False
        except ValueError:
            return True
    refusals = (bad({"pts": 10.5}), bad({"pts": -1}), bad({"pts": 5, "tpm": 2}), bad({"pts": True}), bad([1, 2]))
    # a statistical correction: a block credited, then taken away by the official box
    t = C.BoxTable()
    first = {"pts": 18, "reb": 9, "ast": 3, "tpm": 2, "stl": 1, "blk": 3, "tov": 2}
    q1 = t.put("Some One Jr.", line=first, source="pasted", ts=1.0)
    q2 = t.put("some one", line=dict(first, blk=2), source="pasted", ts=2.0)
    q3 = t.put("Some One", line=dict(first, blk=2), source="pasted", ts=3.0)
    q4 = t.put("Some One", fpts=40.25, source="dk", ts=4.0)
    ck("CC3 THE DraftKings NBA scorer, in integer quarter points: point 1, made three +0.5, rebound 1.25, assist 1.5, "
       "steal 2, block 2, turnover -0.5, double-double +1.5 and triple-double +3 MORE (a triple-double earns 4.5), "
       "over points, rebounds, assists, steals, blocks -- hand-worked lines, and 2,000 random lines equal to the "
       "rules worked by hand AND to the engine's own nba_dfs_proj.dk_score (one scorer: the center wraps it); a "
       "fractional, negative or boolean count, or more threes than the points allow, is refused. A corrected line "
       "REPLACES the earlier one: a block credited and then removed leaves exactly 2 points fewer, the same paste "
       "twice changes nothing, one line a player is held",
       ok_hand and ok_rand and all(refusals) and q1 - q2 == 8 and q3 == q2 and q4 == 161 and len(t.rows) == 1
       and t.points_q() == {"some one": 161} and t.rows["some one"]["source"] == "dk",
       str((ok_hand, ok_rand, refusals, q1, q2, q3, q4, len(t.rows))))


def _paste_checks(ck):
    import nba_contest as C
    a = C.parse_box("Player\tMIN\tPTS\tREB\tAST\tSTL\tBLK\tTO\t3PT\n"
                    "Nikola Jokic\t34\t30\t12\t10\t2\t1\t4\t3-7\n"
                    "Jamal Murray\t36\t22\t3\t6\t1\t0\t2\t4\n"
                    "Broken Row\t10\n", source="a box score site", ts=100.0)
    b = C.parse_box("Aaron Gordon: 14 pts, 7 reb, 2 ast, 1 stl, 0 blk, 1 to, 2 3pm\n"
                    "Peyton Watson 12.75\n"
                    "Christian Braun: 9 pts and a dunk\n"
                    "Nikola Jokic: 30 pts, 12 reb, 10 ast, 2 stl, 0 blk, 4 to, 3 3pm\n", source="pasted", ts=200.0,
                    table=a["table"])
    T = b["table"]
    c = C.parse_box("name,fpts\nJamal Murray,41.5\n", table=T)
    ck("CC4 the owner's pasted box score, three shapes: a tab (or comma, or '|') table with a header (a made-"
       "attempted '3-7' reads as 3 made; minutes are read past), 'Name: 14 pts, 7 reb ...' lines, and 'Name 12.75' "
       "fantasy points. A row with the wrong number of cells and a line with words that are not stats are returned "
       "UNREAD, never half-read; a later paste of a player replaces his line (the block that came off: 70.0 -> 68.0) "
       "and each line keeps its source and time",
       a["read"] == 2 and a["unread"] == ["Broken Row\t10"] and b["read"] == 3
       and b["unread"] == ["Christian Braun: 9 pts and a dunk"]
       and a["table"] is T and T.rows["nikola jokic"]["q"] == 272 and T.rows["nikola jokic"]["ts"] == 200.0
       and T.rows["aaron gordon"]["q"] == C.score_q({"pts": 14, "reb": 7, "ast": 2, "stl": 1, "blk": 0, "tov": 1,
                                                     "tpm": 2})
       and T.rows["peyton watson"] == {"name": "Peyton Watson", "line": None, "q": 51, "kind": "fpts",
                                       "source": "pasted", "ts": 200.0}
       and c["read"] == 1 and T.rows["jamal murray"]["q"] == 166 and len(T.rows) == 4,
       str((a["read"], a["unread"], b["read"], b["unread"], {k: v["q"] for k, v in T.rows.items()})))


def _brute(lus, blanks, pts_of):
    """Each entry's total and DraftKings rank, worked directly."""
    tot = [0.0 if i in blanks else sum(pts_of(nm) for nm in lu) for i, lu in enumerate(lus)]
    return tot, [1 + sum(1 for q in tot if q > p) for p in tot]


def _final_checks(ck):
    import nba_contest as C
    rng, pool, lus, mine, blanks = _fixture()
    text, truth = _export(lus, pool, mine=mine, blanks=blanks)
    detail = {"name": "NBA $5 Synthetic", "entry_fee": 5.0, "places_paid": 60, "sport": "NBA",
              "payouts": [{"from": 1, "to": 1, "prize": 100.0}, {"from": 2, "to": 5, "prize": 40.0},
                          {"from": 6, "to": 60, "prize": 10.0}]}
    snap = C.snapshot(C.read_export(text), CID, sha="s1", username=OWNER, detail=detail)
    R = C.reconstruct(snap)
    tot, rank = truth["points"], truth["rank"]
    srt = sorted(tot, reverse=True)
    N = len(lus)
    ok = R["rank_kind"] == "EXACT" and R["assumption"] is None and R["why_not_exact"] is None
    ok = ok and R["check"]["match_dk_points"] == R["check"]["fully_known_entries"] == N - len(blanks)
    marks = R["field"]["marks"]
    ok = ok and marks == {"first": srt[0], "top10": srt[9], "top100": srt[99], "top1pct": srt[2], "cash": srt[59]}
    rows = {m["entry"]: m for m in R["mine"]}
    per = []
    for k, i in enumerate(mine):
        m = rows[k + 1]
        tied = sum(1 for q in tot if q == tot[i]) - 1
        dup = sum(1 for j, lu in enumerate(lus) if j != i and j not in blanks and sorted(lu) == sorted(lus[i]))
        per.append(m["points"] == tot[i] and m["rank"] == rank[i] == m["export"]["rank"] and m["tied_with"] == tied
                   and m["duplicates"] == dup and m["field"] == N
                   and abs(m["beats_pct"] - round(100.0 * sum(1 for q in tot if q < tot[i]) / (N - 1), 2)) < 1e-9
                   and m["gaps"] == {"first": max(0, srt[0] - tot[i]), "top10": max(0, srt[9] - tot[i]),
                                     "top100": max(0, srt[99] - tot[i]), "top1pct": max(0, srt[2] - tot[i]),
                                     "cash": max(0, srt[59] - tot[i])}
                   and [x["player"] for x in m["lineup"]] == lus[i] and m["hidden_slots"] == 0
                   and m["ahead"]["entries"] == rank[i] - 1)
    no_pay = C.reconstruct(C.snapshot(C.read_export(text), CID, sha="s1", username=OWNER))
    ck("CC5 a FINAL export rescored from its own player table: every entry with a lineup totals exactly what "
       "DraftKings' Points column says (the check counts them), each of the owner's entries has DraftKings' rank by "
       "the tie rule (tied entries share the best rank), the count tied with it, its exact duplicates, the share "
       "of the field it beats and the gaps to 1st, 10th, 100th, the top 1% and the cash line -- each equal to a "
       "direct count -- and the rank is EXACT. Without the contest's payout table the cash line is 'unknown', "
       "never a guess",
       ok and all(per) and len(per) == 3 and no_pay["field"]["marks"]["cash"] is None
       and "unknown" in no_pay["field"]["cash_line"] and no_pay["mine"][0]["gaps"]["cash"] is None
       and no_pay["mine"][0]["cash_line_known"] is False,
       str((ok, per, marks, [srt[0], srt[9], srt[99], srt[2], srt[59]], R["check"])))
    _opportunity_checks(ck, C, snap, R, lus, blanks, mine, tot)


def _showdown_checks(ck):
    import nba_contest as C
    rng = random.Random(21)
    pool = _pool(rng, 14)
    fp = {p["name"]: p["fp"] for p in pool}
    lus = [[p["name"] for p in rng.sample(pool, 6)] for _ in range(120)]
    lus[7] = list(lus[3])                                  # the same captain and five: an exact duplicate
    lus[8] = [lus[3][1], lus[3][0]] + lus[3][2:]           # the same six, another captain: NOT a duplicate --
    fp[lus[3][1]] = fp[lus[3][0]]                          # even when the two score alike and the totals are equal
    pts = [1.5 * fp[lu[0]] + sum(fp[nm] for nm in lu[1:]) for lu in lus]
    rank = [1 + sum(1 for q in pts if q > p) for p in pts]
    cpt = collections.Counter(lu[0] for lu in lus)
    utl = collections.Counter(nm for lu in lus for nm in lu[1:])
    table = [[nm, "CPT", f"{100.0 * c / 120:.2f}%", f"{1.5 * fp[nm]:g}"] for nm, c in cpt.items()] + [
        [nm, "UTIL", f"{100.0 * c / 120:.2f}%", f"{fp[nm]:g}"] for nm, c in utl.items()]
    rows = [_HEADER]
    for k, i in enumerate(sorted(range(120), key=lambda i: (rank[i], i))):
        h = f"{OWNER} (1/1)" if i == 3 else f"sdhandle_{i}"
        rows.append([str(rank[i]), str(5000000000 + i), h, "0", f"{pts[i]:g}",
                     "CPT " + lus[i][0] + " " + " ".join("UTIL " + nm for nm in lus[i][1:]), ""]
                    + (table[k] if k < len(table) else ["", "", "", ""]))
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows(rows)
    snap = C.snapshot(C.read_export(buf.getvalue()), CID, sha="sd", username=OWNER)
    R = C.reconstruct(snap)
    me = R["mine"][0]
    eighths = sum(1 for p in pts if (p * 8) == int(p * 8) and (p * 4) != int(p * 4))
    ck("CC5b a Showdown export: the captain is 1.5x (kept in eighths of a point, so a captain's 30.25 x 1.5 = 45.375 "
       "is exact), the player table's two rows a man (CPT at 1.5x, UTIL) give ONE base score, every entry's total "
       "equals DraftKings' own, the owner's rank is the tie rule's, and a duplicate is the same captain AND the same "
       "five -- the same six under another captain is another lineup",
       snap["kind"] == "showdown" and snap["slots"] == ["CPT"] + ["UTIL"] * 5 and R["rank_kind"] == "EXACT"
       and R["check"]["match_dk_points"] == 120 and me["points"] == pts[3] and me["rank"] == rank[3]
       and me["duplicates"] == 1 and me["tied_with"] >= 2 and me["lineup"][0]["slot"] == "CPT"
       and me["lineup"][0]["points"] == 1.5 * fp[lus[3][0]] and eighths > 5,
       str((snap["kind"], R["rank_kind"], R["check"], me["points"], pts[3], me["rank"], rank[3], me["duplicates"],
            eighths)))


def _opportunity_checks(ck, C, snap, R, lus, blanks, mine, tot):
    me = next(m for m in R["mine"] if m["entry"] == 1)
    i = mine[0]
    t = tot[i]
    ahead = [j for j in range(len(lus)) if tot[j] > t]
    own = collections.Counter(nm for j in ahead if j not in blanks for nm in set(lus[j]))
    want_own = sorted(((nm, round(100.0 * c / len(ahead), 1)) for nm, c in own.items()), key=lambda x: -x[1])[:15]
    got_own = [(o["player"], o["pct"]) for o in me["ahead"]["ownership"]]
    rng_ok = all(me["behind"][f"{rg:g}"]["entries"] == sum(1 for j in range(len(lus)) if t - rg <= tot[j] < t)
                 for rg in C.RANGES)
    cl = me["behind"]["10"]["closest"]
    close_ok = (cl and all(r["to_tie"] is not None and 0 < r["to_tie"] <= 10 and r["lead"] is None
                           and r["hidden_slots"] in (0, None) for r in cl)
                and cl == sorted(cl, key=lambda r: r["to_tie"])
                and all(r["lead"] > 0 and r["to_tie"] is None for r in me["ahead"]["closest"]))
    wide = C.reconstruct(snap, ranges=(1.0, 50.0))["mine"][0]["behind"]
    bad_keys = [s for kind, s in _walk(R) if kind == "key" and any(w in s.lower() for w in ("prob", "chance", "odds"))
                and s != "probability"]
    ck("CC7 the remaining opportunity for one of the owner's entries: the entries ahead (their count is his rank - 1) "
       "and who they hold (ownership among them, the 15 most held, each equal to a direct count); the entries "
       "within 5, 10 and 20 points behind (the ranges are the caller's: 1 and 50 give two other counts), the "
       "closest of them first, each with what it needs to tie; DraftKings' time remaining compared with his own and "
       "said to be the games' minutes, not court minutes; and NO probability: the answer carries the sentence that "
       "none is given and no figure under any such name",
       me["ahead"]["entries"] == len(ahead) and sorted(got_own, key=lambda x: (-x[1], x[0])) == sorted(
           want_own, key=lambda x: (-x[1], x[0])) and rng_ok and close_ok and set(wide) == {"1", "50"}
       and wide["50"]["entries"] >= me["behind"]["20"]["entries"] >= me["behind"]["10"]["entries"]
       and not bad_keys and R["probability"] == C.NO_PROB and "not the minutes they will play" in R["time_note"]
       and sum(me["ahead"]["time_remaining_vs_mine"].values()) == len(ahead),
       str((me["ahead"]["entries"], len(ahead), got_own[:3], want_own[:3], rng_ok, close_ok, bad_keys)))


def _live_checks(ck):
    import nba_contest as C
    rng, pool, lus, mine, blanks = _fixture()
    started = {0, 1}
    out = {}
    for mask in ("word", "omit"):
        text, truth = _export(lus, pool, started=started, mask=mask, mine=mine, blanks=blanks)
        snap = C.snapshot(C.read_export(text), CID, sha=mask, username=OWNER)
        out[mask] = (snap, C.reconstruct(snap), truth)
    snap, R, truth = out["word"]
    game = truth["game"]
    hidden_total = sum(1 for i, lu in enumerate(lus) if i not in blanks for nm in lu if game[nm] not in started)
    named = set(snap["players"])
    me = next(m for m in R["mine"] if m["entry"] == 1)
    i = mine[0]
    hid_me = [game[nm] not in started for nm in lus[i]]
    same = (out["omit"][1]["mine"] == R["mine"] and out["omit"][0]["rows"] == snap["rows"]
            and out["omit"][0]["report"] == snap["report"])
    # the owner pastes the box of game 1 a quarter later: every player of it has 3 more points, one loses a block
    fp = truth["fp"]
    g1 = [p for p in pool if p["game"] == 1 and p["name"] in named]
    paste = "\n".join(f"{p['name']} {fp[p['name']] + 3 - (2 if k == 0 else 0):g}" for k, p in enumerate(g1))
    V = C.reconstruct(snap, points=C.parse_box(paste)["table"].points_q())
    now = (lambda nm: 0.0 if game[nm] not in started else fp[nm] + (0 if game[nm] != 1 else (3 - (2 if nm == g1[0]["name"] else 0))))
    tot, rank = _brute(lus, blanks, now)
    v_ok = all(next(m for m in V["mine"] if m["entry"] == k + 1)["points"] == tot[j]
               and next(m for m in V["mine"] if m["entry"] == k + 1)["rank"] == rank[j] for k, j in enumerate(mine))
    ck("CC6 a LIVE export: a slot DraftKings hides (the word LOCKED, or the slot left out of the string -- both give "
       "the same snapshot) is a hidden slot, never a player: no hidden player is named anywhere in the snapshot, "
       "the owner's own hidden slots show as hidden, and the rank is RECONSTRUCTED under the stated assumption with "
       "the count of entries and slots hidden -- never EXACT. The totals on what has been played still equal "
       "DraftKings' own Points. A pasted box score laid over (three points each to one game's players, one of them "
       "two fewer for a block taken away) re-ranks the whole field: the owner's points and ranks equal a direct "
       "recount",
       R["rank_kind"] == "RECONSTRUCTED" and "hidden slot" in R["assumption"] and snap["final"] is False
       and R["why_not_exact"]["hidden_slots"] == hidden_total == snap["report"]["masked_slots"] and hidden_total > 500
       and not any(game[nm] not in started for nm in named) and "LOCKED" not in named
       and [x["player"] for x in me["lineup"]] == [None if h else nm for h, nm in zip(hid_me, lus[i])]
       and me["hidden_slots"] == sum(hid_me) and me["points"] == truth["points"][i] and me["rank"] == truth["rank"][i]
       and R["check"]["fully_known_entries"] == R["check"]["match_dk_points"] and same
       and "laid over" in V["points_source"] and v_ok and V["rank_kind"] == "RECONSTRUCTED"
       and any(r["hidden_slots"] for g in me["behind"].values() for r in g["closest"])
       and all((r["per_hidden_player"] is None) == (not r["hidden_slots"])
               for g in me["behind"].values() for r in g["closest"]),
       str((R["rank_kind"], R["why_not_exact"], hidden_total, same, v_ok, me["hidden_slots"], sum(hid_me))))


def _grade_checks(ck):
    import nba_contest as C
    rng, pool, lus, mine, blanks = _fixture()
    text, truth = _export(lus, pool, mine=mine, blanks=blanks)
    pay = [{"from": 1, "to": 1, "prize": 100.0}, {"from": 2, "to": 5, "prize": 40.0}, {"from": 6, "to": 60, "prize": 10.0}]
    detail = {"name": "NBA $5 Synthetic", "entry_fee": 5.0, "places_paid": 60, "payouts": pay}
    snap = C.snapshot(C.read_export(text), CID, sha="f", username=OWNER, detail=detail)
    fp = truth["fp"]
    proj = {nm: {"mean": fp[nm] - 2.0, "ts": 1000.0 + k} for k, nm in enumerate(fp)}
    orig = list(lus[mine[0]])
    orig[7] = next(p["name"] for p in pool if p["name"] not in lus[mine[0]])
    G = C.final_grade(snap, projections=proj, original={1: orig})
    tot, rank = truth["points"], truth["rank"]
    per = []
    for k, i in enumerate(mine):
        g = next(x for x in G["entries"] if x["entry"] == k + 1)
        tied = sum(1 for q in tot if q == tot[i])
        prize = round(sum(next((p["prize"] for p in pay if p["from"] <= r <= p["to"]), 0.0)
                          for r in range(rank[i], rank[i] + tied)) / tied, 2)
        per.append(g["points"] == tot[i] and g["rank"] == rank[i] and g["tied_with"] == tied - 1 and g["prize"] == prize
                   and g["net"] == round(prize - 5.0, 2) and g["entry_fee"] == 5.0
                   and abs(g["projection"]["points"] - (tot[i] - 16.0)) < 1e-6 and abs(g["projection"]["error"] - 16.0) < 1e-6
                   and g["projection"]["made_ts"] == 1000.0 and all(abs(p["error"] - 2.0) < 1e-9 for p in g["players"]))
    g1 = next(x for x in G["entries"] if x["entry"] == 1)
    o_pts = sum(fp[nm] for nm in orig)
    live_text, _t = _export(lus, pool, started={0}, mine=mine, blanks=blanks)
    bare = C.final_grade(C.snapshot(C.read_export(text), CID, sha="f", username=OWNER))
    # a tie across the 5th / 6th place boundary pays the average of the two prizes
    split = C._prize(5, 2, pay)
    ck("CC8 the final grade of each of the owner's entries: DraftKings' points and rank, the count tied, the prize "
       "from the contest's payout table with the tied places' prizes SPLIT as DraftKings splits them (two tied at "
       "5th over a 40 / 10 boundary: 25 each), the fee and the net, exact duplicates, and the pregame projection "
       "beside the real score with each player's error and the projection's own time. A late-swap counterfactual "
       "is computed only when the ORIGINAL lineup is given (its points on the final scores and the rank they would "
       "have had); without it the grade says an export cannot supply it. A live snapshot has no final grade; "
       "without a payout table the prize and the net are unknown, never guessed",
       all(per) and len(per) == 3 and split == 25.0
       and abs(g1["late_swap"]["original_points"] - o_pts) < 1e-9
       and g1["late_swap"]["original_rank"] == 1 + sum(1 for q in tot if q > o_pts)
       and abs(g1["late_swap"]["change"] - (tot[mine[0]] - o_pts)) < 1e-6
       and "give the original lineup" in next(x for x in G["entries"] if x["entry"] == 2)["late_swap"]["why"]
       and C.final_grade(C.snapshot(C.read_export(live_text), CID, sha="l", username=OWNER)) is None
       and bare["entries"][0]["prize"] is None and bare["entries"][0]["net"] is None
       and "unknown" in bare["entries"][0]["payout_note"] and bare["entries"][0]["projection"]["points"] is None,
       str((per, split, g1["late_swap"], o_pts)))


def _privacy_checks(ck):
    import dk_standings_nba as SN
    import nba_contest as C
    rng, pool, lus, mine, blanks = _fixture()
    text, truth = _export(lus, pool, started={0, 1}, mine=mine, blanks=blanks)
    snap = C.snapshot(C.read_export(text), CID, sha="p", username=OWNER,
                      detail={"name": "NBA $5 Synthetic", "entry_fee": 5.0})
    R = C.reconstruct(snap)
    strs = {s for kind, s in list(_walk(snap)) + list(_walk(R)) if kind == "str"}
    keys = {s.lower() for kind, s in _walk(snap) if kind == "key"}
    nums = {int(x) for kind, x in list(_walk(snap)) + list(_walk(R)) if kind == "num" and float(x) == int(x)}
    leak = [h for h in truth["handles"] | {OWNER} if any(h.lower() in s.lower() for s in strs)]
    # a handle spelled like a player is a player's name (never a leak); one hiding in the contest's name is refused
    p0 = pool[0]["name"]
    t2, _tr = _export(lus, pool, mine=mine, blanks=blanks, handle_extra=p0)
    ok_name = C.snapshot(C.read_export(t2), CID, sha="q", username=OWNER) is not None
    try:
        C.snapshot(C.read_export(text), CID, sha="r", username=OWNER, detail={"name": "synthhandle_7"})
        refused = False
    except SN.HandleLeak:
        refused = True
    wf_dir = os.path.join(_ROOT, ".github", "workflows")
    named = [f for f in sorted(os.listdir(wf_dir)) if f.endswith((".yml", ".yaml"))
             and any(w in open(os.path.join(wf_dir, f), encoding="utf-8").read()
                     for w in ("/api/nba/contest", "nba_contest"))]
    import app as A
    cl = A.app.test_client()
    tok = cl.get("/api/nba/contest", headers={"X-Sim-Token": "anything"})
    tokp = cl.post("/api/nba/contest", json={"cid": CID}, headers={"X-Sim-Token": "anything"})
    src = open(os.path.join(_ROOT, "app.py"), encoding="utf-8").read()
    route = src[src.index('@app.route("/api/nba/contest"'):src.index('@app.route("/api/dfs/fields")')]
    gi = open(os.path.join(_ROOT, ".gitignore"), encoding="utf-8").read()
    ck("CC9 privacy: a snapshot and everything rescored from it hold no entrant's handle, not the owner's username, "
       "no entry id and no forbidden key (user, entry name, entry id) -- competitors are anonymous rows; a handle "
       "that is also a player's name is a player's name, and a handle anywhere a name is kept is REFUSED "
       "(HandleLeak), nothing saved. The route answers nothing to the automation token (403 on its presence, GET "
       "and POST), reads the deep store only and fetches nothing; no workflow names the route or the module (the "
       "data branch is public); the drop folder is gitignored",
       not leak and not (keys & set(SN.FORBIDDEN_KEYS)) and not (nums & {int(x) for x in truth["entry_ids"]})
       and ok_name and refused and tok.status_code == 403 and tokp.status_code == 403 and not named
       and "_nba_contest_owner_only() or _locked(" in route and "dk." not in route and "requests" not in route
       and "pc-standings-nba/*" in gi,
       str((leak, keys & set(SN.FORBIDDEN_KEYS), ok_name, refused, tok.status_code, tokp.status_code, named)))


def _intake_checks(ck):
    import deep_cache
    import dk_standings_nba as SN
    import errlog
    import nba_contest as C
    rng, pool, lus, mine, blanks = _fixture()
    live1, _a = _export(lus, pool, started={0}, mine=mine, blanks=blanks)
    live2, _b = _export(lus, pool, started={0, 1, 2}, mine=mine, blanks=blanks)
    final, truth = _export(lus, pool, mine=mine, blanks=blanks)
    tmp = tempfile.mkdtemp(prefix="nbacon_")
    saved = (deep_cache.CACHE_DIR, errlog.note)
    notes = []
    detail = lambda cid: {"name": "NBA $5 Synthetic", "sport": "NBA", "entry_fee": 5.0, "places_paid": 60}
    try:
        deep_cache.CACHE_DIR = os.path.join(tmp, "deep")
        errlog.note = lambda *a, **k: notes.append(a[0])
        drop = os.path.join(tmp, "drop")
        os.makedirs(drop)

        def put(name, text, mtime):
            p = os.path.join(drop, name)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            os.utime(p, (mtime, mtime))
        t0 = 2000000000
        put(f"contest-standings-{CID}.csv", live2, t0 + 600)
        w1 = C.intake(drop, username=OWNER, detail_fn=detail, log=lambda s: None)
        put(f"contest-standings-{CID} (1).csv", final, t0 + 9000)
        put("contest-standings-777.csv", "not,an,export\n1,2,3\n", t0)
        w2 = C.intake(drop, username=OWNER, detail_fn=detail, log=lambda s: None)
        # an OLDER live file found later (the owner extracts a zip he downloaded first), and a copy of the final
        put(os.path.join(f"contest-standings-{CID} (2)", f"contest-standings-{CID}.csv"), live1, t0 + 60)
        put(f"contest-standings-{CID} (3).csv", final, t0 + 9500)
        w3 = C.intake(drop, username=OWNER, detail_fn=detail, log=lambda s: None)
        import dk_standings as S
        real_read, reads = S.read_text, []
        S.read_text = lambda path: (reads.append(path), real_read(path))[1]
        try:
            w4 = C.intake(drop, username=OWNER, detail_fn=detail, log=lambda s: None)
        finally:
            S.read_text = real_read
        rec, _ts = deep_cache.load(C.KEY.format(cid=CID))
        # the filing rule itself, on three snapshots in memory
        s_l1 = dict(C.snapshot(C.read_export(live1), CID, sha="l1", username=OWNER), file_ts=100)
        s_l2 = dict(C.snapshot(C.read_export(live2), CID, sha="l2", username=OWNER), file_ts=200)
        s_f = dict(C.snapshot(C.read_export(final), CID, sha="fin", username=OWNER), file_ts=300)
        r_a, _x = C.add_snapshot(None, s_l2)
        r_a, _x = C.add_snapshot(r_a, s_l1)                 # an older live file after a newer one
        r_b, _x = C.add_snapshot(None, s_f)
        r_b, _x = C.add_snapshot(r_b, dict(s_l2, file_ts=900))   # a live file stamped later than the final
        r_c, added_again = C.add_snapshot(r_a, dict(s_l1))
        filing = (r_a["latest"]["sha256"] == "l2" and r_a["first"]["sha256"] == "l1"
                  and r_b["latest"]["sha256"] == "fin" and len(r_b["history"]) == 2 and added_again is False
                  and len(r_c["history"]) == 2)
        lst = C.listing()
        before = sorted(os.listdir(drop))
        nba = SN.intake(drop, detail_fn=detail, players_fn=lambda dg: [], log=lambda s: None)
        after = sorted(os.listdir(drop))
        V = C.view(CID)
        none = C.view(123)
        raw = pickle.dumps(rec)
        handles = truth["handles"] | {OWNER}
        leak = [h for h in handles if h.encode() in raw]
    finally:
        deep_cache.CACHE_DIR, errlog.note = saved
        shutil.rmtree(tmp, ignore_errors=True)
    hist = rec["history"]
    ck("CC10 the PC's intake files several snapshots of ONE contest in time order: a live export, then the final one "
       "(now `latest`), then an OLDER live export found afterwards (it joins the history and becomes `first`, never "
       "`latest`) and a second copy of the final (the same bytes: nothing new); a pass with nothing new reads "
       "nothing; a file that is not an export is ledgered once (NBACON-intake) and skipped; the listing and the "
       "view read the deep store only (an unknown contest says how to add one); the stored record holds no handle "
       "in its bytes; and dk_standings_nba's own intake still summarizes the same folder afterwards, no file moved",
       w1 == [(CID, "live")] and w2 == [(CID, "final")] and w3 == [(CID, "live")] and w4 == [] and reads == []
       and filing
       and [h["final"] for h in hist] == [False, False, True] and [h["file_ts"] for h in hist] == sorted(
           h["file_ts"] for h in hist)
       and rec["latest"]["final"] is True and rec["first"]["file_ts"] == 2000000060 and rec["first"]["rows"]
       and notes.count("NBACON-intake") == 1 and lst["contests"][0]["contest_id"] == CID
       and lst["contests"][0]["snapshots"] == 3 and lst["contests"][0]["final"] is True
       and V["found"] and V["standing"]["rank_kind"] == "EXACT" and V["final_grade"]["entries"]
       and len(V["history"]) == 3 and none["found"] is False and "pc-standings-nba" in none["why"]
       and not leak and CID in [int(x) for x in nba] and before == after,
       str((w1, w2, w3, w4, len(reads), filing, [(h["final"], h["file_ts"]) for h in hist], notes, leak, nba)))

    # ---- the reported field size: 17,647 entries ---------------------------------------------------------------
    rng2 = random.Random(5)
    pool2 = _pool(rng2, 90)
    lus2 = _lineups(rng2, pool2, 17647, dupes=900)
    text2, tr2 = _export(lus2, pool2, started={0, 1, 2}, mine=[11, 5000, 16000])
    t = time.time()
    snap2 = C.snapshot(C.read_export(text2), CID, sha="big", username=OWNER)
    t_snap = time.time() - t
    size = len(pickle.dumps(snap2, protocol=pickle.HIGHEST_PROTOCOL))
    t = time.time()
    R2 = C.reconstruct(snap2)
    t_rec = time.time() - t
    ck("CC10b the reported field size (17,647 entries, a live export with a game still hidden): the snapshot is under "
       "3 MB pickled (it travels through the deep sync's 64 MB door and is read in a web request) and the whole "
       "field is rescored and ranked for three of the owner's entries in under 3 s on this box; the totals on what "
       "has been played equal DraftKings' Points for every fully-known entry",
       snap2["entries"] == 17647 and size < 3_000_000 and t_rec < 3.0 and len(R2["mine"]) == 3
       and R2["check"]["fully_known_entries"] == R2["check"]["match_dk_points"] > 1000
       and all(m["points"] == tr2["points"][i] and m["rank"] == tr2["rank"][i]
               for m, i in zip(sorted(R2["mine"], key=lambda m: m["entry"]), [11, 5000, 16000])),
       str((size, round(t_snap, 2), round(t_rec, 2), R2["check"])))
    run.sizes = {"snapshot_bytes": size, "snapshot_s": round(t_snap, 2), "reconstruct_s": round(t_rec, 2)}


if __name__ == "__main__":
    PASS, FAIL = [], []
    T0 = time.time()

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print("measured: " + str(getattr(run, "sizes", None)))
    print(f"{len(PASS)} passed, {len(FAIL)} failed ({time.time() - T0:.0f} s)")
    sys.exit(1 if FAIL else 0)
