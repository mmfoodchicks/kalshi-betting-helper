"""Guards for the NBA contest center CARD and its frozen-projection wiring (2026-12-16, Batch C part 2; section CD;
nba_contest.prelock_projections / projection_compare, /api/nba/contest, static/nbacontest.js).

The owner's priorities for the contest center: "DraftKings standings ZIP import. Accurate live fantasy scoring.
Reconstructed standings. Remaining-player analysis. Original projection comparisons. Late-swap analysis. Final
contest grading." Part 1 (tests/guards_auto_nba_contest.py, CC) holds the import, the scorer and the ranks; this
file holds what the card shows and where its pregame figures come from.

  CD1  the card is the NBA page's: one #nbaContest, inside the NBA page's DFS view and on no other page; its script
       is loaded once and only the NBA page's DFS view opens it
  CD2  the pregame figure is the FROZEN pre-lock one (the real nba_prelock store): a unique name gets its row and
       its kind (frozen at lock / pre-lock, not frozen yet); a name two kept rows share gets NONE and is named; a
       row of another night, and a row made after its tip, are never used
  CD3  the route passes those projections into the view, with the card's ranges (10 / 25 / 50); the store failing
       costs the projections only, never the standings; the automation token is still refused
  CD4  the comparison's arithmetic: per player actual - projected, a showdown captain at 1.5x, sums only over the
       players with both figures, the three that moved the gap most; a hidden slot has no figure
  CD5  the live finishing projection is never a number: no field of the answer holds one and the card's cell is a
       fixed sentence
  CD6  the cash line is "unknown" without DraftKings' payout table (the answer and the card), and a figure with it
  CD7  "nearby" honours the range: each range's entries are exactly the field within that many points behind (a
       brute force over the synthetic export), every listed lineup inside it
  CD8  the final analysis: prize split over a tie and the net when the payout table is known, exact duplicates, the
       projection error, a late-swap figure ONLY with the owner's original lineup, the process-not-outcome line
  CD9  the card asks ONE address: static/nbacontest.js holds one fetch, to /api/nba/contest, and no other way out
  CD10 (Chromium, 412 px) the card drawn from the real route's answers: no sideways scroll, every tap target 32 px,
       the only address the card's code asked is /api/nba/contest, every live-finish cell without a digit, the cash
       row "unknown", "export as of" before a paste and "your pasted box, source ... at ..." after it, and the
       range select changes the group shown

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    VIGIL_NO_BG=1 python3 tests/guards_auto_nba_contest_card.py      # exits 1 on any failed check
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CID = 198821701
T_TIP = 2000000000          # the synthetic night's first tip (epoch)
NUM = re.compile(r"\d")


def _read(*parts):
    with open(os.path.join(_ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def _walk(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(x, (list, tuple)):
        for i, v in enumerate(x):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, x


class Env(object):
    """A scratch deep store and a scratch pre-lock database, with one contest filed the way the PC files it."""

    def __init__(self, final=False, detail=None, started=(0, 1), twin_of_mine=False):
        import deep_cache
        import guards_auto_nba_contest as CC
        import nba_contest as C
        import nba_prelock as PL
        self.C, self.PL, self.CC = C, PL, CC
        self.tmp = tempfile.mkdtemp(prefix="nbacard_")
        self.keep = (deep_cache.CACHE_DIR, PL.DB_PATH)
        deep_cache.CACHE_DIR = os.path.join(self.tmp, "deep")
        PL.DB_PATH = os.path.join(self.tmp, "prelock.db")
        _rng, pool, lus, mine, blanks = CC._fixture()
        if twin_of_mine:                    # another entrant holds the owner's first lineup: a tie and a duplicate
            lus[200] = list(lus[mine[0]])
        self.pool, self.lus, self.mine, self.blanks = pool, lus, mine, blanks
        text, self.truth = CC._export(lus, pool, started=None if final else set(started), mine=mine, blanks=blanks)
        det = {"name": "NBA $5 Synthetic", "sport": "NBA", "entry_fee": 5.0}
        det.update(detail or {})
        snap = C.snapshot(C.read_export(text), CID, sha="card", username=CC.OWNER, file_ts=T_TIP + 5400, detail=det)
        rec, _a = C.add_snapshot(None, snap)
        deep_cache.save(C.KEY.format(cid=CID), rec)
        deep_cache.save(C.INDEX, {str(CID): {"contest_id": CID, "name": det["name"], "kind": snap["kind"],
                                             "final": snap["final"], "entries": snap["entries"], "snapshots": 1,
                                             "file_ts": snap["file_ts"], "mine": len(snap["mine"])}})
        self.snap = snap

    def keep_row(self, name, mean, date=None, game="AAA@BBB", team="AAA", tip=T_TIP, source_ts=None):
        """One row in the real pre-lock store, as the stage writes it (its game still open)."""
        date = date or _date()
        con = self.PL._connect()
        try:
            con.execute("INSERT OR IGNORE INTO pl_games (date, game, tip_ts, first_ts, closed_ts, n_rows) "
                        "VALUES (?, ?, ?, ?, NULL, 0)", (date, game, tip, tip - 1500))
            con.execute("INSERT INTO pl_rows (date, game, pkey, tip_ts, source, source_ts, inputs_sig, staged_ts, "
                        "row) VALUES (?, ?, ?, ?, 'store', ?, 'sig', ?, ?)",
                        (date, game, f"{name}|{team}", tip, tip - 3600 if source_ts is None else source_ts,
                         tip - 900, json.dumps({"name": name, "team": team, "fp": {"mean": mean},
                                                "minutes": {"mean": 30.0}})))
            con.commit()
        finally:
            con.close()
        return (date, game)

    def close_games(self, games):
        con = self.PL._connect()
        try:
            for d, g in set(games):
                con.execute("UPDATE pl_games SET closed_ts = ? WHERE date = ? AND game = ?", (T_TIP + 60, d, g))
            con.commit()
        finally:
            con.close()

    def my_names(self, k=0):
        me = self.snap["rows"][self.snap["mine"][k]["row"]]
        return [self.snap["players"][i] for i in me["ids"] if i >= 0]

    def done(self):
        import deep_cache
        deep_cache.CACHE_DIR, self.PL.DB_PATH = self.keep
        shutil.rmtree(self.tmp, ignore_errors=True)


def _date(ts=T_TIP):
    import clock
    return clock.mt_date(ts).isoformat()


def _mount_checks(ck):
    html = _read("templates", "index.html")
    app_js = _read("static", "app.js")
    nba = html[html.index('<div id="tab-nba"'):html.index("<!-- /tab-nba -->")]
    a = nba.index('<div class="view hidden" data-view="dfs">')
    dfs = nba[a:nba.index('data-view="season">', a)]
    view_fn = app_js[app_js.index("function nbaView(v) {"):app_js.index("function mlbView(v)")]
    dfs_branch = view_fn[view_fn.index('if (v === "dfs")'):view_fn.index('if (v === "season")')]
    ck("CD1 the contest center is the NBA page's (the owner: anything affecting one sport goes on that sport's "
       "page): one #nbaContest in the template, inside the NBA page's DFS view after the DFS card and on no other "
       "page; its script loaded once; only nbaView's DFS branch opens it; its intro is a p.sub (it folds to two "
       "lines like every static note)",
       html.count('id="nbaContest"') == 1 and 'id="nbaContest"' in dfs
       and dfs.index('id="nbaDfs"') < dfs.index('id="nbaContest"')
       and html.count("/static/nbacontest.js?v={{ v }}") == 1 and app_js.count("nbaContestShow(") == 1
       and 'nbaContestShow($("nbaContest"))' in dfs_branch
       and bool(re.search(r'<section id="nbaContest" class="card nd nc">\s*<h2>[^<]+</h2>\s*<p class="sub">', dfs))
       and '<div class="nc-body"></div>' in dfs,
       str((html.count('id="nbaContest"'), app_js.count("nbaContestShow("))))


def _prelock_checks(ck):
    E = Env(started=(0, 1, 2, 3))          # every game under way: all eight of his players are visible
    try:
        C = E.C
        names = E.my_names()
        others = [n for n in E.snap["players"] if n not in names]
        uniq, staged, twin, lastnight, after = names[0], names[1], names[2], names[3], others[0]
        g1 = E.keep_row(uniq, 31.25)
        E.keep_row(staged, 22.5, game="CCC@DDD", team="CCC", tip=T_TIP + 3600)          # staged, not closed yet
        E.keep_row(twin, 18.0)
        E.keep_row(twin, 9.0, game="CCC@DDD", team="DDD", tip=T_TIP + 3600)             # the same name twice
        # two rows outside the contest's window: the night before, and an afternoon game of the SAME date that
        # tipped eight hours before this slate (the window is what keeps it out, not the date)
        g0 = E.keep_row(lastnight, 40.0, date=_date(T_TIP - 86400), game="EEE@FFF", team="EEE", tip=T_TIP - 86400)
        early = T_TIP - 8 * 3600
        g2 = E.keep_row(names[4], 12.0, date=_date(early), game="GGG@HHH", team="GGG", tip=early)
        E.keep_row(after, 27.0, source_ts=T_TIP + 30)                                    # made AFTER his tip
        E.close_games([g1, g0, g2])
        pre = C.prelock_projections(CID)
        by = pre["by_name"]
        # the same question with the contest's own start time known (DraftKings' contest endpoint: UTC with a Z)
        import deep_cache
        rec, _ts = deep_cache.load(C.KEY.format(cid=CID))
        rec["latest"]["contest"]["starts"] = time.strftime("%Y-%m-%dT%H:%M:%S.0000000Z", time.gmtime(T_TIP))
        lo, hi, how = C._slate_window(rec)
        on = E.PL.DB_PATH
        E.PL.DB_PATH = None
        try:
            pre_off = C.prelock_projections(CID)          # VIGIL_NO_BG and no path: the store is off
        finally:
            E.PL.DB_PATH = on
        ck("CD2 the pregame figure is the FROZEN pre-lock one, read from the real nba_prelock store and matched by "
           "name only where the name is unique (the export carries no team): a unique name gets its mean, the time "
           "the projection was made and kind frozen_at_lock (its game closed) or pre_lock_not_frozen (only staged); "
           "a name two kept rows share gets NONE and is listed as ambiguous; last night's row for a man who plays "
           "again tonight, and a same-date afternoon game's, are outside the contest's window (never used); a row made after its "
           "tip is never used; with DraftKings' start time the window is half an hour before it to eight hours "
           "after; the store off says so and gives nobody a figure",
           pre["on"] is True and by.get(uniq, {}).get("mean") == 31.25 and by[uniq]["kind"] == "frozen_at_lock"
           and by[uniq]["ts"] == T_TIP - 3600
           and by.get(staged, {}).get("kind") == "pre_lock_not_frozen" and by[staged]["mean"] == 22.5
           and twin not in by and pre["ambiguous"] == [twin] and lastnight not in by and after not in by
           and names[4] not in by and _date(early) == _date()
           and len(by) == 2 and (lo, hi) == (T_TIP - 1800, T_TIP + 8 * 3600) and "DraftKings" in how
           and pre_off["on"] is False and pre_off["by_name"] == {} and "off" in (pre_off["note"] or ""),
           str((sorted(by), pre["ambiguous"], pre.get("note"), lo, hi, pre_off)))
        _route_checks(ck, E, uniq, staged, twin)
    finally:
        E.done()


def _route_checks(ck, E, uniq, staged, twin):
    import app as A
    import errlog
    C = E.C
    c = A.app.test_client()
    v = c.get(f"/api/nba/contest?cid={CID}").get_json()
    pe = v["projection"]["entries"][0]
    rows = {r["player"]: r for r in pe["players"] if r["player"]}
    tok = c.get(f"/api/nba/contest?cid={CID}", headers={"X-Sim-Token": "anything"}).status_code
    real, keep_note, notes = C.prelock_projections, errlog.note, []

    def down(cid):
        raise RuntimeError("store down")
    try:
        C.prelock_projections = down
        errlog.note = lambda *a, **k: notes.append(a[0])
        broke = c.get(f"/api/nba/contest?cid={CID}").get_json()
    finally:
        C.prelock_projections, errlog.note = real, keep_note
    m0 = v["standing"]["mine"][0]
    ck("CD3 the route passes the frozen projections into the view: the owner's players carry the projected "
       "points, when the projection was made and its kind (frozen at lock / pre-lock not frozen / none, the "
       "shared name saying why), the standing carries the card's three ranges (10, 25, 50), and the answer says "
       "whose figures it shows (the export, with its download time); the pre-lock store failing costs the "
       "projections only (ledgered NBACON-prelock; the standings still answer); the automation token is refused",
       rows[uniq]["projected"] == 31.25 and rows[uniq]["kind"] == "frozen_at_lock"
       and rows[uniq]["made_ts"] == T_TIP - 3600 and rows[staged]["kind"] == "pre_lock_not_frozen"
       and rows[twin]["kind"] == "none" and rows[twin]["projected"] is None and "more than one" in rows[twin]["why"]
       and sorted(m0["behind"], key=float) == ["10", "25", "50"]
       and v["projection"]["kinds"]["none"] == "no frozen projection"
       and v["figures"]["whose"] == "export" and v["figures"]["export_ts"] == T_TIP + 5400
       and tok == 403 and broke["found"] and bool(broke["standing"]["mine"]) and notes == ["NBACON-prelock"]
       and all(r["kind"] == "none" for e in broke["projection"]["entries"] for r in e["players"]),
       str((rows.get(uniq), rows.get(twin), sorted(m0["behind"]), tok, notes)))

    # ---- CD5: the live finishing projection is never a number ----------------------------------------------------
    js = _read("static", "nbacontest.js")
    live = [(p, x) for p, x in _walk(v) if "live_finish" in p.rsplit(".", 1)[-1]]
    cell = re.findall(r'data-nc-live="1">([^<]*)</td>', js)
    ck("CD5 the live finishing projection is never a number (the owner: in-game projections are a registered "
       "model first): every live_finish field of the answer is null or the fixed sentence, on the entry and on "
       "every player; the card's cell is the constant words 'not modelled' with nothing interpolated, and the "
       "card never prints a live_finish figure",
       bool(live) and all(x is None or x == C.LIVE_FINISH for _p, x in live)
       and sum(1 for _p, x in live if x is None) >= len(pe["players"]) + 1
       and C.LIVE_FINISH.startswith("not modelled") and not NUM.search(C.LIVE_FINISH.replace("3.7", ""))
       and cell == ["not modelled"] and not re.search(r"live_finish(?!_note)", js)
       and "live_finish_note" in js,
       str((live[:4], cell)))

    # ---- CD6: the cash line ---------------------------------------------------------------------------------------
    ck("CD6 the cash line is never a guess: with no payout table in the snapshot the answer's cash mark is null, "
       "the field says 'unknown: the export carries no payout table', the entry's cash gap is null and "
       "cash_line_known is false; the card prints the route's sentence in that row instead of a number",
       v["standing"]["field"]["marks"]["cash"] is None and "unknown" in v["standing"]["field"]["cash_line"]
       and m0["gaps"]["cash"] is None and m0["cash_line_known"] is False
       and 'if (k === "cash" && !m.cash_line_known) {' in js and '(st.field || {}).cash_line || "unknown' in js,
       str((v["standing"]["field"], m0["gaps"])))

    # ---- CD7: nearby honours the range ----------------------------------------------------------------------------
    bad = []
    tr = E.truth["points"]
    for m, i in zip(sorted(v["standing"]["mine"], key=lambda m: m["entry"]), E.mine):
        mine_pts = tr[i]
        for rg in ("10", "25", "50"):
            want = sum(1 for j, p in enumerate(tr) if j != i and mine_pts - float(rg) <= p < mine_pts)
            g = m["behind"][rg]
            if g["entries"] != want or any(not (0 < r["to_tie"] <= float(rg)) or r["lead"] is not None
                                           for r in g["closest"]):
                bad.append((m["entry"], rg, g["entries"], want))
        ahead = sum(1 for p in tr if p > mine_pts)
        if m["ahead"]["entries"] != ahead or any(r["lead"] is None or r["lead"] <= 0 for r in m["ahead"]["closest"]):
            bad.append((m["entry"], "ahead", m["ahead"]["entries"], ahead))
    sizes = [m0["behind"][rg]["entries"] for rg in ("10", "25", "50")]
    ck("CD7 'nearby' honours the range: for each of the owner's entries and each of 10 / 25 / 50 points the group "
       "is exactly the field's entries that many points or fewer behind him (a brute force over the synthetic "
       "export's own points), every listed lineup needs more than 0 and no more than the range to tie, and the "
       "ahead group is exactly the entries with more points; the three ranges differ on this field (the select "
       "changes what is shown); the card shows the range the owner picked from the route's own blocks",
       not bad and sizes[0] < sizes[1] < sizes[2] and "(m.behind || {})[_NC.range]" in js
       and '_NC_RANGES = ["10", "25", "50"]' in js and tuple(C.CARD_RANGES) == (10.0, 25.0, 50.0),
       str((bad[:4], sizes)))


def _cash_known_checks(ck):
    E = Env(detail={"places_paid": 60})
    try:
        import app as A
        v = A.app.test_client().get(f"/api/nba/contest?cid={CID}").get_json()
        m = v["standing"]["mine"][0]
        pts = sorted(E.truth["points"], reverse=True)
        ck("CD6b with DraftKings' places paid the cash line is the 60th entry's points and the gap is to it",
           m["cash_line_known"] is True and v["standing"]["field"]["marks"]["cash"] == pts[59]
           and m["gaps"]["cash"] == max(0.0, pts[59] - m["points"]),
           str((v["standing"]["field"]["marks"], m["gaps"], pts[59])))
    finally:
        E.done()


def _compare_checks(ck):
    import nba_contest as C
    st = {"kind": "showdown", "mine": [{"entry": 1, "of": 1, "lineup": [
        {"slot": "CPT", "player": "Al Cap", "points": 60.0}, {"slot": "UTIL", "player": "Bo Two", "points": 20.5},
        {"slot": "UTIL", "player": "Cy Three", "points": None}, {"slot": "UTIL", "player": None, "points": None},
        {"slot": "UTIL", "player": "Di Five", "points": 11.0}, {"slot": "UTIL", "player": "Ed Six", "points": 30.0}]}]}
    pre = {"on": True, "ambiguous": ["Di Five"], "by_name": {
        "Al Cap": {"mean": 30.0, "ts": 100.0, "kind": "frozen_at_lock", "tip_ts": 500.0},
        "Bo Two": {"mean": 25.0, "ts": 90.0, "kind": "frozen_at_lock", "tip_ts": 500.0},
        "Cy Three": {"mean": 18.0, "ts": 95.0, "kind": "pre_lock_not_frozen", "tip_ts": 900.0},
        "Ed Six": {"mean": 29.0, "ts": 120.0, "kind": "frozen_at_lock", "tip_ts": 500.0}}}
    e = C.projection_compare(st, pre)["entries"][0]
    r = e["players"]
    none = C.projection_compare(st, None)["entries"][0]
    ck("CD4 the comparison's arithmetic: a showdown captain's projection is 1.5x his mean (45.0 against his 60.0 "
       "captain points: +15.0), a flex man's is his mean (20.5 - 25.0 = -4.5); a man with a projection but no "
       "score yet shows the projection and no difference and is left out of the sums; a hidden slot and a shared "
       "name have no figure, each with its reason; the sums run only over the players with both (projected 99.0, "
       "actual 110.5, +11.5); the players that moved the gap most are in order of size; with no projections every "
       "row is 'none' and no sum is given",
       r[0]["projected"] == 45.0 and r[0]["diff"] == 15.0 and r[1]["diff"] == -4.5
       and r[2]["projected"] == 18.0 and r[2]["diff"] is None and r[2]["kind"] == "pre_lock_not_frozen"
       and r[3]["kind"] == "none" and "hidden" in r[3]["why"] and r[4]["kind"] == "none"
       and "more than one" in r[4]["why"] and r[5]["diff"] == 1.0
       and (e["projected"], e["actual"], e["diff"]) == (99.0, 110.5, 11.5)
       and e["with_projection"] == 4 and e["without_projection"] == 2 and e["complete"] is False
       and [x["player"] for x in e["moved_most"]] == ["Al Cap", "Bo Two", "Ed Six"] and e["made_ts"] == [90.0, 120.0]
       and all(x["kind"] == "none" and x["projected"] is None for x in none["players"]) and none["projected"] is None
       and none["diff"] is None,
       str((r, e["projected"], e["actual"], e["diff"], e["moved_most"])))


def _final_checks(ck):
    payouts = [{"from": 1, "to": 1, "prize": 100.0}, {"from": 2, "to": 5, "prize": 20.0},
               {"from": 6, "to": 200, "prize": 8.0}]
    E = Env(final=True, detail={"places_paid": 200, "payouts": payouts}, twin_of_mine=True)
    try:
        import app as A
        i0 = E.mine[0]                         # his entry 1 of 3; another entrant holds the same eight players
        names = list(E.lus[i0])
        fp = E.truth["fp"]
        E.close_games([E.keep_row(nm, fp[nm] - 2.0) for nm in names])
        c = A.app.test_client()
        v = c.get(f"/api/nba/contest?cid={CID}").get_json()
        g = next(e for e in v["final_grade"]["entries"] if e["entry"] == 1)
        tr = E.truth["points"]
        rank = 1 + sum(1 for p in tr if p > tr[i0])
        tied = sum(1 for p in tr if p == tr[i0])
        prize = round(sum(next((t["prize"] for t in payouts if t["from"] <= r <= t["to"]), 0.0)
                          for r in range(rank, rank + tied)) / tied, 2)
        dup = sum(1 for j, lu in enumerate(E.lus) if j != i0 and j not in E.blanks and sorted(lu) == sorted(E.lus[i0]))
        # the late swap: only with the owner's original lineup
        orig = list(names)
        orig[-1] = next(p["name"] for p in E.pool if p["name"] not in names)
        v2 = c.post("/api/nba/contest", json={"cid": CID, "original": {str(g["entry"]): orig}}).get_json()
        ls = next(e for e in v2["final_grade"]["entries"] if e["entry"] == 1)["late_swap"]
        want_orig = sum(fp[n] for n in orig)
        js = _read("static", "nbacontest.js")
        ck("CD8 the final analysis: final points and rank on the export's figures (EXACT); the prize is DraftKings' "
           "table split evenly over the tied places, and the net is the prize less the entry fee; the exact "
           "duplicate count of his lineup equals a brute force; the whole-lineup projection error is final points "
           "less the frozen projections' sum (each player 2.0 under: +16.0); the late-swap figure is given ONLY "
           "when the owner supplies his original lineup (without it the answer says why it cannot be calculated) "
           "and is then that lineup's points on the final scores; the answer and the card carry the line that "
           "tells process from outcome",
           v["snapshot"]["final"] is True and g["points"] == tr[i0] and g["rank"] == rank and g["rank_kind"] == "EXACT"
           and tied >= 2 and dup >= 1 and g["tied_with"] == tied - 1 and prize > 0
           and g["prize"] == prize and g["net"] == round(prize - 5.0, 2) and g["duplicates"] == dup
           and g["projection"]["points"] == round(sum(fp[n] - 2.0 for n in names), 2)
           and g["projection"]["error"] == 16.0
           and "original_points" not in g["late_swap"] and "give the original lineup" in g["late_swap"]["why"]
           and ls.get("original_points") == want_orig and ls["change"] == round(tr[i0] - want_orig, 3)
           and "not whether the lineup was a good decision" in v["projection"]["process_note"]
           and "Process, not outcome" in js and "process_note" in js and "ownership_table" in js,
           str((g["points"], g["rank"], rank, tied, g["prize"], prize, g["duplicates"], dup, g["projection"],
                g["late_swap"], ls)))
    finally:
        E.done()


def _static_checks(ck):
    js = _read("static", "nbacontest.js")
    code = re.sub(r"^\s*//.*$", "", js, flags=re.M)
    apis = set(re.findall(r"/api/[A-Za-z0-9_/]+", code))
    ways = [w for w in ("XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "import(", "importScripts",
                        "http://", "https://", "<script", "<img", "<iframe", "new Image") if w in code]
    ck("CD9 the card asks ONE address: static/nbacontest.js holds exactly one fetch, its address built from the one "
       "constant /api/nba/contest (the list, ?cid= one contest, or the POST of the owner's pasted box), no other "
       "/api/ path, and no other way out (no XMLHttpRequest, socket, beacon, script or image tag, absolute URL); "
       "nothing in it reads a live score",
       code.count("fetch(") == 1 and "const r = await fetch(url, opt);" in code
       and 'const _NC_API = "/api/nba/contest";' in code
       and "const url = body ? _NC_API : (_NC.cid ? `${_NC_API}?cid=${encodeURIComponent(_NC.cid)}` : _NC_API);" in code
       and apis == {"/api/nba/contest"} and not ways,
       str((code.count("fetch("), sorted(apis), ways)))


# The page's own fetch is wrapped BEFORE the card opens: every request is recorded with whether nbacontest.js is on
# its call stack, and the POST (the harness answers by path only) gets the real route's boxed answer.
_SNIPPET = r"""
  const seen = [];
  const realFetch = window.fetch;
  window.fetch = function (u, o) {
    const stack = String(new Error().stack || "");
    const method = (o && o.method) || "GET";
    seen.push({ url: String(u), method, card: stack.indexOf("nbacontest.js") >= 0 });
    if (method === "POST" && String(u) === "/api/nba/contest") {
      window.__posted = JSON.parse(o.body);
      return Promise.resolve(new Response(JSON.stringify(__F.boxed), { status: 200, headers: { "Content-Type": "application/json" } }));
    }
    return realFetch.apply(this, arguments);
  };
  showPage("nba", "dfs");
  const el = document.getElementById("nbaContest");
  for (let i = 0; i < 60 && !el.querySelector(".nc-entry"); i++) await __sleep(100);
  const P = { other_pages: [] };
  const first = () => el.querySelector(".nc-entry");
  P.whose_export = el.querySelector(".nc-whose").innerText;
  P.rank_kind = (el.querySelector(".nc-body").innerText.match(/(EXACT|RECONSTRUCTED) rank/) || [])[0];
  P.live_cells = [...el.querySelectorAll("[data-nc-live]")].map((x) => x.textContent);
  P.cash_row = [...el.querySelectorAll(".nc-table tr")].map((x) => x.textContent).filter((t) => /cash line/.test(t))[0];
  P.kinds = [...new Set(first().textContent.match(/frozen at lock|pre-lock, not frozen yet|no frozen projection/g))];
  const head = () => (first().textContent.match(/Within \d+ points behind you: [\d,]+ entr/) || [""])[0];
  P.range10 = head();
  const sel = el.querySelector('select[data-nc="range"]');
  sel.value = "25"; sel.dispatchEvent(new Event("change", { bubbles: true }));
  await __sleep(150);
  P.range25 = head();
  el.querySelector(".nc-paste").open = true;
  const set = (k, val) => { const x = el.querySelector(`[data-nc="${k}"]`); x.value = val; x.dispatchEvent(new Event("input", { bubbles: true })); };
  set("boxtext", __F.box);
  el.querySelector('[data-nc="box"]').click();
  await __sleep(200);
  P.needs_source = el.querySelector(".nd-msg") ? el.querySelector(".nd-msg").innerText : "";
  P.posts_before_source = seen.filter((s) => s.method === "POST").length;
  set("boxsrc", "the arena scoreboard"); set("boxat", "8:42 PM MT");
  el.querySelector('[data-nc="box"]').click();
  for (let i = 0; i < 40 && !/your pasted box/.test(el.querySelector(".nc-whose").innerText); i++) await __sleep(100);
  P.whose_box = el.querySelector(".nc-whose").innerText;
  P.text = el.textContent;
  for (const pg of ["nfl", "ufc"]) {
    showPage(pg, "dfs");
    await __sleep(200);
    if (el.offsetParent !== null) P.other_pages.push(pg);
  }
  showPage("nba", "dfs");
  await __sleep(300);
  P.seen = seen; P.posted = window.__posted || null;
  window.__probe = P;
"""


_SNIPPET_FINAL = r"""
  showPage("nba", "dfs");
  const el = document.getElementById("nbaContest");
  for (let i = 0; i < 60 && !el.querySelector(".nc-entry"); i++) await __sleep(100);
  el.querySelectorAll("details").forEach((d) => { d.open = true; });
  await __sleep(100);
  const t = el.textContent;
  window.__probe = { text_len: t.length, final: /FINAL/.test(t), exact: /EXACT rank/.test(t),
    result: (t.match(/Final points [\d.]+, rank [\d,]+ of [\d,]+[^.]*EXACT\./) || [""])[0],
    prize: (t.match(/Prize \$[\d,.]+[^.]*, entry fee \$5\.00, net -?\$?[-\d,.]+/) || [""])[0],
    dupes: /Exact duplicates of this lineup in the field: \d+/.test(t),
    proj: (t.match(/Original projection [\d.]+ against the final [\d.]+: error [+-][\d.]+/) || [""])[0],
    swap_why: /Late swap: not calculable from exports/.test(t), process: /Process, not outcome: a rank is one draw/.test(t),
    own: /Field ownership/.test(t) && /%/.test(el.querySelector(".nc-body").textContent),
    live_cells: [...el.querySelectorAll("[data-nc-live]")].map((x) => x.textContent),
    orig_box: el.querySelectorAll('textarea[data-nc="origtext"]').length };
"""


def _harness(E, snippet, fixture, extra_api=None):
    """The card drawn in Chromium from the real route's answers for E's contest: the harness's measurements with
    the snippet's own readings in "probe"; None (and why) when the browser is not installed here."""
    from guards_auto_mobile import W, _playwright
    node, node_path = _playwright()
    if not node:
        return None, node_path
    import app as A
    tmp = tempfile.mkdtemp(prefix="nbacard-spec-")
    try:
        c = A.app.test_client()
        api = {"/api/tiers": c.get("/api/tiers").get_json(), "/api/nba/contest": c.get("/api/nba/contest").get_json(),
               f"/api/nba/contest?cid={CID}": c.get(f"/api/nba/contest?cid={CID}").get_json()}
        api.update(extra_api or {})
        spec = {"html": c.get("/").get_data(as_text=True), "static_dir": os.path.join(_ROOT, "static"), "api": api,
                "width": W, "shots_dir": os.environ.get("VIGIL_MOBILE_SHOTS") or None,
                "cards": [{"name": "nba_contest_" + ("final" if E.snap["final"] else "live"), "root": "#nbaContest",
                           "js": snippet, "fixture": fixture}]}
        sp = os.path.join(tmp, "spec.json")
        with open(sp, "w") as fh:
            json.dump(spec, fh)
        try:
            r = subprocess.run([node, os.path.join(_ROOT, "tests", "mobile_harness.js"), sp], capture_output=True,
                               text=True, env=dict(os.environ, NODE_PATH=node_path), timeout=180)
            return json.loads(r.stdout)[0], None
        except (subprocess.SubprocessError, OSError, ValueError, IndexError) as e:
            return {"snippet_error": f"the harness did not run: {type(e).__name__}: {e}"[:300]}, None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _fits(x, W):
    return bool(x.get("found") and (x.get("shown") or [0, 0])[0] > 200 and x.get("sw", 10 ** 6) <= W
                and not x.get("wide") and not x.get("small") and not x.get("tiny") and not x.get("snippet_error")
                and not x.get("errors"))


def _browser_checks(ck):
    from guards_auto_mobile import W
    E = Env()
    try:
        import app as A
        names = E.my_names()
        g = E.keep_row(names[0], 31.25)
        E.keep_row(names[1], 22.5, game="CCC@DDD", team="CCC", tip=T_TIP + 3600)
        E.close_games([g])
        box = f"{names[0]}, 31 pts, 12 reb, 4 ast, 2 stl\n{names[1]}: 18 points 3 rebounds 9 assists"
        boxed = A.app.test_client().post("/api/nba/contest", json={
            "cid": CID, "box": box, "source": "the arena scoreboard", "source_ts": "8:42 PM MT"}).get_json()
        x, why = _harness(E, _SNIPPET, {"box": box, "boxed": boxed})
    finally:
        E.done()
    if x is None:
        ck(f"CD10 the browser checks are skipped here: {why} (they run where node, Playwright and its Chromium are "
           f"installed); the card's script and its snippets are in place",
           "function nbaContestShow(el)" in _read("static", "nbacontest.js") and "window.__probe" in _SNIPPET
           and "window.__probe" in _SNIPPET_FINAL)
        return
    P = x.get("probe") or {}
    seen = P.get("seen") or []
    card_urls = sorted({s["url"].split("?")[0] for s in seen if s.get("card")})
    posted = P.get("posted") or {}
    ok = bool(
        _fits(x, W)
        and card_urls == ["/api/nba/contest"] and len([s for s in seen if s.get("card")]) >= 3
        and P.get("rank_kind") == "RECONSTRUCTED rank"
        and len(P.get("live_cells") or []) >= 8 and all(t == "not modelled" for t in P["live_cells"])
        and "unknown" in (P.get("cash_row") or "") and not NUM.search(P.get("cash_row") or "1")
        and sorted(P.get("kinds") or []) == ["frozen at lock", "no frozen projection", "pre-lock, not frozen yet"]
        and "Figures shown: export as of" in (P.get("whose_export") or "") and " MT" in P["whose_export"]
        and "where the box score is from" in (P.get("needs_source") or "") and P.get("posts_before_source") == 0
        and posted.get("source") == "the arena scoreboard" and posted.get("source_ts") == "8:42 PM MT"
        and str(posted.get("cid")) == str(CID) and "box" in posted
        and "your pasted box, source the arena scoreboard at 8:42 PM MT" in (P.get("whose_box") or "")
        and bool(P.get("range10")) and bool(P.get("range25")) and P["range10"] != P["range25"]
        and P["range10"].startswith("Within 10 points") and P["range25"].startswith("Within 25 points")
        and P.get("other_pages") == [] and "no probability of being caught" in (P.get("text") or ""))
    show = {k: x.get(k) for k in ("sw", "found", "shown", "wide", "small", "tiny", "snippet_error", "errors")}
    show.update({k: P.get(k) for k in ("rank_kind", "cash_row", "kinds", "whose_export", "needs_source",
                                       "posts_before_source", "whose_box", "range10", "range25", "other_pages")})
    show.update(card_urls=card_urls, live=(P.get("live_cells") or [])[:3], posted={k: posted.get(k) for k in (
        "cid", "source", "source_ts")})
    ck(f"CD10 the card in Chromium at {W} px, drawn from the real route's answers for a live contest: the page does "
       f"not scroll sideways, nothing sits past the screen's edge outside a box that scrolls, every tap target is "
       f"32 px or more and no text is under 11 px; the ONLY address the card's own code asked is /api/nba/contest; "
       f"the rank is labelled RECONSTRUCTED (slots are still hidden); every live-finish cell reads 'not modelled' "
       f"with no digit; the cash row says unknown; the owner's players show each projection kind; the card says "
       f"'export as of' with a Mountain time before a paste; a paste with no source is refused in words and "
       f"nothing is sent; with a source and time the box is POSTed to the same address and the card says 'your "
       f"pasted box, source ... at ...'; the range select changes the group shown; the card is on screen on the NBA "
       f"page only",
       ok, json.dumps(show)[:1800])

    payouts = [{"from": 1, "to": 150, "prize": 12.5}, {"from": 151, "to": 300, "prize": 0.0}]
    E = Env(final=True, detail={"places_paid": 150, "payouts": payouts})
    try:
        E.close_games([E.keep_row(nm, 20.0) for nm in E.my_names()])
        x, _why = _harness(E, _SNIPPET_FINAL, None)
    finally:
        E.done()
    P = (x or {}).get("probe") or {}
    ck(f"CD10b the FINAL contest's card at {W} px (every fold open): it fits the phone as the live one does and "
       f"shows FINAL with an EXACT rank, the final points and rank, the prize from DraftKings' table with the "
       f"entry fee and the net, the exact duplicate count, the original projection against the final with its "
       f"error, the late swap as 'not calculable from exports' with a box for the original lineup on every "
       f"entry, the field ownership, the process-not-outcome line, and still no number in a live-finish cell",
       bool(x) and _fits(x, W) and P.get("final") and P.get("exact") and bool(P.get("result"))
       and bool(P.get("prize")) and P.get("dupes") and bool(P.get("proj")) and P.get("swap_why")
       and P.get("process") and P.get("own") and P.get("orig_box") == 3
       and bool(P.get("live_cells")) and all(t == "not modelled" for t in P["live_cells"]),
       json.dumps({k: (x or {}).get(k) for k in ("sw", "found", "shown", "wide", "small", "tiny", "snippet_error",
                                                 "errors")} | {k: v for k, v in P.items() if k != "live_cells"})[:1500])


def run(ck):
    for fn in (_mount_checks, _prelock_checks, _cash_known_checks, _compare_checks, _final_checks, _static_checks,
               _browser_checks):
        try:
            fn(ck)
        except Exception as e:
            import traceback
            ck(f"CD {fn.__name__} (the checks raised)", False,
               f"{type(e).__name__}: {e} " + traceback.format_exc()[-1200:])


if __name__ == "__main__":
    PASS, FAIL = [], []
    T0 = time.time()

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed ({time.time() - T0:.0f} s)")
    sys.exit(1 if FAIL else 0)
