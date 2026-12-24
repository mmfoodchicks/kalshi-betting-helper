"""Guards for the UFC correctness fixes of 2026-12-03 (research/reports/ufc_deep_dive.md, section C).

UF1  C.1  no in-fight price reaches a slip, a recipe or an edge: a started bout offers no leg, shows no Kalshi
          price and no edge, a slip holding one is refused by sliplog itself, and the recipes freeze at the bell.
UF2  C.2  a recipe leg needs a believable book: Kalshi's round ladders as they stood 51 hours before the
          2026-12-05 card (research/data/ufc_dd/live_card_20261203.json) build neither "3 Finishes" nor
          "Early finish 60%+", and each says it is waiting.
UF3  C.3  Kalshi and DraftKings are joined per bout: the two-Santos card with one name misspelt.
UF4  C.7  a failed ESPN read is ledgered and held a minute, not cached as "no data" for two weeks.
UF5  C.9  the page prints the weight served and Mountain times; dfslog no longer says UFC has no feed.

Hermetic: no network, no database (store.log_slip, boardshare and errlog.note are captured).

    python3 tests/guards_auto_ufc_fixes.py      # exits 1 on any failed check
"""
import json
import os
import sys
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
os.environ["VIGIL_UFC"] = os.environ["VIGIL_TENNIS"] = "on"      # paused in production (sport_pause): its code is still guarded
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


class _patched:
    def __init__(self, *triples):
        self.triples, self.old = triples, []

    def __enter__(self):
        for obj, name, val in self.triples:
            self.old.append((obj, name, getattr(obj, name)))
            setattr(obj, name, val)

    def __exit__(self, *a):
        for obj, name, val in reversed(self.old):
            setattr(obj, name, val)


def _board(n_bouts, starts, finisher=False):
    """A synthetic card off ufc_data._default ratings (career lookup stubbed), production's simulate_bout."""
    import ufc_data
    import ufc_sim
    names = [("Quentin Pasley", "Arlind Berisha"), ("Isaac Moreno", "Jose Hooper"), ("Alex Ortiz", "Brian Parker"),
             ("Dan Ives", "Earl Fox"), ("Gus Hale", "Hal Ince"), ("Ian Jett", "Jon Kerr")]
    bouts = []
    with _patched((ufc_data, "career_profile", lambda fid: None)):
        for i in range(n_bouts):
            na, nb = names[i]
            kw = {"finish_rate": 0.95, "kd_p15": 1.2, "durability": 0.3} if finisher else {}
            a = dict(ufc_data._default(str(2 * i + 1), na, 6), record_w=8, record_l=2, ss_pm=4.0 + 0.4 * i, **kw)
            b = dict(ufc_data._default(str(2 * i + 2), nb, 6), record_w=5, record_l=5, **kw)
            r = ufc_sim.simulate_bout(a, b, rounds=3, n=3000, seed=11 + i)
            r["start_ts"] = starts[i]
            bouts.append(r)
    return {"sport": "ufc", "event": "UFC Test Night", "date": "2026-12-05", "n_sims": 3000, "bouts": bouts}


def _ek(i):
    return f"26DEC05B{i}XB{i}Y"


def _mk(board, rounds_q=None):
    """Believable fighter books for every bout; round rungs from `rounds_q` (per bout {N: q}) or believable."""
    import ufc_combo
    mk = {"fights": {}, "rounds": {}, "ok": True}
    for i, bt in enumerate(board["bouts"]):
        ek = _ek(i)
        for side, suf in (("a", "AAA"), ("b", "BBB")):
            f = bt[side]
            f["fair_win"] = f["win_pct"]
            f["confidence"] = 0.1
            c = max(3, min(97, int(round(f["win_pct"])) + 1))
            mk["fights"][ufc_combo._norm(f["name"])] = {
                "cents": c, "ticker": f"KXUFCFIGHT-{ek}-{suf}", "close_time": 1800000000, "name": ufc_combo._norm(f["name"]),
                "q": {"ask": c, "bid": c - 2, "mid": c - 1, "spread": 2, "size": 50, "vol": 5000, "oi": 3000}}
        qs = (rounds_q or {}).get(i) or {2: {"ask": 30, "bid": 27, "mid": 28.5, "spread": 3, "size": 30, "vol": 200, "oi": 100},
                                         3: {"ask": 55, "bid": 52, "mid": 53.5, "spread": 3, "size": 30, "vol": 200, "oi": 100}}
        mk["rounds"][ek] = {N: {"cents": q["ask"], "ticker": f"KXUFCROUNDS-{ek}-{N}", "close_time": 1800000000, "q": q}
                            for N, q in qs.items()}
    return mk


def run(ck):
    import inspect
    import app
    import errlog
    import racing
    import simulate
    import sliplog
    import store
    import ufc_combo
    import ufc_data
    import ufc_prices
    import ufc_presets
    import ufc_sim
    now = time.time()

    # ================= UF1: no in-fight price reaches a slip, a recipe or an edge =================
    board = _board(3, [now - 600, now + 7200, now + 7200])          # bout 0's segment began ten minutes ago
    mk = _mk(board)
    ck("UF1a a bout whose start has passed is started, one ahead is not, and a bout with no start on the board "
       "(a board built before the fix) is not",
       ufc_sim.started(board["bouts"][0]) and not ufc_sim.started(board["bouts"][1])
       and not ufc_sim.started({"a": {}, "b": {}}) and ufc_sim.card_started(board)
       and ufc_sim.first_start(board) == board["bouts"][0]["start_ts"])
    c0, n0 = ufc_combo.bout_cands(board["bouts"][0], mk)
    c1, _n1 = ufc_combo.bout_cands(board["bouts"][1], mk)
    c0_before, _n = ufc_combo.bout_cands(board["bouts"][0], mk, now=now - 3600)
    ck("UF1b a started bout offers NO leg (winner or rung); the same bout an hour before its bell offered four",
       c0 == [] and n0 == 0 and len(c1) == 4 and len(c0_before) == 4, str((len(c0), len(c1), len(c0_before))))
    item = ufc_combo.build_parlay(n_legs=2, target_pct=5, legs_mode="require", board=board, mk=mk)
    picks = [l["pick"] for g in (item or {}).get("groups", []) for l in g["legs"]]
    ck("UF1c the maker builds from the bouts still ahead only and counts the started one",
       item and item.get("excluded_started") == 1 and picks
       and not any("Pasley" in p or "Berisha" in p for p in picks)
       and all(g["suffix"] != "1_2" for g in item["groups"]), str(picks))
    all_started = _board(2, [now - 600, now - 60])
    ck("UF1d a card with every bout under way answers `card_started`, not a slip",
       (ufc_combo.build_parlay(n_legs=2, target_pct=5, board=all_started, mk=_mk(all_started)) or {}).get("error_hint")
       == "card_started")

    # the board's own prices: a started bout shows no Kalshi price and no edge
    mmap = dict(mk["fights"])          # believable two-sided books (the headline's edge needs one)
    with _patched((ufc_prices, "_market_map", lambda: mmap)):
        att = ufc_prices.attach(board)
    s0, s1 = att["bouts"][0], att["bouts"][1]
    ck("UF1e attach gives a started bout no Kalshi price, no market figure, no edge and no ticket (so nothing can "
       "log it), and marks it; the bout still ahead keeps all four",
       s0["started"] is True and all(s0[k]["kalshi_cents"] is None and s0[k]["edge"] is None and s0[k]["mkt_win"] is None
                                    and "ticker" not in s0[k] and s0[k]["started"] is True for k in ("a", "b"))
       and s1["started"] is False and all(s1[k]["kalshi_cents"] is not None and s1[k]["edge"] is not None
                                          and s1[k].get("ticker") for k in ("a", "b")),
       str({k: (s0[k].get("kalshi_cents"), s0[k].get("edge"), s0[k].get("ticker")) for k in ("a", "b")}))
    ck("UF1f a later attach clears a ticket an earlier one stamped (the board is cached and mutated in place)",
       "ticker" not in s0["a"] and "fair_win_raw" not in s0["a"])

    # the ledger's own gate: a slip built BEFORE the bell and filed after it is refused by sliplog
    pre = ufc_combo.build_parlay(n_legs=3, target_pct=5, legs_mode="require", max_legs_per_bout=1,
                                 board=board, mk=mk, now=now - 3600)
    pre_bouts = {g["suffix"] for g in (pre or {}).get("groups", [])}
    logged = []
    with _patched((store, "log_slip", lambda *a, **k: logged.append((a, k)))):
        import copy
        control = copy.deepcopy(pre)
        k_control = sliplog.log_from_item(control, sport="ufc", date="2026-12-05", tag="ufc_test")
        n_control = len(logged)
        n_live = ufc_combo.mark_live(pre)
        k_live = sliplog.log_from_item(pre, sport="ufc", date="2026-12-05", tag="ufc_test")
    ck("UF1g a slip built an hour before the bell holds the bout that has since started; mark_live stamps its leg "
       "`live` and sliplog.log_from_item refuses the slip (the same slip unstamped is filed: the stamp is the gate)",
       pre and "1_2" in pre_bouts and k_control and n_control == 1 and n_live == 1 and k_live is None
       and len(logged) == 1, str((pre_bouts, k_control, n_control, n_live, k_live)))
    ck("UF1h every leg carries its bout's start, so the gate can read it",
       pre and all(l.get("start_ts") for g in pre["groups"] for l in g["legs"]))
    # a slip off a board that carries no start (built before starts were read, up to one TTL after the deploy) cannot
    # be proven pre-fight: mark_live stamps every such leg, so it is never filed
    unknown = {"groups": [{"matchup": "A vs B", "legs": [{"ticker": "KXUFCFIGHT-26DEC05AB-A", "start_ts": None}]}]}
    n_unknown = ufc_combo.mark_live(unknown, now=now)
    import inspect as _insp
    import app as _A
    route = _insp.getsource(_A.api_ufc_parlay) if hasattr(_A, "api_ufc_parlay") else ""
    src_c = _insp.getsource(ufc_combo.build_parlay)
    ck("UF2h a CUSTOM slip holding a leg on an unbelievable book is shown but never filed (each leg carries its "
       "book's verdict; the route refuses it before sliplog), as the recipes refuse it before they build",
       'leg["believable"] = bool(c.get("believable"))' in src_c
       and 'item["not_logged"] = "a leg sits on a Kalshi book that is not a real price yet"' in route
       and route.index("not a real price yet") < route.index('sliplog.log_from_item(item, sport="ufc")')
       and "Shown, not filed in the slip record: ${escapeHtml(d.parlay.not_logged)}" in open(
           os.path.join(_ROOT, "static", "app.js"), encoding="utf-8").read())
    ck("UF1n a leg whose start the board does not carry is never filed: mark_live stamps it `live` (a board built "
       "before the deploy would otherwise file slips through the night)",
       n_unknown == 1 and unknown["groups"][0]["legs"][0].get("live") is True, str(unknown))

    # the recipes freeze at the first bell: no rebuild, nothing filed, force included
    built, puts, filed = [], [], []
    ahead = _board(3, [now + 3600, now + 7200, now + 7200])
    import boardshare
    for label, bd, want_build in (("started", board, 0), ("ahead", ahead, 1)):
        built.clear(); puts.clear(); filed.clear()
        with _patched((ufc_combo, "_board", lambda bd=bd: bd), (ufc_combo, "markets", lambda bd=bd: _mk(bd)),
                      (boardshare, "get", lambda name, default=None: (None, None)),
                      (boardshare, "put", lambda name, payload: puts.append(name)),
                      (boardshare, "pc_status", lambda: {"state": "off"}),
                      (sliplog, "log_from_item", lambda item, sport="mlb", date=None, tag=None: (filed.append(tag) or "k"))):
            r1 = ufc_presets.tick()
            r2 = ufc_presets.tick(force=True)
            pc = ufc_presets.pc_build()
        if label == "started":
            ck("UF1i once the card has started the recipe tick builds nothing, publishes nothing and files nothing "
               "-- `force` (the tab's kick) included -- and the PC's build is skipped",
               r1 == 0 and r2 == 0 and not puts and not filed and (pc or {}).get("skipped"), str((r1, r2, puts, filed, pc)))
        else:
            ck("UF1j (control) the same tick on a card still ahead builds, publishes and files",
               r1 == 1 and puts and filed and all(t.startswith("ufc_") for t in filed), str((r1, r2, len(puts), filed[:3])))
    # a payload built before the bell, filed after it
    pay = ufc_presets.build_all(ahead, _mk(ahead))
    for bt in ahead["bouts"]:
        bt["start_ts"] = now - 60
    for p in pay["presets"].values():
        for g in (p["item"] or {}).get("groups", []):
            for l in g["legs"]:
                if l.get("start_ts"):
                    l["start_ts"] = now - 60
    with _patched((store, "log_slip", lambda *a, **k: logged.append("late"))):
        ufc_presets.ensure_logged(pay)
    ck("UF1k ensure_logged files no recipe whose bouts have started, and says why on the card",
       "late" not in logged and any((p.get("log_note") or "").startswith("not filed: a bout on this slip has already started")
                                    for p in pay["presets"].values() if p["item"]),
       str([p.get("log_note") for p in pay["presets"].values()][:3]))
    src_route = inspect.getsource(app.api_ufc_parlay)
    ck("UF1l /api/ufc/parlay stamps started legs before it files a slip, and /api/ufc/presets says the card is frozen",
       "ufc_combo.mark_live(item)" in src_route and src_route.index("mark_live(item)") < src_route.index("sliplog.log_from_item(item")
       and '"card_started"' in inspect.getsource(app.api_ufc_presets))
    import bestbets
    import combine
    ck("UF1m best bets and the cross-sport maker skip a bout that is not provably pre-fight (started, or no known start)",
       'not bt.get("pre_fight")' in inspect.getsource(bestbets._ufc_rows)
       and 'not bt.get("pre_fight")' in inspect.getsource(combine._ufc_legs))

    # ================= UF2: a recipe leg needs a believable book =================
    live = json.load(open(os.path.join(_ROOT, "research", "data", "ufc_dd", "live_card_20261203.json")))
    legs = live["rounds_legs"]
    bel = [r for r in legs if ufc_combo.believable({"bid": r["bid"], "ask": r["ask"], "vol": r["vol"], "oi": r["oi"]})]
    ck("UF2a of the 30 round rungs the maker read off Kalshi on 2026-12-03 05:20 MT, one is a believable book "
       "(prop_value.book_is_believable: bid and ask within 20c, something traded) -- Park v Tulio before round 2, 5/23",
       len(legs) == 30 and len(bel) == 1 and (bel[0]["bid"], bel[0]["ask"], bel[0]["N"]) == (5.0, 23.0, 2), str(bel))
    import prop_value
    ck("UF2b the rule is prop_value's, not a new constant",
       "prop_value.book_is_believable" in inspect.getsource(ufc_combo.believable)
       and prop_value.MAX_MID_SPREAD_C == 20.0
       and not ufc_combo.believable(None) and not ufc_combo.believable({"ask": 96.0, "bid": 3.0, "vol": 0.0, "oi": 0.0})
       and not ufc_combo.believable({"ask": 30.0, "bid": 28.0, "vol": 0.0, "oi": 0.0})        # tight but never traded
       and not ufc_combo.believable({"ask": 30.0, "bid": None, "vol": 50.0, "oi": 0.0})       # one-sided
       and ufc_combo.believable({"ask": 30.0, "bid": 28.0, "vol": 50.0, "oi": 0.0}))
    # the recorded books on a six-bout card of finishers (so the sim clears the 60% bar the recipes need)
    fin = _board(6, [now + 86400] * 6, finisher=True)
    by_bout = {}
    for r in legs:
        by_bout.setdefault(r["bout"], {})[r["N"]] = {"ask": r["ask"], "bid": r["bid"], "mid": (r["ask"] + r["bid"]) / 2.0,
                                                     "spread": r["ask"] - r["bid"], "size": r["size"], "vol": r["vol"], "oi": r["oi"]}
    thin = [q for q in by_bout.values() if not any(ufc_combo.believable(x) for x in q.values())][:6]
    mk_thin = _mk(fin, rounds_q={i: {N: q for N, q in thin[i].items() if N <= 3} for i in range(6)})
    pay_thin = ufc_presets.build_all(fin, mk_thin)
    real = {2: {"ask": 62, "bid": 59, "mid": 60.5, "spread": 3, "size": 30, "vol": 900, "oi": 400},
            3: {"ask": 86, "bid": 83, "mid": 84.5, "spread": 3, "size": 30, "vol": 900, "oi": 400}}
    pay_ok = ufc_presets.build_all(fin, _mk(fin, rounds_q={i: real for i in range(6)}))
    old3 = ufc_combo.build_parlay(n_legs=3, target_pct=2, max_legs_per_bout=1, max_total_legs=3, legs_mode="require",
                                  objective="safe", types={"Rounds"}, board=fin, mk=mk_thin)
    old_asks = [l["market_cents"] for g in (old3 or {}).get("groups", []) for l in g["legs"]]
    ck("UF2c (control) without the rule those books DO build a three-finish slip, at 94c+ asks",
       old3 and len(old_asks) == 3 and min(old_asks) >= 94, str(old_asks))
    f3, r6 = pay_thin["presets"]["fin3"], pay_thin["presets"]["rd60"]
    ck("UF2d on the 2026-12-03 books neither '3 Finishes' nor 'Early finish 60%+' builds, and each says it is "
       "waiting for Kalshi's books rather than 'nothing qualifies'",
       f3["item"] is None and r6["item"] is None
       and all((p["wait"] or "").startswith("Waiting for Kalshi's books: 12 of this recipe's 12 priced legs") for p in (f3, r6)),
       str((f3["item"] and f3["item"].get("n_legs"), f3.get("wait"), r6.get("wait"))))
    ck("UF2e the winner recipes, on believable fighter books, still build on that card -- and so do both finish "
       "recipes once the ladders are real books (no wait text then)",
       pay_thin["presets"]["fav5"]["item"] and pay_thin["presets"]["fav5"]["wait"] is None
       and pay_ok["presets"]["fin3"]["item"] and pay_ok["presets"]["rd60"]["item"]
       and pay_ok["presets"]["fin3"]["wait"] is None,
       str({k: bool(v["item"]) for k, v in pay_ok["presets"].items()}))
    wide = _mk(fin)
    k0 = ufc_combo._norm(fin["bouts"][0]["a"]["name"])
    wide["fights"][k0] = dict(wide["fights"][k0], q={"ask": 80, "bid": 52, "mid": 66, "spread": 28, "size": 5, "vol": 900, "oi": 100})
    fav = ufc_presets.build_all(fin, wide)["presets"]["fav5"]["item"]
    cust = ufc_combo.build_parlay(n_legs=6, target_pct=2, max_legs_per_bout=1, legs_mode="require", objective="safe",
                                  types={"UFC ML"}, board=fin, mk=wide)
    ck("UF2f a fighter on a 28c-wide book (the widest on 2026-12-03) is left out of a recipe, while the custom "
       "maker still offers him at his ask and counts nothing as excluded",
       fav and not any(fin["bouts"][0]["a"]["name"] in l["pick"] for g in fav["groups"] for l in g["legs"])
       and cust and cust["excluded_unbelievable"] == 0, str(fav and fav.get("n_legs")))
    ck("UF2g the recipes were re-versioned so a payload built under the old rule is rebuilt", ufc_presets.REV >= 4)

    # ================= UF3: Kalshi and DraftKings are joined per bout =================
    nm = json.load(open(os.path.join(_ROOT, "research", "data", "ufc_dd", "name_match_20261203.json")))
    rows = nm["rows"]

    def kalshi_map(rename=None):
        out = {}
        for r in rows:
            for side in ("a", "b"):
                espn = r[side]
                k = ufc_prices._norm((rename or {}).get(espn, espn))
                out[k] = {"cents": 50.0, "ticker": r[side + "_ticker"], "close_time": None, "name": k}
        return out
    santos = [r for r in rows if "Santos" in r["a"] or "Santos" in r["b"]]
    ck("UF3a the 2026-12-05 card holds two Santos in different bouts (the committed read of that card)",
       len(santos) == 2 and len({r["a_ticker"].split("-")[1] for r in santos}) == 2)
    ev = ufc_prices.events_of(kalshi_map({"Gabriel Santos": "Gabriell Santos"}))
    ra, rb, how = ufc_prices.match_bout("Gabriel Santos", "Luke Riley", ev)
    ma, mb, mhow = ufc_prices.match_bout("Mairon Santos", "Akbar Abdullaev", ev)
    ck("UF3b with Kalshi's spelling of Gabriel Santos one letter off, he is matched by last name INSIDE his own "
       "event (Riley v Santos) -- never to Mairon Santos' market in the other bout -- and Mairon's bout is exact",
       ra and ra["ticker"] == "KXUFCFIGHT-26DEC05RILSAN-SAN" and rb["ticker"] == "KXUFCFIGHT-26DEC05RILSAN-RIL" and how == "last"
       and ma["ticker"] == "KXUFCFIGHT-26DEC05SANABD-SAN" and mb["ticker"] == "KXUFCFIGHT-26DEC05SANABD-ABD" and mhow == "exact",
       str((ra and ra["ticker"], how, ma and ma["ticker"], mhow)))
    allm = [ufc_prices.match_bout(r["a"], r["b"], ev) for r in rows]
    ck("UF3c every bout of that card resolves to ONE event's two markets (the pair de-vigged together is one fight's)",
       all(a and b and a["ticker"].split("-")[1] == b["ticker"].split("-")[1] and a["ticker"] != b["ticker"] for a, b, _h in allm)
       and [(a["ticker"], b["ticker"]) for a, b, _h in allm] == [(r["a_ticker"], r["b_ticker"]) for r in rows])
    amb = {"x one": {"ticker": "KXUFCFIGHT-26DEC05AAABBB-AAA", "cents": 50}, "y two": {"ticker": "KXUFCFIGHT-26DEC05AAABBB-BBB", "cents": 50},
           "z one": {"ticker": "KXUFCFIGHT-26DEC12CCCDDD-CCC", "cents": 50}, "w two": {"ticker": "KXUFCFIGHT-26DEC12CCCDDD-DDD", "cents": 50}}
    ck("UF3d a bout two events fit by last name is ambiguous and stays UNPRICED; a fighter whose opponent Kalshi "
       "does not list in the same event is unpriced too; a full-name match beats a last-name one elsewhere",
       ufc_prices.match_bout("Q One", "R Two", ufc_prices.events_of(amb)) == (None, None, None)
       and ufc_prices.match_bout("X One", "Somebody Else", ufc_prices.events_of(amb)) == (None, None, None)
       and ufc_prices.match_bout("Z One", "W Two", ufc_prices.events_of(amb))[2] == "exact")
    ck("UF3e the board-wide last-name key is gone from both market reads",
       "setdefault(nm.split()[-1]" not in inspect.getsource(ufc_prices._market_map)
       and "setdefault(nm.split()[-1]" not in inspect.getsource(ufc_combo.markets)
       and "match_bout(" in inspect.getsource(ufc_prices.attach) and "match_bout(" in inspect.getsource(ufc_combo.bout_cands))
    ck("UF3f generational suffixes are stripped on both sides (DraftKings' 'Michael Aswell Jr.' is ESPN's 'Michael Aswell')",
       ufc_prices._norm("Michael Aswell Jr.") == "michael aswell" == simulate._norm_name("Michael Aswell Jr.")
       and simulate._norm_name("Mateusz Rębecki") == "mateusz rebecki" and simulate._norm_name("Jr") == "jr"
       and simulate._norm_name("Dale Earnhardt Jr.").split()[-1] == "earnhardt")
    # attach on a board of that card: Gabriel's ticket is his own event's
    bd = {"bouts": [{"a": {"name": r["a"], "win_pct": 50.0, "fights": 5}, "b": {"name": r["b"], "win_pct": 50.0, "fights": 5},
                     "start_ts": now + 86400} for r in rows]}
    with _patched((ufc_prices, "_market_map", lambda: kalshi_map({"Gabriel Santos": "Gabriell Santos"}))):
        ufc_prices.attach(bd)
    tick = {f["name"]: f.get("ticker") for bt in bd["bouts"] for f in (bt["a"], bt["b"])}
    ck("UF3g attach stamps each fighter with his own event's ticker on that card (28 fighters, 28 distinct tickets)",
       tick["Gabriel Santos"] == "KXUFCFIGHT-26DEC05RILSAN-SAN" and tick["Mairon Santos"] == "KXUFCFIGHT-26DEC05SANABD-SAN"
       and len(set(tick.values())) == 28 and None not in tick.values(), str(tick.get("Gabriel Santos")))
    # DFS: the DraftKings pool against the board
    dboard = {"event": "t", "bouts": [{"a": {"name": "Mairon Santos", "proj": 11.0, "ceil": 20.0, "win_pct": 40.0},
                                       "b": {"name": "Akbar Abdullaev", "proj": 22.0, "ceil": 30.0, "win_pct": 60.0}},
                                      {"a": {"name": "Gabriel Santos", "proj": 33.0, "ceil": 40.0, "win_pct": 45.0},
                                       "b": {"name": "Michael Aswell", "proj": 44.0, "ceil": 50.0, "win_pct": 55.0}}]}
    players = [{"name": n, "proj": 1.0, "salary": 8000} for n in
               ("Gabriell Santos", "Mairon Santos", "Michael Aswell Jr.", "A. Abdullaev")]
    with _patched((ufc_sim, "board", lambda *a, **k: dboard), (ufc_prices, "attach", lambda b: b)):
        st = simulate.apply_ufc(players)
    pj = {p["name"]: p["proj"] for p in players}
    ck("UF3h in the DFS builder a misspelt Santos is NOT given the other Santos' projection (an ambiguous last "
       "name matches nobody: he keeps the CSV number), 'Aswell Jr.' finds 'Aswell', and an unambiguous last name still matches",
       pj["Gabriell Santos"] == 1.0 and pj["Mairon Santos"] == 11.0 and pj["Michael Aswell Jr."] == 44.0
       and pj["A. Abdullaev"] == 22.0 and st["matched"] == 3, str(pj))

    # ================= UF4: a failed ESPN read is ledgered and short-lived =================
    notes, state = [], {"fail": set()}
    comp = {"date": "2026-01-10T03:00Z", "format": {"regulation": {"periods": 3}}, "status": {"$ref": "u/status"},
            "competitors": [{"athlete": {"$ref": "x/athletes/901?l"}, "winner": True, "statistics": {"$ref": "u/stats/901"}},
                            {"athlete": {"$ref": "x/athletes/902?l"}, "winner": False, "statistics": {"$ref": "u/stats/902"}}]}

    def fake_get(u):
        for key in state["fail"]:
            if key in u:
                raise TimeoutError("read timed out")
        if "/eventlog" in u:
            return {"events": {"items": [{"competition": {"$ref": "u/comp/1"}}]}}
        if "u/comp/" in u:
            return comp
        if "u/stats/" in u:
            return {"splits": {"categories": [{"stats": [{"abbreviation": "SSL", "value": 40}, {"abbreviation": "SSA", "value": 90}]}]}}
        if "u/status" in u:
            return {"period": 3, "displayClock": "5:00", "result": {"name": "decision---unanimous"}}
        if "/records" in u:
            return {"items": []}
        if "/events?limit=3" in u:
            return {"items": []}
        raise AssertionError(u)
    saved_cache = dict(racing._form_cache)
    try:
        with _patched((ufc_data, "_get", fake_get), (errlog, "note", lambda code, exc=None, msg="", path=None, detail=None:
                                                     notes.append((code, path)))):
            racing._form_cache.clear()
            state["fail"] = {"/eventlog"}
            r_bad = ufc_data.fighter_rating("901", "Test Fighter")
            ent = racing._form_cache.get(("ufc_fighter", "901", ""))
            ck("UF4a a failed event-log read is ledgered (UFCD-rating, the fighter's id), the fighter is served a "
               "placeholder MARKED degraded, and the failure is held 60 s -- it was cached as 'no data' for 14 days",
               ("UFCD-rating", "901/") in notes and r_bad["fights"] == 0 and r_bad.get("degraded") is True
               and ent and ent[1] is None and ent[2] == ufc_data._FAIL_TTL == 60, str((notes, ent)))
            state["fail"] = set()
            still = ufc_data.fighter_rating("901", "Test Fighter")
            racing._form_cache[("ufc_fighter", "901", "")] = (ent[0] - 61, None, ent[2])       # the hold runs out
            good = ufc_data.fighter_rating("901", "Test Fighter")
            ent2 = racing._form_cache.get(("ufc_fighter", "901", ""))
            ck("UF4b inside the hold the placeholder stands (no refetch storm); once it runs out the next read "
               "rebuilds the real rating and caches it for the full two weeks",
               still["fights"] == 0 and good["fights"] == 1 and not good.get("degraded") and ent2[2] == 14 * 86400,
               str((still["fights"], good["fights"], ent2[2])))
            racing._form_cache.clear()
            notes.clear()
            state["fail"] = {"u/status"}
            part = ufc_data.fighter_rating("901", "Test Fighter")
            entp = racing._form_cache.get(("ufc_fighter", "901", ""))
            ck("UF4c a bout lost to a failed read (not to 'no box score') is counted on the rating, ledgered "
               "(UFCD-rating-partial) and rebuilt on the short clock",
               part.get("degraded") == 1 and ("UFCD-rating-partial", "901/") in notes and entp[2] == 60, str((part.get("degraded"), notes)))
            racing._form_cache.clear()
            notes.clear()
            state["fail"] = set()
            comp_regional = dict(comp, competitors=[{k: v for k, v in c.items() if k != "statistics"} for c in comp["competitors"]])
            with _patched((ufc_data, "_get", lambda u: comp_regional if "u/comp/" in u else fake_get(u))):
                reg = ufc_data.fighter_rating("901", "Test Fighter")
            ck("UF4d a regional bout with no box score is still just 'no data': nothing ledgered, nothing degraded, full TTL",
               reg["fights"] == 0 and not reg.get("degraded") and not notes
               and racing._form_cache[("ufc_fighter", "901", "")][2] == 14 * 86400, str((reg.get("degraded"), notes)))
            racing._form_cache.clear()
            notes.clear()
            state["fail"] = {"/events?limit=3"}
            c_bad = ufc_data.card()
            entc = racing._form_cache.get(("ufc_card",))
            ck("UF4e a failed card read is ledgered (UFCD-card) and held a minute, not served as 'no card' for six hours",
               c_bad is None and [n[0] for n in notes] == ["UFCD-card"] and entc[2] == 60, str((notes, entc)))
            state["fail"] = {"/records"}
            notes.clear()
            ufc_data.career_profile("903")
            ck("UF4f a failed career-record read is ledgered (UFCD-career) and held a minute",
               [n[0] for n in notes] == ["UFCD-career"] and racing._form_cache[("ufc_career", "903")][2] == 60, str(notes))
    finally:
        racing._form_cache.clear()
        racing._form_cache.update(saved_cache)
    ck("UF4g the board's own Kalshi read ledgers a refusal (UFCP-market-map) instead of breaking out in silence",
       'errlog.note("UFCP-market-map", e)' in inspect.getsource(ufc_prices._market_map))
    bare = [f for f in ("ufc_data.py", "ufc_prices.py", "ufc_combo.py", "ufc_presets.py")
            if "except Exception:\n            return None\n        it = next(" in open(os.path.join(_ROOT, f)).read()]
    ck("UF4h the board carries `degraded` to the fighter, so a placeholder is not shown as a rating",
       'f["degraded"]' in inspect.getsource(ufc_sim._compute_board) and not bare)

    # ================= UF5: the page =================
    js = open(os.path.join(_ROOT, "static", "app.js")).read()
    ufc_js = js[js.index("// ---- UFC ----"):js.index("async function loadUfcWall")]
    ck("UF5a no model weight is typed into the UFC page: it prints the weight the board served (0 since the "
       "headline became Kalshi's)",
       "16%" not in ufc_js and "function _ufcWeightTxt()" in ufc_js and ufc_js.count("${_ufcWeightTxt()}") == 2
       and "_ufcData.model_weight" in ufc_js and att.get("model_weight") == 0.0 == ufc_prices.MODEL_WEIGHT)
    ck("UF5b the card's day and each bout's time are Mountain time off ESPN's stamp, never the UTC date string",
       "d.start ? mtWhen(d.start)" in ufc_js and "fmtStartTime(bt.start)" in ufc_js
       and '"start": comp.get("date")' in inspect.getsource(ufc_data.card) and 'res["start"] = bt.get("start")' in inspect.getsource(ufc_sim._compute_board)
       and ufc_sim.start_ts("2026-12-06T01:00Z") == 1796518800 and ufc_sim.start_ts(None) is None and ufc_sim.start_ts("junk") is None)
    ck("UF5c a started bout is marked on the Fights view, an unpriced headline says it is the model alone, "
       "fighter names are escaped, and the maker explains a started card",
       "🔴 started - no pre-fight price" in ufc_js and "bt.started" in ufc_js
       and 'model: ["model only",' in ufc_js and ">${src[0]}</span>" in ufc_js
       and "<b>${escapeHtml(f.name || \"\")}</b>" in ufc_js and 'd.hint === "card_started"' in ufc_js
       and "d.card_started ?" in ufc_js)
    ck("UF5d a recipe that is waiting on Kalshi's books says so (the shared recipe card reads `wait`)",
       "p.wait" in js[js.index("function _presetSectionHtml"):js.index("function _presetSectionHtml") + 1500])
    import dfslog
    ck("UF5e dfslog no longer says no feed carries UFC's scoring events: ESPN's box does, and UFC lineups are graded "
       "off it since 2026-12-03 (dfslog.actuals_ufc; guards UD5)",
       "ufc" not in dfslog.NOT_GRADED and "ufc" in dfslog.GRADED_SPORTS)

    # ================= UF6: the outside review of 98d5501 (2026-12-03) =================
    import copy
    import boardshare
    import predlog
    import dk_scoring
    # -- gap 1: "Winners 65%+" and "Early finish 60%+" built legs with no start, and the unknown-start gate refused them
    day = _board(6, [now + 86400] * 6, finisher=True)
    for i, bt in enumerate(day["bouts"]):           # one side a clear favourite, so every winner recipe has legs
        bt["a"]["win_pct"], bt["b"]["win_pct"] = 70.0 + i, 30.0 - i
    mk_day = _mk(day, rounds_q={i: {2: {"ask": 62, "bid": 59, "mid": 60.5, "spread": 3, "size": 30, "vol": 900, "oi": 400},
                                    3: {"ask": 86, "bid": 83, "mid": 84.5, "spread": 3, "size": 30, "vol": 900, "oi": 400}}
                                for i in range(6)})
    pay6 = ufc_presets.build_all(day, mk_day)
    filed6 = []
    with _patched((sliplog, "log_from_item", lambda item, sport="mlb", date=None, tag=None: (filed6.append(tag) or "k"))):
        ufc_presets.ensure_logged(pay6, now=now)
    want = sorted(TAG for TAG in (ufc_presets.TAG + pid for pid, p in pay6["presets"].items() if p["item"]))
    ck("UF6a on a card a day away every recipe that builds is FILED -- 'Winners 65%+' and 'Early finish 60%+' "
       "included (their legs carry the bout's start, so the unknown-start gate passes them)",
       "ufc_ml65" in filed6 and "ufc_rd60" in filed6 and sorted(filed6) == want and len(want) >= 6
       and all(l.get("start_ts") for pid in ("ml65", "rd60") for g in pay6["presets"][pid]["item"]["groups"] for l in g["legs"]),
       str((sorted(filed6), want)))
    stripped = copy.deepcopy(pay6)
    for g in stripped["presets"]["ml65"]["item"]["groups"]:
        for l in g["legs"]:
            l.pop("start_ts", None)
    filed6b = []
    with _patched((sliplog, "log_from_item", lambda item, sport="mlb", date=None, tag=None: (filed6b.append(tag) or "k"))):
        ufc_presets.ensure_logged(stripped, now=now)
    ck("UF6b (control) the same 'Winners 65%+' slip with its legs' starts removed -- the shape _build_all made before "
       "the fix -- is refused, so UF6a can see the defect",
       "ufc_ml65" not in filed6b and "ufc_fav5" in filed6b, str(filed6b))
    # -- gap 2: a slip of LATER bouts filed after the card's first bell
    late = _board(3, [now + 3600, now + 7200, now + 7200])
    mk_late = _mk(late)
    pay_l = ufc_presets.build_all(late, mk_late)
    for bt in late["bouts"][:1]:
        bt["start_ts"] = now - 60                                  # the first bell has rung since the build
    pay_l["first_start"] = now - 60
    for p in pay_l["presets"].values():                            # keep only slips of the two LATER bouts
        if p["item"]:
            p["item"]["groups"] = [g for g in p["item"]["groups"] if "Pasley" not in g["matchup"]]
    filed_l = []
    with _patched((sliplog, "log_from_item", lambda item, sport="mlb", date=None, tag=None: (filed_l.append(tag) or "k"))):
        ufc_presets.ensure_logged(pay_l, now=now)
    ck("UF6c a slip holding only bouts still ahead is NOT filed once the card's first bout has started (the recipes are "
       "frozen at the first bell), and the card says why",
       not filed_l and any(p.get("log_note") == "not filed: the card's first bout had started"
                           for p in pay_l["presets"].values() if p["item"]),
       str((filed_l, [p.get("log_note") for p in pay_l["presets"].values()][:3])))
    # a build that straddles the bell: tick and the PC check the card again after building
    for label in ("tick", "pc"):
        strad = _board(3, [now + 3600, now + 7200, now + 7200])
        real_build = ufc_presets.build_all

        def build_and_ring(board, mk, abort_cb=None, _b=strad):
            out = real_build(board, mk, abort_cb=abort_cb)
            _b["bouts"][0]["start_ts"] = time.time() - 1          # the bell rang while the build ran
            return out
        puts6, filed6c = [], []
        with _patched((ufc_combo, "_board", lambda b=strad: b), (ufc_combo, "markets", lambda b=strad: _mk(b)),
                      (ufc_presets, "build_all", build_and_ring),
                      (boardshare, "get", lambda name, default=None: (None, None)),
                      (boardshare, "put", lambda name, payload: puts6.append(name)),
                      (boardshare, "pc_status", lambda: {"state": "off"}),
                      (sliplog, "log_from_item", lambda item, sport="mlb", date=None, tag=None: (filed6c.append(tag) or "k"))):
            got = ufc_presets.tick(force=True) if label == "tick" else ufc_presets.pc_build()
        ck(f"UF6d ({label}) a build that straddles the first bell is neither published nor filed -- the card is asked "
           "again AFTER the build",
           not puts6 and not filed6c and (got == 0 if label == "tick" else (got or {}).get("skipped")), str((got, puts6, filed6c)))
    # -- gap 3: a bout whose start the board does not carry got a price, a ticker and an edge
    nost = _board(2, [None, None])
    mk_n = _mk(nost)
    with _patched((ufc_prices, "_market_map", lambda: dict(mk_n["fights"]))):
        att_n = ufc_prices.attach(nost)
    b0 = att_n["bouts"][0]
    ck("UF6e a bout with NO known start gets no Kalshi price, no edge and no ticket, is marked start-unknown, and its "
       "big number is the model's, labelled",
       b0["start_unknown"] is True and b0["pre_fight"] is False and b0["started"] is False
       and all(b0[k]["kalshi_cents"] is None and b0[k]["edge"] is None and "ticker" not in b0[k]
               and b0[k]["headline_src"] == "model" for k in ("a", "b")),
       str({k: (b0[k].get("kalshi_cents"), b0[k].get("edge"), b0[k].get("headline_src")) for k in ("a", "b")}))
    ck("UF6f ... and offers no leg: the maker answers `start_unknown`, the round ladder too, and nothing reaches "
       "the record (no ticket for predlog to log)",
       ufc_combo.bout_cands(nost["bouts"][0], mk_n) == ([], 0)
       and (ufc_combo.build_parlay(n_legs=2, target_pct=5, board=nost, mk=mk_n) or {}).get("error_hint") == "start_unknown"
       and not ufc_sim.pre_fight({"start_ts": None}) and ufc_sim.pre_fight({"start_ts": now + 60})
       and not ufc_sim.pre_fight({"start_ts": now - 60}))
    # -- the board with a degraded fighter: rebuilt after DEGRADED_TTL_S, through the page's own route
    builds = {"n": 0}

    def fake_compute(n):
        builds["n"] += 1
        bd = _board(1, [now + 86400])
        bd["bouts"][0]["a"]["degraded"] = True if builds["n"] == 1 else None
        bd["degraded"] = 1 if builds["n"] == 1 else 0
        return bd
    saved_cache2 = dict(racing._form_cache)
    try:
        racing._form_cache.clear()
        with _patched((ufc_sim, "_compute_board", fake_compute), (ufc_prices, "_market_map", lambda: {}),
                      (boardshare, "get", lambda name, default=None: (None, None)),
                      (boardshare, "put", lambda name, payload: None),
                      (boardshare, "held", lambda *a, **k: False),
                      (boardshare, "claim", lambda name: True), (boardshare, "release", lambda name: None),
                      (boardshare, "pc_status", lambda: {"state": "off"})):
            client = app.app.test_client()

            def page():
                return client.get("/api/ufc")

            def settle():
                for _ in range(200):
                    if not racing._form_cache.get(("_bs_flight", ufc_sim.BOARD_NAME)):
                        return
                    time.sleep(0.02)
            page(); settle()
            first = page().get_json() or {}
            key = (ufc_sim.BOARD_NAME,)
            ts, val = racing._form_cache[key]
            racing._form_cache[key] = (ts - ufc_sim.DEGRADED_TTL_S + 30, val)          # 9.5 minutes old
            mid = page().get_json() or {}; settle()
            n_mid = builds["n"]
            racing._form_cache[key] = (racing._form_cache[key][0] - 60, racing._form_cache[key][1])   # 10.5 minutes old
            page(); settle()
            healed = page().get_json() or {}
            n_healed = builds["n"]
            ts2, val2 = racing._form_cache[key]
            racing._form_cache[key] = (ts2 - 3600, val2)                                # a HEALTHY board an hour old
            page(); settle()
            n_healthy = builds["n"]
    finally:
        racing._form_cache.clear()
        racing._form_cache.update(saved_cache2)
    ck("UF6g through /api/ufc: a board holding a fighter rated off a failed read is served degraded, kept while under "
       "ten minutes old, REBUILT once past them and served healed -- while a healthy board an hour old is not rebuilt "
       "(six-hour TTL)",
       first.get("degraded") == 1 and mid.get("degraded") == 1 and n_mid == 1 and n_healed == 2
       and healed.get("degraded") == 0 and not healed["bouts"][0]["a"].get("degraded") and n_healthy == 2
       and ufc_sim.DEGRADED_TTL_S == 600, str((first.get("degraded"), n_mid, n_healed, healed.get("degraded"), n_healthy)))
    # -- the headline: Kalshi's de-vigged MID at weight 0, nothing calibrated over it
    hb = _board(1, [now + 86400])
    fa_, fb_ = hb["bouts"][0]["a"], hb["bouts"][0]["b"]
    fa_["win_pct"], fb_["win_pct"] = 80.0, 20.0
    qa = {"ask": 46, "bid": 42, "mid": 44.0, "spread": 4, "size": 10, "vol": 900, "oi": 50}
    qb = {"ask": 58, "bid": 54, "mid": 56.0, "spread": 4, "size": 10, "vol": 900, "oi": 50}
    hmap = {ufc_prices._norm(fa_["name"]): {"cents": 46, "ticker": "KXUFCFIGHT-26DEC05AAABBB-AAA", "name": ufc_prices._norm(fa_["name"]), "close_time": None, "q": qa},
            ufc_prices._norm(fb_["name"]): {"cents": 58, "ticker": "KXUFCFIGHT-26DEC05AAABBB-BBB", "name": ufc_prices._norm(fb_["name"]), "close_time": None, "q": qb}}
    import calibrate
    with _patched((ufc_prices, "_market_map", lambda: hmap), (calibrate, "ufc", lambda p: 0.99)):
        h = ufc_prices.attach(copy.deepcopy(hb))
    ha, hbb = h["bouts"][0]["a"], h["bouts"][0]["b"]
    ck("UF6h the headline is Kalshi's de-vigged MID (44 / (44 + 56)) at model weight 0, with NO calibration over it "
       "(a calibrator forced to 99% moves nothing), the model beside it, the ask as the buy price and edge = mid - ask",
       ha["fair_win"] == 44.0 and hbb["fair_win"] == 56.0 and ha["headline_src"] == "kalshi" and ha["win_pct"] == 80.0
       and ha["kalshi_cents"] == 46 and ha["edge"] == -2.0 and ha["confidence"] == 0.0 and h["model_weight"] == 0.0
       and ha["fades_market"] is True and "calibrate" not in inspect.getsource(ufc_prices.attach),
       str((ha.get("fair_win"), ha.get("headline_src"), ha.get("edge"))))
    wq = dict(qa, bid=20, mid=33.0, spread=26)
    with _patched((ufc_prices, "_market_map", lambda: dict(hmap, **{ufc_prices._norm(fa_["name"]): dict(hmap[ufc_prices._norm(fa_["name"])], q=wq)}))):
        hw = ufc_prices.attach(copy.deepcopy(hb))["bouts"][0]["a"]
    ck("UF6i a book that is not usable (26c wide) gives the de-vigged ASKS, labelled 'kalshi_wide', and NO edge; the "
       "model never enters the headline either way",
       hw["headline_src"] == "kalshi_wide" and hw["fair_win"] == round(100 * 46 / 104, 1) and hw["edge"] is None
       and hw["kalshi_cents"] == 46, str((hw.get("headline_src"), hw.get("fair_win"), hw.get("edge"))))
    # -- the record: the model in `ufc`, the registered pair once per fight in `ufc_reg`
    logged_many, logged_sh = [], []
    reg_board = copy.deepcopy(hb)
    tk_day = time.strftime("%y%b%d", time.gmtime(now + 3 * 86400)).upper()
    for side, suf in (("a", "AAA"), ("b", "BBB")):
        hmap[ufc_prices._norm(reg_board["bouts"][0][side]["name"])]["ticker"] = f"KXUFCFIGHT-{tk_day}AAABBB-{suf}"
    with _patched((ufc_prices, "_market_map", lambda: hmap), (ufc_sim, "board", lambda *a, **k: reg_board),
                  (predlog, "log_many", lambda model, rows: logged_many.append((model, list(rows))) or len(rows)),
                  (predlog, "log_shadow", lambda model, rows: logged_sh.append((model, list(rows))) or len(rows))):
        predlog._harvest_ufc()
    reg = [r for m, rows in logged_sh if m == "ufc_reg" for r in rows]
    ufc_rows = [r for m, rows in logged_many if m == "ufc" for r in rows]
    ck("UF6j the record logs the MODEL's figure in `ufc` (never the Kalshi headline), and the registered bucket gets ONE "
       "row per fight -- the smaller ticker -- with the model and Kalshi's de-vigged mid side by side",
       sorted((r[0][-3:], r[1]) for r in ufc_rows) == [("AAA", 0.8), ("BBB", 0.2)]
       and len(reg) == 1 and reg[0][0].endswith("-AAA") and reg[0][1] == 0.8 and abs(reg[0][3] - 0.44) < 1e-9,
       str((ufc_rows, reg)))
    ck("UF6k the record page shows the registered bucket's counts only (no running score before its read)",
       predlog.UFC_REG in predlog.SEALED and "predlog.SEALED" in inspect.getsource(app.api_sharp))
    # -- the registration: the read script is pinned, refuses early, and computes the rule's statistic
    import hashlib
    import importlib.util
    _spec = importlib.util.spec_from_file_location("ufc_headline_read", os.path.join(_ROOT, "research", "ufc_headline_read.py"))
    UHR = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(UHR)            # stdlib only; loaded by path so research/ never shadows a production module
    rule = json.load(open(os.path.join(_ROOT, "research", "data", "ufc_headline", "prereg.json")))
    sha = hashlib.sha256(open(os.path.join(_ROOT, "research", "ufc_headline_read.py"), "rb").read()).hexdigest()
    t_reg = UHR._reg_ts(rule)
    rows_ = []
    for i in range(12):
        card = ("26DEC05", "26DEC12", "26DEC19")[i % 3]
        rows_.append({"ticker": f"KXUFCFIGHT-{card}F{i:02d}G{i:02d}-F{i:02d}", "event_ts": t_reg + 86400 * (1 + i % 3),
                      "graded": 1, "outcome": i % 2,
                      "shadow": {"ufc_reg": {"prob": 0.6, "ts": t_reg + 10, "mkt": 0.55}}})
    rows_.append(dict(rows_[0], ticker=rows_[0]["ticker"][:-3] + "G00"))          # the same fight's other ticker
    rows_.append(dict(rows_[1], shadow={"ufc_reg": {"prob": 0.6, "ts": t_reg - 10, "mkt": 0.55}},
                      ticker="KXUFCFIGHT-26DEC05EARLYX-EAR"))                       # logged before registration
    F_, cnt = UHR.fights(rows_, rule)
    D, se, N, G = UHR.statistic(F_)
    d = [UHR._ll(0.55, f["y"]) - UHR._ll(0.6, f["y"]) for f in F_]
    Dm = sum(d) / len(d)
    by = {}
    for f, x in zip(F_, d):
        by[f["card"]] = by.get(f["card"], 0.0) + x - Dm
    se_hand = (3 / 2 * sum(v * v for v in by.values()) / len(d) ** 2) ** 0.5
    import io
    import contextlib
    pairs_path = os.path.join(os.environ.get("TMPDIR", "/tmp"), "ufc_reg_pairs_guard.json")
    json.dump({"rows": rows_}, open(pairs_path, "w"))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc_read = UHR.main(["read", "--pairs", pairs_path])
    ck("UF6l the registration pins its read script by sha256, counts one row per fight and none before the "
       "registration, computes D and the card-clustered SE as the rule states, and refuses to read short of 300",
       rule["frozen_sha256"]["research/ufc_headline_read.py"] == sha and rule["minimum"]["graded_fights"] == 300
       and cnt["graded"] == 12 and cnt["before_registration"] == 1 and N == 12 and G == 3
       and abs(D - Dm) < 1e-12 and abs(se - se_hand) < 1e-12 and rc_read == 2 and "refused" in buf.getvalue()
       and not os.path.exists(UHR.OUT), str((cnt, N, G, D, se, se_hand, rc_read)))
    # -- DraftKings' strike scoring: 0.2 every strike landed, 0.2 more a significant one
    sc_src = open(os.path.join(_ROOT, "research", "ufc_dd_simcheck.py"), encoding="utf-8").read()   # not imported:
    # importing it routes racing's reads through the research cache for the whole process
    ck("UF6m DraftKings' MMA strikes: 0.2 every strike landed and 0.2 MORE a significant one (0.4 in all), in the "
       "table, the simulator, the page's scoring card and the historical grader",
       dk_scoring.UFC["strike"] == 0.2 and dk_scoring.UFC["sig_strike"] == 0.2
       and abs(ufc_sim._SS_PTS - 0.4) < 1e-12 and ufc_sim._NS_PTS == 0.2
       and '0.2 * v["TSL"] + 0.2 * v["SSL"]' in sc_src and "_ns_pm(f) * end_min, rng_ns" in sc_src
       and any(r[0] == "Significant Strike Landed" for g in dk_scoring.card("ufc") for r in g["rows"]))
    a6 = dict(ufc_data._default("A", "A", 5), ss_pm=5.1, record_w=3, record_l=2)
    b6 = dict(ufc_data._default("B", "B", 5), ss_pm=3.2, record_w=2, record_l=3)
    with _patched((ufc_data, "career_profile", lambda fid: None)):
        r_ns = ufc_sim.simulate_bout(dict(a6, ns_pm=2.5), dict(b6, ns_pm=0.8), rounds=3, n=4000, seed=5)
        r_0 = ufc_sim.simulate_bout(dict(a6, ns_pm=0.0), dict(b6, ns_pm=0.0), rounds=3, n=4000, seed=5)
    diff = [x - y for x, y in zip(r_ns["a"]["dk_arr"], r_0["a"]["dk_arr"])]
    ck("UF6n the non-significant strikes draw from their OWN stream: on one seed the winner, method, round and every "
       "other draw are unchanged -- only the points gain 0.2 a strike (never fewer) -- and the term is the size the "
       "rate implies (2.5 a minute over the sim's minutes)",
       r_ns["a"]["won_arr"] == r_0["a"]["won_arr"] and r_ns["samples"] == r_0["samples"] and r_ns["method"] == r_0["method"]
       and all(x >= -1e-9 and abs(round(x / 0.2) * 0.2 - x) < 0.051 for x in diff)
       and 0.8 * 2.5 * 0.2 * 10 < r_ns["a"]["proj"] - r_0["a"]["proj"] < 2.5 * 0.2 * 15,
       str((r_ns["a"]["proj"], r_0["a"]["proj"])))
    ck("UF6o ratings carry each fighter's own non-significant rate (ESPN's TSL - SSL a minute, shrunk by the rating's "
       "own K toward the measured league 1.59); a placeholder carries the league figure",
       ufc_data._LG["ns_pm"] == 1.59 and ufc_data._default("x", "x", 0)["ns_pm"] == 1.59
       and '"ns": (max(0, ms["TSL"] - ms.get("SSL", 0)) if "TSL" in ms else None)' in inspect.getsource(ufc_data.fighter_rating)
       and "_ns_pm(f) * end_min, rng_ns" in inspect.getsource(ufc_sim.simulate_bout))


def main():
    fails = []

    def ck(name, ok, detail=""):
        print(("  ok   " if ok else "  FAIL ") + name + ("" if ok or not detail else f"\n         {detail}"))
        if not ok:
            fails.append(name)
    run(ck)
    print(f"\n{'ALL PASS' if not fails else str(len(fails)) + ' FAILED'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
