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


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
