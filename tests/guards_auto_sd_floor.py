"""Guards for the showdown board's captain floor, shown where it bound (2026-12-03; an outside review of LV @ CLE).

The board's `cpt_ok` (dfs_tourney.build_nfl_showdown) requires our captain to cost nfl_dfs._SD_MIN_CPT_SALARY
($11,000) as captain once three or more eligible captains do, but the stamped `rules` list (nfl_dfs._SD_RULES) never
said so. On LV @ CLE the winner (Michael Mayer, $7,200 as captain) and 15 more of the 37 lineups ranked 470th or
better failed ONLY that rule. The floor is now named at SERVE time (`rules_display`) from the board's own players:
no stored board, showdown capture (sd_capture replays boards byte for byte) or registration changes.

    SFL1  sd_captain_floor_note names the floor only when it bound: 3+ eligible captains at $11,000+ (field-only men
          and kickers/defenses never count); waived for a picked captain
    SFL2  the route adds `rules_display` (the stamp plus the floor) to a showdown board and leaves `rules` as stamped
    SFL3  the card prints rules_display when present; the chalk's copies are labelled the field model's experimental
          estimate; the build still stamps nfl_dfs._SD_RULES unchanged (six rules), so stored boards do not move
    SFL4  the card lists EVERY player the board left out (`excluded`) with the board's own reason and whether the
          field still plays him, and the players DraftKings itself lists as unavailable (`slate.dropped`); a board
          that hit its row cap (40 showdown / 60 classic, the unprojected first) says so and names the field-only men
          it lost (12 of 14 stored classic boards held 60 unprojected rows and none of their depth-gated men) (KC @ LAR, 2026-12-03: Xavier Smith and Max Klare had reasons the card never showed);
          the EV column says it is a modeled GROSS payout before the entry fee

    python3 tests/guards_auto_sd_floor.py      # exits 1 on any failed check
"""
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def _p(name, pos, cpt, field_only=False):
    return {"name": name, "pos": pos, "team": "AAA", "salary": int(cpt / 1.5), "cpt_salary": cpt,
            "field_only": field_only, "proj": 10.0}


def run(ck):
    import nfl_dfs as N
    rich3 = [_p("Q One", "QB", 15000), _p("R Two", "RB", 13500), _p("W Three", "WR", 12000), _p("T Cheap", "TE", 7200)]
    two = rich3[:2] + [_p("W Low", "WR", 10500), _p("T Cheap", "TE", 7200)]
    fo = rich3[:2] + [_p("W Extra", "WR", 12000, field_only=True), _p("K Big", "K", 12000)]
    n3, n2, nfo = N.sd_captain_floor_note(rich3), N.sd_captain_floor_note(two), N.sd_captain_floor_note(fo)
    npk = N.sd_captain_floor_note(rich3, {"captain": "T Cheap"})
    ck("SFL1 the captain floor is named only where it bound: three captains at $11,000+ name it ($11,000, how many, "
       "the picker's way round it); two do not; a field-only man and a kicker never count; a picked captain is "
       "named as waived",
       len(n3) == 1 and "$11,000+" in n3[0] and "3 such captains" in n3[0] and "player picker" in n3[0]
       and n2 == [] and nfo == [] and "waived for your captain, T Cheap" in npk[0], str((n3, n2, nfo, npk)))

    import boardshare
    import app as A
    tmp = tempfile.mkdtemp(prefix="sdfloor_")
    saved = boardshare._DIR
    try:
        boardshare._DIR = tmp
        rules = list(N._SD_RULES)
        boardshare.put("sd_tourney_nfl_424242", {"kind": "showdown", "built_ts": int(time.time()), "players": rich3,
                                                  "rules": rules})
        with A.app.test_request_context("/api/dfs/tourney?sport=nfl&dg=424242"):
            r = A.api_dfs_tourney()
        j = r.get_json() if hasattr(r, "get_json") else r[0].get_json()
        boardshare.put("sd_tourney_nfl_434343", {"kind": "showdown", "built_ts": int(time.time()), "players": two,
                                                  "rules": rules})
        with A.app.test_request_context("/api/dfs/tourney?sport=nfl&dg=434343"):
            r2 = A.api_dfs_tourney()
        j2 = r2.get_json() if hasattr(r2, "get_json") else r2[0].get_json()
    finally:
        boardshare._DIR = saved
        shutil.rmtree(tmp, ignore_errors=True)
    ck("SFL2 the route serves `rules_display` = the board's stamped rules + the captain floor where it bound (and "
       "just the stamp where it did not); `rules` stays exactly as the board stamped it",
       j.get("rules") == rules and j.get("rules_display") == rules + n3
       and j2.get("rules") == rules and j2.get("rules_display") == rules, str((j.get("rules_display"), j2.get("rules_display")))[:400])

    js = open(os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read()
    src = open(os.path.join(_ROOT, "dfs_tourney.py"), encoding="utf-8").read()
    ck("SFL3 the tournament card prints rules_display when present; the chalk's copies say they are the field model's "
       "experimental estimate; the build still stamps list(nfl_dfs._SD_RULES), six rules, so no stored board moves",
       "(d.rules_display || d.rules).map(escapeHtml)" in js
       and 'experimental: the field model\'s estimate' in js
       and '"rules": list(nfl_dfs._SD_RULES)' in src and len(N._SD_RULES) == 6)

    import json as _json
    import re as _re
    import subprocess as _sp
    m = _re.search(r"\nfunction _dfsTourneyLeftOut\(d\) \{.*?\n\}\n", js, _re.S)
    out = ""
    if m:
        ex = [{"name": f"P{i}", "pos": "WR", "team": "LAR", "why": f"WR{i} by depth chart", "field": i % 3 == 0}
              for i in range(26)] + [{"name": "<b>x</b>", "pos": "TE", "team": "KC", "why": "TE3 by depth chart"}]
        # a stored classic board: 60 rows (the board's cap), every one unprojected, its depth-gated men lost
        cl = {"kind": "classic", "excluded": [{"name": f"N{i}", "pos": "WR", "team": "KC", "why": "no projection this week"}
                                              for i in range(60)],
              "slate": {"field_only": ["Xavier Smith", "N3"], "dropped": [f"D{i}" for i in range(40)]}}
        code = ("const escapeHtml=(s)=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');"
                + m.group(0) + "process.stdout.write(_dfsTourneyLeftOut(" + _json.dumps({"excluded": ex}) + ")"
                + " + '|' + _dfsTourneyLeftOut({excluded: []}) + '|' + _dfsTourneyLeftOut({excluded: [], slate: "
                + "{dropped: ['Puka Nacua', '<i>y</i>']}}) + '|' + _dfsTourneyLeftOut(" + _json.dumps(cl) + "));")
        try:
            out = _sp.run(["node", "-e", code], capture_output=True, text=True, timeout=30).stdout
        except (OSError, _sp.SubprocessError) as e:
            out = f"node: {e}"
    shown, empty, drop, capd = (out.split("|", 3) + ["", "", ""])[:4] if "|" in out else (out, "x", "", "")
    ck("SFL4 the tournament card lists every left-out player with the board's own reason (all of them, never the "
       "first few), marks the ones the field still plays, names DraftKings' own unavailable players, says when the "
       "board's own row cap cut the list and names the field-only men it lost, and escapes "
       "names; nothing when nothing was left out; the "
       "EV column is labelled a modeled GROSS payout before the entry fee",
       bool(m) and shown.count("<li>") == 27 and "P25" in shown and "WR25 by depth chart" in shown
       and shown.count("(the field still plays him)") == 9 and "&lt;b&gt;x&lt;/b&gt;" in shown and empty == ""
       and "2 on DraftKings' list" in drop and "Puka Nacua" in drop and "&lt;i&gt;y&lt;/i&gt;" in drop
       and "as unavailable" in drop and "<li>" not in drop and "may be cut short" not in shown
       and "at least 101 on DraftKings' list" in capd and "may be cut short" in capd and capd.count("<li>") == 60
       and "the board keeps the first 40" in capd and "at least" not in shown + drop
       and "Xavier Smith" in capd.split("depth or roster gate")[-1] and "N3." not in capd
       and "${_dfsTourneyLeftOut(d)}" in js and "GROSS payout of one entry, before the" in js
       and ">EV payout</th>" in js, out[:300])


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
