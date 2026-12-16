"""The learning record over the committed contests, made AWAY from the PC (2026-12-02; dfs_learn.py).

For every contest summarized from away (research/data/dk_fields/), the board the PC served for its draft group as
the data branch holds it (errors/tourney-<dg>.json and -pick.json) is frozen as a RETRO snapshot and graded:

    git fetch origin sim-history
    git show origin/sim-history:errors/tourney-<dg>.json > <boards dir>/tourney-<dg>.json        (each draft group)
    python3 -I research/dfs_learn_build.py <boards dir> [--exports <dir of export folders>] [--details <json>]

RETRO, not lock-time: the data branch keeps the LAST board its workflow pulled. Each is checked against its lock
(a board built after lock is excluded, never graded -- 196653900's was built 115 s after). A board's built_ts is the
PC's clock, so each snapshot also carries the SERVER-side evidence the data branch holds: the time its workflow
first pulled that exact build from the server (the commit's own clock; the pull came before the commit). Only a
build first pulled BEFORE lock is pooled; the rest are graded and reported apart as resting on the PC's clock
(dfs_learn.server_seen). From the first contest after this commit the server records the upload's arrival and
freezes the board at lock itself (dfs_learn.capture).

Grading inputs, in order of preference: the contest's standings export when it is at hand -- read for its player table, its
score column and its lineup column (copies of the board's lineups) only, never an entrant column; opened read-only
where it lies, this script run with -I from outside that folder -- else the committed summary (cash and first place
exact, the rest off its knots and lines), with points from its listed players (showdown) or Sleeper's box scores
scored by DraftKings' rules (classic; can differ from DraftKings' figure by a two-point conversion or a return).
Nothing here reads, names or marks any entrant's entries, ours included: those live on the PC (vigil-pc.cfg's
dk_username) and in the private deep store only, and no committed file says which lineup anyone entered.

Writes research/data/dfs_learn/: kit_<cid>.json, graded_<cid>.json, record.json and regression_198214967.json (a
lineup the LV @ CLE board printed, the top-1% list's #2: its 6.4 expected copies rebuilt by production's own
field_weights, against the export's real count).
"""
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")
FIELDS = os.path.join(ROOT, "research", "data", "dk_fields")
_HANDLE = re.compile(r'"(user|EntryName|EntryId|username|dk_username)"')
REG_CID = 198214967
REG_LINEUP = ("Ashton Jeanty", ("Matt Gay", "Raiders", "Deshaun Watson", "Fernando Mendoza", "KC Concepcion Jr."))


def _write(name, obj):
    import dfs_learn as L
    blob = json.dumps(obj, indent=1, sort_keys=True)
    if _HANDLE.search(blob):
        raise SystemExit(f"{name}: an entrant column reached a committed file")
    os.makedirs(L.COMMITTED_DIR, exist_ok=True)
    with open(os.path.join(L.COMMITTED_DIR, name), "w") as fh:
        fh.write(blob + "\n")


def _load(path):
    if path and os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    return None


def _details(cids, cache):
    """DraftKings' contest details (the payout tables), cached to `cache` when given."""
    have = _load(cache) or {}
    import dk
    for cid in cids:
        if str(cid) in have:
            continue
        d = dk.contest_detail(int(cid)) or {}
        have[str(cid)] = {k: d.get(k) for k in ("name", "entry_fee", "places_paid", "max_entries", "payouts",
                                                 "draft_group_id", "starts", "prize_pool", "first_prize")}
    if cache:
        with open(cache, "w") as fh:
            json.dump(have, fh)
    return have


def data_branch_first_seen(dg, suffix, built_ts, ref="origin/sim-history"):
    """(commit time, commit) of the first data-branch commit whose errors/tourney-<dg><suffix>.json holds this build
    (built_ts), or (None, None). The workflow pulls the board from the SERVER and then commits: that time is an
    upper bound, on a clock that is not the PC's, on when the server served the build."""
    import subprocess
    path = f"errors/tourney-{dg}{suffix}.json"
    try:
        log = subprocess.run(["git", "log", "--format=%H %ct", ref, "--", path], cwd=ROOT, capture_output=True,
                             text=True, timeout=120).stdout.split("\n")
    except (OSError, subprocess.SubprocessError):
        return None, None
    for line in reversed([x for x in log if x.strip()]):           # oldest first
        h, ct = line.split()
        try:
            b = json.loads(subprocess.run(["git", "show", f"{h}:{path}"], cwd=ROOT, capture_output=True, text=True,
                                          timeout=120).stdout)
        except (ValueError, OSError, subprocess.SubprocessError):
            continue
        if b.get("built_ts") == built_ts:
            return int(ct), h[:12]
    return None, None


def build_one(cid, row, boards_dir, exports_dir, detail, log=print):
    import dfs_learn as L
    import dk_postgame as PG
    import dk_standings
    import nfl_dfs
    from research.dk_postgame_build import find_export, sleeper_points
    summ = _load(os.path.join(FIELDS, f"dk_field_{cid}.json"))
    dg = int(row["draft_group_id"])
    lock = nfl_dfs.iso_ts(row["starts"])
    boards = {s: _load(os.path.join(boards_dir, f"tourney-{dg}{suf}.json"))
              for s, suf in (("board", ""), ("board_pick", "-pick"))}
    doc = {"contest_id": int(cid), "name": row.get("name"), "kind": row.get("kind"), "lock_ts": lock,
           "draft_group_id": dg, "graded": [], "excluded": [], "built_by": "research/dfs_learn_build.py"}
    snaps = []
    for source, b in boards.items():
        if not b:
            continue
        mins = round((lock - int(b.get("built_ts") or 0)) / 60.0, 1)
        snap, why = L.snapshot_from_board(
            b, cid, source, lock_ts=lock,
            capture=(f"retro: the last {'picked ' if source == 'board_pick' else ''}board the data branch holds "
                     f"(errors/tourney-{dg}{'-pick' if source == 'board_pick' else ''}.json), built {mins:g} min "
                     "before lock -- not a lock-time capture"))
        if snap is None:
            doc["excluded"].append({"contest_id": int(cid), "source": source, "name": row.get("name"),
                                    "kind": row.get("kind"), "lock_ts": lock, "built_ts": b.get("built_ts"),
                                    "excluded": why})
            log(f"[learn] {cid} {source}: excluded ({why})")
            continue
        ts, commit = data_branch_first_seen(dg, "-pick" if source == "board_pick" else "", b.get("built_ts"))
        snap["server_seen"] = (
            {"ts": ts, "before_lock": ts < lock,
             "how": f"first pulled from the server by the error-log workflow (data branch commit {commit})"}
            if ts is not None else {"ts": None, "before_lock": False, "how": "no server-clock evidence"})
        if not snap["server_seen"]["before_lock"]:
            snap["capture"] += " -- not seen by the server before lock (graded, never pooled)"
        snaps.append(snap)
    ex = find_export(exports_dir, cid)
    if ex:
        text, _sha = dk_standings.read_text(ex)
        kit, mine = L.kit_from_export(text, summ, detail, L.want_keys(list(boards.values()), cid), username=None)
        assert not mine
        reg = _regression_counts(text, summ, boards["board"]) if int(cid) == REG_CID else None
        del text
    else:
        reg = None
        if summ.get("kind") == "classic" and boards["board"]:
            y, m = int(row["starts"][:4]), int(row["starts"][5:7])
            try:
                import dk
                pool = dk.players(dg) or None
            except Exception as e:
                log(f"[learn] {cid}: no DraftKings pool ({type(e).__name__}); the board's players stand in")
                pool = None
            pts = sleeper_points(pool or [dict(p, position=p.get("pos")) for p in boards["board"].get("players") or []],
                                 y if m >= 3 else y - 1, int(boards["board"]["slate"]["week"]))
            src = ("Sleeper's box scores scored by DraftKings' rules (no export at hand; a figure can differ from "
                   "DraftKings')")
        else:
            pts, src = PG.points_from_summary(summ), "the summary's listed players (its 40 most owned)"
        kit = L.summary_kit(summ, detail, pts, src)
    for snap in snaps:
        doc["graded"].append({"snapshot": snap, "grade": L.grade(snap, kit, summ)})
    doc["kit_sha"] = kit["sha256"]
    _write(f"kit_{cid}.json", kit)
    _write(f"graded_{cid}.json", doc)
    for g in doc["graded"]:
        lst = g["grade"]["lists"]
        log(f"[learn] {cid} {g['snapshot']['source']} ({g['grade']['tier']}): "
            + ", ".join(f"{k} {v['cashed']}/{v['scored']}" for k, v in sorted(lst.items()) if v.get("scored")))
    return doc, kit, reg


def _regression_counts(text, summ, board):
    """From the LV @ CLE export: the share of entries whose lineup holds only the board's players (the field
    model's universe), and the real most-copied build's share. Counts only."""
    import dk_standings
    names = {" ".join(str(p["name"]).split()) for p in board.get("players") or []}
    n = inside = 0
    for r in __import__("csv").reader(text.splitlines()[1:]):
        if len(r) < 6:
            continue
        try:
            lu = dk_standings.parse_lineup(r[5])
        except ValueError:
            lu = None
        if not lu:
            continue
        n += 1
        inside += all(nm in names for _s, nm in lu)
    return {"entries_with_lineup": n, "in_universe": inside, "in_universe_pct": round(100.0 * inside / n, 2)}


def regression(board, kit, grade_doc, counts):
    """A lineup the LV @ CLE board printed (the top-1% list's #2): production's own expected-copies arithmetic
    rebuilt from the served board, beside the export's real count."""
    import numpy as np
    import dfs_tourney as T
    import dfs_learn as L
    P = board["players"]
    idx, _W, _ok = T.enumerate_showdown(P, 50000, cpt_mult=1.5)
    f, beta = T.field_weights(P, idx, cpt_mult=1.5)
    C = T.contest_capacity(board["contest"])
    names = [p["name"] for p in P]
    ci = names.index(REG_LINEUP[0])
    fl = sorted(names.index(n) for n in REG_LINEUP[1])
    hit = [int(i) for i in np.where(idx[:, 0] == ci)[0] if sorted(idx[i, 1:].tolist()) == fl]
    i = hit[0]
    proj = np.asarray([float(p.get("proj") or 0.0) for p in P])
    mu = proj[idx[:, 0]] * 1.5 + proj[idx[:, 1:]].sum(axis=1)
    key = L.lineup_key([("CPT", REG_LINEUP[0])] + [("FLEX", x) for x in REG_LINEUP[1]], "showdown")
    row = next(r for k in ("top_top1", "top_money", "top_win", "top_ev") for r in board.get(k) or []
               if r["captain"] == REG_LINEUP[0] and sorted(r["flex"]) == sorted(REG_LINEUP[1]))
    g = next(x["grade"]["lineups"][key] for x in grade_doc["graded"] if x["snapshot"]["source"] == "board")
    top = int(np.argmax(f))
    real = int(kit["copies"][key])
    out = {
        "contest_id": REG_CID, "lineup": {"captain": REG_LINEUP[0], "flex": list(REG_LINEUP[1]), "key": key},
        "board_printed_expected_copies": row["expected_copies"],
        "formula": "expected_copies = C x f_i (dfs_tourney.build_showdown: copies = C * f); C = contest_capacity = "
                   "DraftKings' maximum entries; f = field_weights = softmax(beta x projected points) over every "
                   "legal lineup of the board's players, beta bisected so the most popular lineup holds "
                   "FIELD_TOP_SHARE (0.2%). So C x f_i = C x 0.002 x exp(-beta x (mu_top - mu_i)).",
        "inputs": {"C": int(C), "beta": float(beta), "top_share": float(f.max()), "mu_top": float(mu.max()),
                   "mu_lineup": float(mu[i]), "universe": int(len(idx)), "lineups_legal_stamped": board.get("lineups_legal"),
                   "beta_stamped": (board.get("field_model") or {}).get("beta")},
        "f": float(f[i]), "c_times_f": float(C * f[i]), "field_rank": int((f > f[i]).sum()) + 1,
        "chalk": {"captain": names[idx[top, 0]], "flex": sorted(names[k] for k in idx[top, 1:]),
                  "expected_copies": float(C * f[top])},
        "players": [{k: p.get(k) for k in ("name", "team", "pos", "salary", "cpt_salary", "proj")} for p in P],
        "real": {"copies": real, "points": g["points"], "rank": g["rank"], "tied_entries": g["level"],
                 "copies_include": "every entry in the export holding this exact lineup",
                 "real_share_pct": round(100.0 * real / counts["entries_with_lineup"], 4),
                 "model_share_pct": round(100.0 * float(f[i]), 4),
                 "most_copied": None},
        "universe_check": counts,
        "ratio": round(real / float(C * f[i]), 3), "log_ratio": round(math.log(real / float(C * f[i])), 3),
        "reading": None}
    return out


def main(argv):
    import dfs_learn as L
    boards_dir = argv[0]
    exports = argv[argv.index("--exports") + 1] if "--exports" in argv else None
    cache = argv[argv.index("--details") + 1] if "--details" in argv else None
    index = _load(os.path.join(FIELDS, "index.json"))
    details = _details(sorted(index), cache)
    rows, docs, reg = [], [], None
    for cid in sorted(index, key=lambda c: index[c]["starts"]):
        doc, kit, counts = build_one(cid, index[cid], boards_dir, exports, details.get(str(cid)) or {})
        docs.append(doc)
        for g in doc["graded"]:
            rows.extend(r for r in L.rows_from(g["snapshot"], g["grade"]) if r["in_pool"])
        if counts:
            b = _load(os.path.join(boards_dir, f"tourney-{index[cid]['draft_group_id']}.json"))
            reg = regression(b, kit, doc, counts)
            summ = _load(os.path.join(FIELDS, f"dk_field_{cid}.json"))
            mc = (summ.get("duplicates") or {}).get("most_copied") or []
            if mc:
                reg["real"]["most_copied"] = {"lineup": mc[0]["lineup"], "copies": mc[0]["copies"],
                                              "share_pct": round(100.0 * mc[0]["copies"] / counts["entries_with_lineup"], 3)}
            reg["reading"] = (
                f"The arithmetic is production's and reproduces the printed {reg['board_printed_expected_copies']}: "
                f"{reg['inputs']['C']:,} x {reg['f']:.4e} = {reg['c_times_f']:.4f}. The lineup projected "
                f"{reg['inputs']['mu_top'] - reg['inputs']['mu_lineup']:.2f} points under the universe's top lineup, so "
                f"the softmax gave it exp(-{reg['inputs']['beta']:.4f} x that) = "
                f"{reg['f'] / reg['inputs']['top_share']:.4f} of the 0.2% top share. The real field held it "
                f"{reg['real']['copies']} times ({reg['real']['real_share_pct']}% of entries, {reg['ratio']}x the "
                "model). The formula is what it says -- the expected count of identical entries among all C entries "
                "if each were drawn independently from the softmax field -- with two caveats on its MEANING, both "
                "small: the C entries include any we entered ourselves, and "
                f"the universe is the board's {len(reg['players'])} players while "
                f"{100 - counts['in_universe_pct']:.2f}% of real entries held someone else. The miss is the FIELD: "
                "a softmax on our projections pinned at a 0.2% top share (one 2021 contest) where the real top build "
                f"held {reg['real']['most_copied']['share_pct'] if reg['real']['most_copied'] else '-'}%.")
    rec = L.record_from_rows(r for r in rows if r["seen"])
    rec["pc_clock_only"] = dict(L.record_from_rows(r for r in rows if not r["seen"]), what=L.PC_CLOCK_NOTE)
    cards = []
    for d in docs:
        for g in d["graded"]:
            cards.append(L._card(g["snapshot"], g["grade"]))
        cards.extend(d["excluded"])
    rec["contest_cards"] = sorted(cards, key=lambda x: -(x.get("lock_ts") or 0))
    rec["regression"] = reg
    rec["built"] = ("committed: retro snapshots of the boards the data branch holds, graded on the standings exports "
                    "where at hand, else on the committed summaries")
    if reg:
        _write(f"regression_{REG_CID}.json", reg)
    _write("record.json", rec)
    print(json.dumps({k: rec[k] for k in ("contests", "kinds", "cannot_judge_yet")}, indent=1))


def refresh_record():
    """Recompute record.json's figures from the COMMITTED graded files alone (no boards, exports or details needed):
    the snapshots and grades are frozen, so this is exactly the pool main() builds, re-read through the current
    record code -- run after the record's own shape changes (2026-12-16: the format splits). Every section the
    builder adds beside the figures (contest cards, the regression, the build note) is kept as it was."""
    import dfs_learn as L
    rows = []
    out = L.COMMITTED_DIR
    for f in sorted(os.listdir(out)):
        if f.startswith("graded_"):
            for g in _load(os.path.join(out, f))["graded"]:
                rows.extend(r for r in L.rows_from(g["snapshot"], g["grade"]) if r["in_pool"])
    old = _load(os.path.join(out, "record.json"))
    rec = L.record_from_rows(r for r in rows if r["seen"])
    rec["pc_clock_only"] = dict(L.record_from_rows(r for r in rows if not r["seen"]), what=L.PC_CLOCK_NOTE)
    for k in ("contest_cards", "regression", "built"):
        if k in old:
            rec[k] = old[k]
    _write("record.json", rec)
    print(json.dumps({k: rec[k] for k in ("contests", "kinds", "cannot_judge_yet")}, indent=1))


if __name__ == "__main__":
    if sys.argv[1:] == ["--refresh-record"]:
        refresh_record()
    else:
        main(sys.argv[1:])
