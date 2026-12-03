"""Guards for the site's layout (2026-12-03; the owner: "look through the website and put everything where it needs to
go. Some NBA stuff is in nfl, mlb stuff is in featured, stuff is everywhere ... pick6 should be in both nfl, NBA. Dfs
should be in both NFL and NBA. I also want you to reopen the MLB tab BUT ONLY for data ... don't let the simulations
continue for mlb").

    LY1  one page per nav button and one opener per page (static/app.js _PAGE_OPEN); the nav's groups are Sports,
         Markets and Tools; every page id is unique
    LY2  the sport pages offer their views in ONE order (Games, Players, Props, Pick 6, DFS, Combos, Season, plus the
         few a sport has of its own); NFL and NBA each have Props, Pick 6 and DFS; the NFL Pick 6 picker is NFL only
         (no switch to NBA) and the NBA one lives on the NBA page
    LY3  MLB is data only: the MLB page reads the season review and the graded records (mlb_review.READABLE) and
         nothing else -- no slate, edge finder or combo maker in the markup, no baseball game sim or MLB DFS in the
         simulator, no MLB board in the season simulator, and the wall of wins (whose presets call can start MLB
         recipe work) is not loaded
    LY4  a card two pages share (the DFS builder, the props scanner, the season simulator, the Pick 6 ledger, the NFL
         player board) is ONE node, parked once and moved into the view that shows it; every mount it uses exists
    LY5  the place is in the address (#page/view, the back button, a remembered last place), and the old tab names a
         bookmark may carry (bestbets, sports, baseball, matchups, sim) land on their new pages
    LY6  in Chromium at 412 px (tests/mobile_harness.js, the real page and scripts): every page and every view opens
         with exactly one page and one view on screen, the shared card inside it, the address written, the view switch
         still on screen 1,500 px down, no page error and no sideways scroll
    LY8  the owner's placement rule (2026-12-03: "anything effecting a sport that sport goes in its own tab. For things
         that effect multiple sports such as dfs, pick6, kalshi ... will need to be updated across the ... different
         sports pages"): an element named for a sport sits on that sport's page only (a parked card only mounted
         there, or gated by the page's sport); a cross-sport feature (CROSS_SPORT) is a view on EVERY page listed for
         it and on no other, so adding it to a sport, or a sport to it, means updating this table and every page
    LY7  the shared DFS builder keeps one results box and one pasted file per page (a build running on one page never
         lands on another), and a pasted file for another sport is named and sent to its page; an opener waits for
         the page's later scripts

    VIGIL_NO_BG=1 python3 tests/guards_auto_layout.py      # exits 1 on any failed check
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

ORDER = ["games", "fights", "matches", "fbs", "fcs", "review", "records", "best", "live", "markets", "edges",
         "players", "props", "pick6", "futures", "dfs", "combos", "season", "sim"]
# Features that span sports (the owner's rule): the pages that carry each as a view. Add a sport to a feature, or a
# feature to a sport, here AND on the page; LY8 fails until both agree. The Kalshi slip builders are the Combos views
# (college, soccer and tennis build theirs inside their own boards).
CROSS_SPORT = {"dfs": ["nfl", "nba", "ufc", "racing", "lol"], "pick6": ["nfl", "nba", "lol"],
               "props": ["nfl", "nba"], "season": ["nfl", "nba", "nhl", "racing"], "combos": ["nfl", "ufc"]}
# An element named for a sport (its id's prefix) and the page that owns it.
_SPORT_ID = re.compile(r"^(nfl|nba|nhl|ufc|tn|lol|soccer|cfb|fcs|mlb|cx|wx)[A-Z]|^fb(Cfb|Fcs)$|^bb(Record|PropLog|SlipLog)$"
                       r"|^p6Quick(NFL|NBA)$")
_OWNER = {"nfl": "nfl", "nba": "nba", "nhl": "nhl", "ufc": "ufc", "tn": "tennis", "lol": "lol", "soccer": "soccer",
          "cfb": "cfb", "fcs": "cfb", "mlb": "mlb", "cx": "crypto", "wx": "weather"}
# Inside the shared DFS builder, a sport's own box that empties itself on every other sport's page.
_GATED = {"nflBrBox": ("static/nflbr.js", 'if (sp !== "nfl") { box.innerHTML = ""; delete box.dataset.ready; return; }')}


def _owner(i):
    m = _SPORT_ID.match(i)
    if not m:
        return None
    return _OWNER[m.group(1)] if m.group(1) else "cfb" if m.group(2) else "mlb" if m.group(3) else m.group(4).lower()


SHARED = {"simCard": "sim", "mxCard": "mx", "featCard": "feat", "p6LedgerBox": "p6ledger", "nflSimCard": "nflSim"}


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def _pages(html):
    out = {}
    for m in re.finditer(r'<div id="tab-([a-z]+)" class="page hidden">', html):
        pid = m.group(1)
        body = html[m.start():html.index(f"<!-- /tab-{pid} -->", m.start())]
        nav = body[body.index("<header"):body.index("</header>")]
        out[pid] = {"body": body, "views": re.findall(r'<button class="vtab[^"]*" data-view="([a-z0-9]+)">', nav)}
    return out


def run(ck):
    html, js = _read("templates", "index.html"), _read("static", "app.js")
    css = _read("static", "style.css")
    pages = _pages(html)
    tabs = re.findall(r'<button class="tab[^"]*" data-tab="([a-z]+)">', html)
    opener = js[js.index("const _PAGE_OPEN = {"):js.index("function setupTabs()")]
    opened = set(re.findall(r"^  ([a-z]+): ", opener, re.M))
    groups = re.findall(r'<span class="navhead">([A-Za-z]+)</span>', html)
    ck("LY1 one page per nav button, one opener per page, the nav grouped Sports / Markets / Tools, page ids unique",
       sorted(tabs) == sorted(pages) and set(tabs) == opened and groups == ["Sports", "Markets", "Tools"]
       and len(tabs) == len(set(tabs)) and html.count('id="tab-') == len(pages),
       str((sorted(set(tabs) ^ set(pages)), sorted(set(tabs) ^ opened), groups)))

    orders = {p: [ORDER.index(v) for v in d["views"]] for p, d in pages.items()}
    nfl_q = re.search(r'<div id="p6QuickNFL"[^>]*>', html).group(0)
    ck("LY2 every page lists its views in the one order; NFL and NBA each have Props, Pick 6 and DFS; the NFL Pick 6 "
       "picker is NFL only and the NBA one sits on the NBA page",
       all(o == sorted(o) for o in orders.values())
       and all({"props", "pick6", "dfs", "season"} <= set(pages[p]["views"]) for p in ("nfl", "nba"))
       and 'data-sport="nfl"' in nfl_q and "data-switch" not in nfl_q
       and 'id="p6QuickNBA"' in pages["nba"]["body"] and 'id="nbaDfs"' in pages["nba"]["body"]
       and "p6QuickNBA" not in pages["nfl"]["body"],
       str({p: d["views"] for p, d in pages.items() if orders[p] != sorted(orders[p])}))

    mlb = pages["mlb"]["body"]
    mlbview = js[js.index("function mlbView(v) {"):js.index("function lolView(v) {")]
    sim = html[html.index('<section class="card" id="simCard">'):]
    sim = sim[:sim.index("</section>")]
    feat = html[html.index('<section class="card" id="featCard">'):]
    feat = feat[:feat.index("</section>")]
    import mlb_review
    ck("LY3 MLB is data only: the review and the graded records (the game record, the prop and slip logs), no slate / "
       "edge / combo markup, no baseball game sim or MLB DFS in the simulator, no MLB season board, no wall of wins",
       pages["mlb"]["views"] == ["review", "records"]
       and all(f'id="{i}"' not in html for i in ("bbGames", "bbDate", "edgeResults", "bbCombos", "bbPick6", "bbValue",
                                                    "hitsResults"))
       and 'id="mlbReview"' in mlb and 'id="bbRecord"' in mlb and 'id="bbPropLog"' in mlb and 'id="bbSlipLog"' in mlb
       and set(re.findall(r"\b(load\w+|render\w+|init\w+)\(", mlbview)) == {"loadBaseballRecord", "loadPropLog",
                                                                             "loadSlipLog", "renderMlbReview"}
       and '<option value="game">' not in sim and '<option value="mlb">' not in sim
       and 'data-fsport="mlb"' not in feat and '_featSport = "nfl";' in js
       and {"/api/baseball/record", "/api/baseball/proplog", "/api/baseball/sliplog?sport=mlb"}
       <= {r[0] for r in mlb_review.READABLE} and not any("presets" in r[0] for r in mlb_review.READABLE)
       and 'loadSlipLog("bbSlipLog", "mlb");' in mlbview,
       mlbview[:300])

    park = html[html.index('<div id="parking"'):html.index("<!-- /parking -->")]
    mounts = set(re.findall(r'data-mount="([a-zA-Z0-9]+)"', html))
    ck("LY4 each shared card is one node, parked once and moved into the view that shows it (_mountShared); every "
       "mount name a view carries has its card",
       all(html.count(f'id="{c}"') == 1 and f'id="{c}"' in park for c in SHARED)
       and mounts == set(SHARED.values())
       and all(f'_mountShared("{c}"' in js for c in SHARED)
       and "if (el && m && el.parentElement !== m) m.appendChild(el);" in js,
       str((sorted(mounts), [c for c in SHARED if f'id="{c}"' not in park])))

    show = js[js.index("function showPage(page, view, opts) {"):js.index("function _placeFromAddress()")]
    place = js[js.index("function _placeFromAddress()"):js.index("const _PAGE_OPEN = {")]
    alias = re.search(r"const _PAGE_ALIAS = \{([^}]*)\}", js).group(1)
    ck("LY5 the place is in the address and remembered; the back button walks it; an old bookmark's tab name lands on "
       "its new page",
       'history.pushState(null, "", hash)' in show and 'history.replaceState(null, "", hash)' in show
       and 'localStorage.setItem("vigilPlace"' in show and 'localStorage.getItem("vigilPlace")' in place
       and 'window.addEventListener("popstate"' in js
       and all(f"{k}: " in alias for k in ("bestbets", "sports", "baseball", "matchups", "sim"))
       and ".viewnav {" in css and "position: sticky" in css[css.index(".viewnav {"):css.index("}", css.index(".viewnav {"))])

    misplaced = [(pid, i) for pid, d in pages.items() for i in re.findall(r'id="([^"]+)"', d["body"])
                 if _owner(i) and _owner(i) != pid]
    parked = []
    for c, mname in SHARED.items():
        card = park[park.index(f'id="{c}"'):]
        card = card[:card.index("</section>")]
        mounted_on = {pid for pid, d in pages.items() if f'data-mount="{mname}"' in d["body"]}
        for i in re.findall(r'id="([^"]+)"', card):
            o = _owner(i)
            if o and mounted_on != {o} and not (i in _GATED and _GATED[i][1] in _read(_GATED[i][0])):
                parked.append((c, i, sorted(mounted_on)))
    views = {p: set(d["views"]) for p, d in pages.items()}
    cross = {f: sorted(p for p, v in views.items() if f in v) for f in CROSS_SPORT}
    ck("LY8 one sport, one page: an element named for a sport sits on that sport's page only (a parked card mounted "
       "only there, or gated by the page's sport); each cross-sport feature is a view on exactly the pages its table "
       "lists, so a change to DFS, Pick 6, props, the season simulator or the Kalshi slips is made on every one",
       not misplaced and not parked and cross == {f: sorted(p) for f, p in CROSS_SPORT.items()},
       str((misplaced[:5], parked[:5], {f: v for f, v in cross.items() if v != sorted(CROSS_SPORT[f])})))

    from guards_auto_mobile import _playwright
    node, node_path = _playwright()
    if not node:
        ck(f"LY6 browser checks skipped here: {node_path} (they run where node, Playwright and Chromium are)", True)
        return
    import app as A
    c = A.app.test_client()
    page_html = c.get("/").get_data(as_text=True)
    api = {"/api/tiers": c.get("/api/tiers").get_json(), "/api/mlb/review": c.get("/api/mlb/review").get_json()}
    expect = {("nfl", "players"): "nflSimCard", ("nfl", "pick6"): "p6LedgerBox", ("nfl", "props"): "mxCard",
              ("nfl", "dfs"): "simCard", ("nfl", "season"): "featCard", ("nba", "props"): "mxCard",
              ("nba", "pick6"): "p6LedgerBox", ("nba", "season"): "featCard", ("nhl", "season"): "featCard",
              ("ufc", "dfs"): "simCard", ("racing", "season"): "featCard", ("racing", "dfs"): "simCard",
              ("lol", "dfs"): "simCard", ("weather", "sim"): "simCard", ("commodities", None): "simCard"}
    cards = []
    for pid, d in pages.items():
        for v in (d["views"] or [None]):
            hashv = f"#{pid}" + (f"/{v}" if len(d["views"]) > 1 else "")
            cards.append({"name": f"{pid}-{v or 'main'}", "root": "main", "wait": 300,
                          "fixture": {"p": pid, "v": v, "want": expect.get((pid, v)), "hash": hashv},
                          "js": """
  showPage(__F.p, __F.v);
  await __sleep(350);
  const on = [...document.querySelectorAll("main > .page")].filter((p) => !p.classList.contains("hidden"));
  if (on.length !== 1 || on[0].id !== "tab-" + __F.p) throw new Error("pages on screen: " + on.map((p) => p.id));
  const views = [...on[0].querySelectorAll(":scope > .view")].filter((x) => !x.classList.contains("hidden"));
  if (views.length !== 1) throw new Error("views on screen: " + views.length);
  if (__F.want && !views[0].contains(document.getElementById(__F.want))) throw new Error(__F.want + " is not in the view");
  if (location.hash !== __F.hash) throw new Error("address " + location.hash);
  // the view switch stays on screen while a long board scrolls (it is the page's child, not the head's)
  const vn = on[0].querySelector(".viewnav");
  if (vn) {
    const pad = document.createElement("div"); pad.style.height = "4000px"; views[0].appendChild(pad);
    window.scrollTo(0, 1500); await __sleep(120);
    const top = vn.getBoundingClientRect().top;
    pad.remove(); window.scrollTo(0, 0);
    if (top < 0 || top > 80) throw new Error("view switch scrolled away: top " + Math.round(top));
  }
"""})
    # LY7's browser half: NFL lineups never show under UFC DFS, and come back with the NFL page
    cards.append({"name": "ly7-swap", "root": "main", "wait": 300, "fixture": None, "js": """
  showPage("nfl", "dfs"); await __sleep(600);
  document.getElementById("simResults").innerHTML = "<div id='ly7mark'>NFL LINEUPS</div>";
  document.getElementById("dfsCsv").value = "nfl,file";
  const held = document.getElementById("simResults");
  showPage("ufc", "dfs"); await __sleep(600);
  if (document.getElementById("ly7mark")) throw new Error("the NFL lineups showed under UFC DFS");
  if (document.getElementById("dfsCsv").value) throw new Error("the NFL file stayed in UFC's box");
  held.innerHTML += "<div id='ly7late'>late</div>";                 // a build still running on the NFL page lands
  if (document.querySelector("#simResults #ly7late")) throw new Error("a late NFL result landed on UFC's page");
  showPage("nfl", "dfs"); await __sleep(600);
  if (!document.querySelector("#simResults #ly7mark") || !document.querySelector("#simResults #ly7late"))
    throw new Error("the NFL lineups did not come back with the NFL page");
  if (document.getElementById("dfsCsv").value !== "nfl,file") throw new Error("the NFL file did not come back");
"""})
    tmp = tempfile.mkdtemp(prefix="vigil-layout-")
    try:
        sp = os.path.join(tmp, "spec.json")
        with open(sp, "w", encoding="utf-8") as fh:
            json.dump({"html": page_html, "static_dir": os.path.join(ROOT, "static"), "api": api, "width": 412,
                       "cards": cards, "shots_dir": os.environ.get("VIGIL_LAYOUT_SHOTS") or None}, fh)
        r = subprocess.run([node, os.path.join(ROOT, "tests", "mobile_harness.js"), sp], capture_output=True, text=True,
                           env=dict(os.environ, NODE_PATH=node_path), timeout=900)
        res = json.loads(r.stdout) if r.returncode == 0 else []
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        res, r = [], type("R", (), {"stderr": str(e)})()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    swap = [m for m in res if m["name"] == "ly7-swap"]
    res = [m for m in res if m["name"] != "ly7-swap"]
    cards = [c_ for c_ in cards if c_["name"] != "ly7-swap"]
    bad = [(m["name"], m.get("snippet_error"), m.get("errors"), m.get("sw")) for m in res
           if m.get("snippet_error") or m.get("errors") or (m.get("sw") or 0) > 412]
    ck(f"LY6 at 412 px every page and view opens alone, its shared card inside it, the address written, the view "
       f"switch still on screen 1,500 px down, no page error and no sideways scroll ({len(res)} of {len(cards)} views)",
       len(res) == len(cards) and not bad, str(bad[:6]) or (r.stderr or "")[-400:])
    swap_js = js[js.index("function _simSwap(key) {"):js.index("function _simAllowed()")]
    det = js[js.index("const det = dfsDetectSport("):js.index("dfsMlbToggle();", js.index("const det = dfsDetectSport("))]
    show = js[js.index("function showPage(page, view, opts) {"):js.index("function _placeFromAddress()")]
    ck("LY7 the shared DFS builder keeps one results box and one pasted file per page -- the box on screen is detached "
       "for its page, so a build still running writes there, never on the new page; a pasted file for another sport is "
       "named and sent to its page; an opener waits for the page's later scripts",
       bool(swap) and not swap[0].get("snippet_error") and not swap[0].get("errors")
       and 'cur.removeAttribute("id");' in swap_js and "_simKept[_simCtx] = {" in swap_js
       and "if (ok && !ok.includes(det)) {" in det and "return;" in det
       and 'if (open && document.readyState !== "loading") open(view);' in show
       and 'document.addEventListener("DOMContentLoaded", () =>' in show and '"load"' not in show
       and '$("dfsCsv").value = "";' in det,
       str(swap[0].get("snippet_error") if swap else "no run"))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
