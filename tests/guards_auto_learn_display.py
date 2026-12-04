"""Guards for the calibration notes beside the tournament board's figures (2026-12-02; dfs_learn.claim_notes,
static/dfslearn.js, static/app.js renderDfsTourney). Runs in the suite's AUTO section; alone:
python3 tests/guards_auto_learn_display.py

The owner: "do not present a lineup as having high tournament expected value if its projected payout ignores
realistic duplication" and "display uncertainty and confidence intervals; do not imply more simulations make an
inaccurate model accurate". DISPLAY ONLY. Each check names the failure it would catch: a ratio on the board that is
not the record's, a claim shown as judged below the rule (or a judged one hidden), a board figure rescaled by a
ratio, a verdict drawn from snapshots the server never saw before lock, the duplication warning missing beside a
shared lineup's EV, a server string reaching the page unescaped.
"""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")
D = os.path.join(ROOT, "research", "data", "dfs_learn")


def _synthetic():
    """A record where showdown cash is judged (6 contests, ~60 claimed hits) and showdown top 1% is not."""
    import dfs_learn as L
    rng = random.Random(11)
    rows = []
    for cid in range(6):
        for i in range(40):
            p = rng.choice([0.2, 0.3, 0.4])
            rows.append({"contest_id": cid, "kind": "showdown", "entries": 40000, "tier": "exact", "in_pool": 1,
                         "seen": 1, "claim_cash": p, "hit_cash": int(rng.random() < p * 0.6), "claim_top1": 0.02,
                         "hit_top1": int(rng.random() < 0.01), "claim_ev": 30.0, "payout": 5.0, "fee": 25.0,
                         "claim_copies": 4.0, "real_copies": 11})
        rows.append({"contest_id": cid, "kind": "showdown", "in_pool": 2, "seen": 1, "claim_top1": 0.5,
                     "hit_top1": int(cid % 2 == 0), "tier": "exact"})
    rec = L.record_from_rows(iter(rows))
    rec["pc_clock_only"] = L.record_from_rows(iter([]))
    return rec


def run(ck):
    import dfs_learn as L

    # ---- LD1: every note is the record's own number, under the rule ----------------------------------------------
    rec = json.load(open(os.path.join(D, "record.json")))
    notes = L.claim_notes(rec)
    bad = []
    for kind in ("classic", "showdown"):
        for tier, R in (("verified", rec), ("pc_clock", rec["pc_clock_only"])):
            for claim in ("cash", "money", "top1", "top01", "win", "win_any"):
                cell = R["claims"][claim]["by_kind"].get(kind)
                n = notes[kind][claim][tier]
                if not cell:
                    ok = n["contests"] == 0 and n["judged"] is False
                elif cell["judged"]:
                    ok = (f"realized {cell['observed_over_claimed']:.2f}x" in n["text"]
                          and f"over {cell['contests']} contest" in n["text"] and n["judged"] is True
                          and n["ratio"] == cell["observed_over_claimed"] and n["se"] == cell["ratio_se_by_contest"])
                    if cell["ratio_se_by_contest"] is not None:
                        ok = ok and f"(SE {cell['ratio_se_by_contest']:.2f})" in n["text"] \
                            and n["short"].endswith(f"{cell['observed_over_claimed']:.2f}x ±{cell['ratio_se_by_contest']:.2f} ({cell['contests']})")
                else:
                    ok = (n["text"].startswith(f"cannot be judged yet ({cell['contests']} contest") and n["judged"] is False
                          and "not judged yet" in n["short"])
                if not ok:
                    bad.append((kind, tier, claim, n["text"][:60]))
            cp = (R["copies"].get("by_kind") or {}).get(kind)
            nc = notes[kind]["copies"][tier]
            if cp:
                grp = [g["ratio"] for g in R["copies"]["groups"] if g["kind"] == kind and g["ratio"] is not None]
                if not (nc["low"] == min(grp) and nc["high"] == max(grp) and f"over {cp['contests']} contest" in nc["text"]
                        and (("below the rule" in nc["text"]) == (not cp["judged"]))):
                    bad.append((kind, tier, "copies", nc["text"][:60]))
            ev = (R["ev"].get("by_kind") or {}).get(kind)
            ne = notes[kind]["ev"][tier]
            if ev and (ev["judged"] != bool(R["claims"]["win_any"]["by_kind"].get(kind, {}).get("judged"))
                       or (not ev["judged"] and not ne["text"].startswith("cannot be judged yet"))):
                bad.append((kind, tier, "ev", ne["text"][:60]))
            pt = (R["portfolio_top1"]["by_kind"] or {}).get(kind)
            npt = notes[kind]["portfolio_top1"][tier]
            if pt and npt["contests"] != pt["contests"]:
                bad.append((kind, tier, "portfolio", npt["text"][:60]))
    syn = _synthetic()
    sn = L.claim_notes(syn)["showdown"]
    sc, st = syn["claims"]["cash"]["by_kind"]["showdown"], syn["claims"]["top1"]["by_kind"]["showdown"]
    ck("LD1 every word beside a board figure is the record's own number under its rule: a judged claim reads "
       "'realized R x (SE s) over n contests' with the record's R, s and n to two places, an unjudged one "
       "'cannot be judged yet (n contests)'; copies read the lowest and highest real/expected of the record's own "
       "groups and say when they are below the rule; EV is judged only when first place is; the verdict is the "
       "VERIFIED tier's and the PC-clock tier is said apart (on the committed record and on a synthetic one where "
       "showdown cash IS judged)",
       not bad and sc["judged"] and not st["judged"]
       and sn["cash"]["verified"]["text"] == f"realized {sc['observed_over_claimed']:.2f}x (SE {sc['ratio_se_by_contest']:.2f}) over 6 contests"
       and sn["top1"]["verified"]["text"] == "cannot be judged yet (6 contests)"
       and sn["cash"]["verified"]["short"] == f"{sc['observed_over_claimed']:.2f}x ±{sc['ratio_se_by_contest']:.2f} (6)"
       and sn["portfolio_top1"]["verified"]["contests"] == 6
       and notes["showdown"]["top1"]["verified"]["text"] == "cannot be judged yet (1 contest)"     # KC @ LAR 12-03
       and notes["showdown"]["top1"]["pc_clock"]["judged"] is True,
       str(bad[:4]))

    # ---- LD2: no claim is rescaled; the board prints its own figures ---------------------------------------------------
    js = open(os.path.join(ROOT, "static", "dfslearn.js")).read()
    app = open(os.path.join(ROOT, "static", "app.js")).read()
    rend = app[app.index("function renderDfsTourney(d)"):app.index("function initDfsPicker()")]
    board_js = js[js.index("let _dlRec = null;"):]
    arith = re.compile(r"(observed_over_claimed|paid_over_claimed|\.ratio\b|\.se\b)\s*[*/]|[*/]\s*[\w.]*(observed_over_claimed|paid_over_claimed|\.ratio\b)")
    import inspect
    src = inspect.getsource(L.claim_notes) + inspect.getsource(L._note) + inspect.getsource(L._short)
    ck("LD2 no claim is rescaled: the board's cells still print the board's own figures with the same formatters "
       "(top 1%, top 0.1%, first place, cash / win money, EV, copies) and the notes sit only in titles and a separate "
       "row; nothing on the page multiplies or divides by a record ratio, and the server's notes are built from the "
       "record alone (no board figure enters claim_notes)",
       '<b>${pct(r.top1_pct, 1)}</b></td>' in rend and '${pct(r.top01_pct, 2)}${dfsRareTag(r, "top01")}</td>' in rend
       and '${pct(r.win_pct, 3)}${dfsRareTag(r, "first")}</td>' in rend
       and '<b>${pct(r.money_pct != null ? r.money_pct : r.cash_pct, 1)}</b></td>' in rend
       and '">${pct(r.cash_pct, 0)}</td>' in rend and '">${money(evOf(r))}' in rend
       and not arith.search(board_js) and not arith.search(rend)
       and "toFixed" not in board_js and "def claim_notes(rec):" in src and "board" not in inspect.signature(L.claim_notes).parameters,
       "")

    # ---- LD3: wired beside every claimed figure, mobile-friendly and escaped ------------------------------------------
    # every note field reaches the page through _dlEsc: a raw ${n.x} / ${N[...]} insertion is the failure (the one
    # template that inserts them raw, dfsClaimTitle's, is escaped as a whole and checked on its own)
    title_fn = board_js[board_js.index("function dfsClaimTitle("):board_js.index("function dfsCalRow(")]
    raw_ins = re.compile(r"\$\{\s*(?:n\.|n\[|N\.|N\[)")
    ck("LD3 every board table (portfolio and lists, classic and showdown) carries the history row under its header "
       "and a title on each claimed cell; a lineup the board expects to share (2+ copies) shows the duplication "
       "flag beside its EV, the chalk too; the portfolio's coverage line, the summary and the fold under the head; "
       "small type inside the existing sideways scroller; every server string escaped; no inline handler",
       '${typeof dfsCalRow === "function" ? dfsCalRow(calK, list) : ""}' in rend
       and all(f'ct("{c}"' in rend for c in ("top1", "top01", "win", "money", "cash", "ev"))
       and rend.count("dfsDupFlag(calK, r.expected_copies)") == 1 and "dfsDupFlag(calK, chalk.expected_copies)" in rend
       and 'typeof dfsPortCal === "function" ? dfsPortCal(calK)' in rend
       and 'typeof dfsCalSummary === "function" ? dfsCalSummary(calK)' in rend
       and "dfsCopiesCell(calK, r.expected_copies)" in rend and '<div style="overflow-x:auto"><table' in rend
       and "DL_DUP_COPIES = 2" in js and "font-size:0.68rem" in js and "onclick" not in js
       and not raw_ins.search(board_js.replace(title_fn, "")) and "return _dlEsc(`board claims ${shown}" in title_fn
       and "return _dlEsc(`board claims ${shown}" in js)

    # ---- LD4: what the numbers mean ---------------------------------------------------------------------------------------
    fold = js[js.index("function dfsMeaningHtml(kind)"):]
    ck("LD4 the 'What these numbers mean' fold says simulated (the board) vs historical (the learning record, verified "
       "or PC clock) vs real money (the REAL entries card), what calibration and the judgement rule mean, why more "
       "worlds do not fix a field model (cl_worlds.md's measured figures: +0.004 / +0.010 points, 1.47 SE, a 1.2M field "
       "bought nothing, in-sample first place and EV 2-4x high), and the sample sizes from the record",
       all(w in fold for w in ("What these numbers mean", "<b>Simulated.</b>", "<b>Historical.</b>", "<b>Real money.</b>",
                               "<b>Calibration.</b>", "More simulations do not fix the model", "research/reports/cl_worlds.md",
                               "+0.004", "+0.010", "1.47 SE", "1.2M", "2-4x", "<b>Sample sizes.</b>",
                               "r.pc_clock_only", "(r.kinds || {})[kind]", "never applied to the board's figures"))
       and all(x in open(os.path.join(ROOT, "research", "reports", "cl_worlds.md")).read()
               for x in ("+0.004", "+0.010", "1.47 SE", "2-4x")))

    # ---- LD5: the route carries the notes; the helpers run on the committed record (Node, where installed) ---------
    loaded, _ts = L.load_record()
    node = shutil.which("node")
    node_ok, node_detail = True, "node not installed: static checks only"
    if node:
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "rec.json"), "w") as fh:
            json.dump(dict(loaded), fh)
        harness = os.path.join(tmp, "h.js")
        with open(harness, "w") as fh:
            fh.write("const fs = require('fs');\n" + open(os.path.join(ROOT, "static", "dfslearn.js")).read() + """
_dlRec = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const out = {row: dfsCalRow('showdown', 'top_top1'), rowc: dfsCalRow('classic', 'top_money'),
             title: dfsClaimTitle('showdown', 'top1', '4.3% <x>'), dup: dfsDupFlag('showdown', 6.4),
             nodup: dfsDupFlag('showdown', 1.2), port: dfsPortCal('showdown'), sum: dfsCalSummary('showdown')};
process.stdout.write(JSON.stringify(out));
""")
        try:
            res = subprocess.run([node, harness, os.path.join(tmp, "rec.json")], capture_output=True, text=True,
                                 timeout=60)
            o = json.loads(res.stdout)
            n = loaded["notes"]["showdown"]
            node_ok = (n["top1"]["pc_clock"]["short"].replace("±", "±") in o["row"] and n["top1"]["verified"]["short"] in o["row"]
                       and o["row"].count("<td") == 1 + 6 and o["rowc"].count("<td") == 1 + 7
                       and loaded["notes"]["classic"]["money"]["pc_clock"]["short"] in o["rowc"]
                       and "board claims 4.3% &lt;x&gt;" in o["title"] and "<x>" not in o["title"]
                       and "⚠ dup" in o["dup"] and "67 real" in o["dup"] and o["nodup"] == ""
                       and n["portfolio_top1"]["pc_clock"]["text"] in o["port"].replace("&#39;", "'")
                       and "What these numbers mean" in o["sum"])
            node_detail = res.stderr[-300:] if not node_ok else ""
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            node_ok, node_detail = False, f"{type(e).__name__}: {e}"
    ck("LD5 the route's record carries the notes (load_record adds claim_notes to the stored numbers), and the "
       "page's helpers, run on the committed record, print the notes verbatim: the history row has one cell per "
       "claimed column (6 showdown, 7 classic), a cell title escapes the board's own figure, the duplication flag "
       "shows at 6.4 expected copies with the measured range and the LV @ CLE example and not at 1.2",
       loaded and loaded["notes"] == L.claim_notes(json.load(open(os.path.join(D, "record.json")))) and node_ok,
       node_detail)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
