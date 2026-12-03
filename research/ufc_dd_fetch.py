"""UFC deep dive, step 1: the bout table, built by PRODUCTION code.

For every completed UFC bout of the requested years (ufc_backtest.bouts: both
athletes known, a winner flagged) this stores

  * the bout's date, the two ESPN athlete ids, the winner and ESPN's de-vigged
    closing moneyline (ufc_backtest's own market);
  * each fighter's POINT-IN-TIME rating exactly as ufc_backtest.predict builds
    it (ufc_data.fighter_rating(fid, as_of=bout date)) -- including the parts of
    it that are NOT point-in-time (career_profile is today's record);
  * the bout's realised box score (round, clock, method, sig. strikes,
    takedowns, knockdowns, scheduled rounds) for the method/round and
    DraftKings-points checks;
  * each fighter's bio (date of birth, reach, stance) and today's career record.

Output: research/data/ufc_dd/bouts.json (compact; no names). Network needed
once; later steps read only that file.

    python3 research/ufc_dd_fetch.py 2024 2025 2026
"""
import concurrent.futures as cf
import sys
import time

import ufc_dd_common as C

racing, ufc_data, ufc_backtest, ufc_sim = C.install()

# realised box columns kept per fighter (ESPN abbreviations): significant and
# total strikes landed, sig. attempts, takedowns landed/attempted, knockdowns,
# control seconds, reversals, advances, submission attempts
BOX = ("SSL", "TSL", "SSA", "TDL", "TDA", "KD", "TIC", "RV", "AD", "SM")

_KEEP = ("fights", "record_w", "record_l", "ss_pm", "ss_absorbed_pm", "str_def", "td_p15",
         "td_def", "kd_p15", "finish_rate", "durability", "sos")


def _slim(r):
    out = {k: r.get(k) for k in _KEEP if r.get(k) is not None}
    c = r.get("career")
    if c:
        out["career"] = [c["w"], c["l"], c["ko_wins"], c["sub_wins"],
                         round((1 - c["durability"]) * c["fights"]), c.get("title_fights", 0)]
    return out


def event_rows(year):
    """Realised detail per bout: {(date, a, b): {...}} read from the event JSON."""
    d = C.get_json(f"{ufc_backtest.CORE}/events?limit=1000&dates={year}")
    refs = [i["$ref"] for i in d.get("items") or []]
    out = {}

    def one(ref):
        rows = []
        try:
            ev = C.get_json(ref)
        except Exception:
            return rows
        for c in ev.get("competitions") or []:
            cs = c.get("competitors") or []
            if len(cs) != 2:
                continue
            ids = [ufc_backtest._athlete_id((x.get("athlete") or {}).get("$ref")) for x in cs]
            if not all(ids):
                continue
            row = {"ev": ev.get("id"), "comp": c.get("id"), "start": c.get("date"),
                   "rounds": ((c.get("format") or {}).get("regulation") or {}).get("periods", 3),
                   "seg": (c.get("cardSegment") or {}).get("name"),
                   "wc": (c.get("type") or {}).get("abbreviation")}
            try:
                st = C.get_json(c["status"]["$ref"])
                row["period"] = st.get("period")
                row["clock"] = st.get("displayClock")
                row["method"] = ufc_data._method(st.get("result"))
                row["result"] = ((st.get("result") or {}).get("name") or (st.get("result") or {}).get("displayName"))
                row["state"] = ((st.get("type") or {}).get("name"))
            except Exception:
                pass
            # the book's line as ESPN carries it: opening and closing moneyline per
            # athlete and the total-rounds line (ufc_backtest reads only `moneyLine`)
            try:
                o = C.get_json(c["$ref"].split("?")[0] + "/odds")
                it = (o.get("items") or [])
                if it:
                    rec = C.get_json(it[0]["$ref"])
                    od = {"prov": (rec.get("provider") or {}).get("name"),
                          "ou": rec.get("overUnder"), "over": rec.get("overOdds"), "under": rec.get("underOdds")}
                    for side in ("homeAthleteOdds", "awayAthleteOdds"):
                        sd = rec.get(side) or {}
                        aid = ufc_backtest._athlete_id((sd.get("athlete") or {}).get("$ref"))
                        if aid in ids:
                            t = "a" if aid == ids[0] else "b"
                            od["ml_" + t] = sd.get("moneyLine")
                            od["open_" + t] = (((sd.get("open") or {}).get("moneyLine") or {}).get("american"))
                            od["close_" + t] = (((sd.get("close") or {}).get("moneyLine") or {}).get("american"))
                    row["odds"] = od
            except Exception:
                pass
            for tag, x in zip("ab", cs):
                try:
                    sm = ufc_data._stat_map(C.get_json(x["statistics"]["$ref"]))
                    row["box_" + tag] = [int(sm.get(k, 0)) for k in BOX]
                except Exception:
                    row["box_" + tag] = None
            rows.append(((c.get("date") or "")[:10], ids[0], ids[1], row))
        return rows
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for got in ex.map(one, refs):
            for date, a, b, row in got:
                out[(date, a, b)] = row
    return out


def main(years):
    t0 = time.time()
    table = []
    for y in years:
        bts = ufc_backtest.bouts(y)
        det = event_rows(y)
        print(y, "bouts", len(bts), "priced", sum(1 for b in bts if b["mkt_a"] is not None), flush=True)

        def one(b):
            ra = ufc_data.fighter_rating(b["a_id"], as_of=b["date"])
            rb = ufc_data.fighter_rating(b["b_id"], as_of=b["date"])
            p = ufc_backtest.predict(b)
            return b, ra, rb, p
        with cf.ThreadPoolExecutor(max_workers=int(C.os.environ.get('UFC_DD_OUTER', '4'))) as ex:
            for i, (b, ra, rb, p) in enumerate(ex.map(one, bts)):
                d = det.get((b["date"], b["a_id"], b["b_id"])) or {}
                table.append({"date": b["date"], "a": b["a_id"], "b": b["b_id"],
                              "y": 1 if b["winner_id"] == b["a_id"] else 0,
                              "mkt_a": round(b["mkt_a"], 4) if b["mkt_a"] is not None else None,
                              "p_prod": round(p, 5) if p is not None else None,
                              "ra": _slim(ra), "rb": _slim(rb), **d})
                if i % 50 == 0:
                    print(" ", y, i, C.stats, round(time.time() - t0), "s", flush=True)
    # bios + today's career for every fighter in the table
    fids = sorted({r[k] for r in table for k in ("a", "b")})

    def bio(fid):
        try:
            d = C.get_json(f"{ufc_data.ATH}/{fid}?lang=en")
        except Exception:
            return fid, None
        return fid, {"name": d.get("displayName"), "dob": (d.get("dateOfBirth") or "")[:10] or None, "reach": d.get("reach"),
                     "stance": ((d.get("stance") or {}).get("text") or "").lower() or None}
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        bios = dict(ex.map(bio, fids))
    if C.os.environ.get("UFC_DD_WARM"):          # a second process warming the cache only
        return
    C.save("bouts.json", {"years": list(years), "box_cols": list(BOX), "bouts": table, "bios": bios})
    print("saved", len(table), "bouts", len(fids), "fighters", C.stats, round(time.time() - t0), "s")


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]] or [2025])
