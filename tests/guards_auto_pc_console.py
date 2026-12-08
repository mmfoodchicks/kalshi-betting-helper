"""Guards for the PC's console banners and the watcher (2026-12-04; section PCC).

The owner: "Could you add some syntax to the terminal window ... so I know when the last pull was ... something
that tells me and differentiates between why the terminal pulled. If it was just a standard pull for updating the
site, a code update, or a file entry". And: "is there a way to make the batch file automatically pull and refresh
so I dont have to wait". So every piece of work the PC starts prints one banner (pcstamp.banner: the reason and
the PC's clock, right-aligned, over a rule), and a watcher lane (pc_worker.py --watch) takes standings files and
DraftKings relay requests as they come instead of on the cycle's or the boards pass's timer.

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_pc_console.py      # exits 1 on any failed check
"""
import inspect
import io
import os
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def run(ck):
    import pc_loop as L
    import pc_worker as W
    import pcstamp as P

    # ---- PCC1 the banner itself -------------------------------------------------------------------------
    buf = io.StringIO()
    when = time.mktime((2026, 12, 4, 12, 4, 0, 0, 0, -1))
    txt = P.banner("update", ["9fe3f8e -> 1a2b3c4: a subject", "restarting on the new code"], when=when, out=buf)
    lines = txt.split("\n")
    ck("PCC1 a banner is a blank line, the reason and the PC's clock right-aligned to the rule's width, a rule of "
       "'=' and the detail lines indented under it (the owner's sketch: 'New Built 12:04' over a line of '=')",
       txt == buf.getvalue() and lines[0] == "" and lines[1] == "Code update  12:04 PM".rjust(P.WIDTH)
       and lines[2] == "=" * P.WIDTH and lines[3] == "  9fe3f8e -> 1a2b3c4: a subject"
       and lines[4] == "  restarting on the new code" and txt.endswith("\n"), repr(txt))
    labels = list(P.KINDS.values())
    ck("PCC2 every reason has its own label -- the owner's three (a site refresh, a code update, a file entry) and "
       "the builds told apart by who asked (Schedule build vs Requested build) -- and no two reasons share one",
       len(set(labels)) == len(labels)
       and {P.KINDS[k] for k in ("refresh", "update", "file", "schedule", "request")}
       == {"Site refresh", "Code update", "File entry", "Schedule build", "Requested build"}, str(P.KINDS))

    # ---- PCC3 where each banner is printed (the code paths that start the work) --------------------------
    src_loop_upd = inspect.getsource(L._apply_update)
    src_main = inspect.getsource(L.main)
    ck("PCC3 the loop prints 'Started' (with the commit it runs) when it comes up and 'Code update' (old -> new "
       "commit and its subject) after a successful pull -- never before the pull has succeeded",
       'pcstamp.banner("start"' in src_main and 'pcstamp.banner("update"' in src_loop_upd
       and src_loop_upd.index('pcstamp.banner("update"') > src_loop_upd.index("if rc != 0:"), "")
    places = {"refresh": W.boards_main, "nightly": W._task_deep, "bench": W._task_gpu_bench,
              "capture": W._task_sd_capture, "eval": W.eval_main, "relay": W._task_dk_relay,
              "file": W._standings_pass}
    missing = [k for k, fn in places.items() if f'pcstamp.banner("{k}"' not in inspect.getsource(fn)]
    builds = [fn for fn in (W._task_classic_tourney, W._task_showdown_tourney)
              if "_build_banner(why" not in inspect.getsource(fn)]
    ck("PCC4 every lane says why it moved: the boards pass 'Site refresh', each nightly job, the GPU benchmark, "
       "a showdown capture, a lineup check, a DraftKings relay that sent something, each standings file; both "
       "tournament builds through _build_banner, and a picked build as 'Requested build'",
       not missing and not builds and 'pcstamp.banner("request"' in inspect.getsource(W._picked_builds),
       f"missing {missing} builds {builds}")
    got = []
    saved_b = P.banner
    try:
        P.banner = lambda kind, detail=None, **kw: got.append((kind, detail))
        W._build_banner("queued from the tab", "classic board", {"games": 9, "tag": None}, 157298)
        W._build_banner("the Saturday window (6 pm-midnight MT)", "classic board", {"games": 9}, 157298)
        W._build_banner("pool changed", "showdown board", {"matchup": "KC @ LAR", "games": 1}, 157403)
    finally:
        P.banner = saved_b
    ck("PCC5 a tournament build's banner says who asked as the board's own requested_by does (_requested_by): a "
       "Build from the tab is 'request', every rule of the PC's own is 'schedule'; the slate and the reason under it",
       [k for k, _d in got] == ["request", "schedule", "schedule"]
       and "KC @ LAR showdown (draft group 157403)" in got[2][1][0] and got[1][1][1].startswith("why: the Saturday")
       and "9 games" in got[0][1][0], str(got))

    # ---- PCC6 the relay's banner, only when something was sent -------------------------------------------
    url_c = "https://api.draftkings.com/contests/v1/contests/198136696?format=json"
    url_d = "https://api.draftkings.com/draftgroups/v1/draftgroups/157215/draftables?format=json"
    saved = (W._api, W._cfg_value, P.banner)
    got, sent_bodies = [], []
    try:
        W._cfg_value = lambda key: None
        P.banner = lambda kind, detail=None, **kw: got.append((kind, detail))
        W._api = lambda u, t, path, **kw: {"wanted": [{"url": url_c, "relay_age": None},
                                                      {"url": url_d, "relay_age": 10.0}], "refresh_s": 240}
        n1 = W._task_dk_relay("u", "t", fetch=lambda u: {"ok": 1}, post=lambda u, b: sent_bodies.append(u))
        W._api = lambda u, t, path, **kw: {"wanted": [{"url": url_d, "relay_age": 10.0}], "refresh_s": 240}
        n2 = W._task_dk_relay("u", "t", fetch=lambda u: {"ok": 1}, post=lambda u, b: sent_bodies.append(u))
    finally:
        W._api, W._cfg_value, P.banner = saved
    ck("PCC6 'DraftKings relay' is printed when the PC sent the server a page it was refused, naming it ('contest "
       "198136696'), and not on a look that sent nothing (a copy still fresh is skipped, as before)",
       n1 == 1 and n2 == 0 and sent_bodies == [url_c] and len(got) == 1 and got[0][0] == "relay"
       and "contest 198136696" in got[0][1][0], str((n1, n2, got)))

    # ---- PCC7 the drop folder, one folder deep ------------------------------------------------------------
    import dk_standings as DS
    d = tempfile.mkdtemp()
    for rel in ("contest-standings-198416490.zip", "contest-standings-198150093.csv", "notes.txt",
                os.path.join("contest-standings-198005475", "contest-standings-198005475.csv"),
                os.path.join("contest-standings-198005475", "readme.txt"),
                os.path.join("extract", "deeper", "contest-standings-111.csv")):
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write("x")
    names = DS.export_names(d)
    readers = [fn for fn in (DS.intake, __import__("dk_postgame").tick, __import__("dfs_learn").tick_pc,
                             __import__("dk_standings_nba").intake)
               if "export_names(" not in inspect.getsource(fn)]
    ck("PCC7 the standings folder is read at the top AND one folder down (Windows' Extract All puts DraftKings' "
       "CSV in a folder named after the zip; the owner's pc-standings held five such folders the intake never "
       "opened), nothing deeper and nothing without a contest id; every reader of the folder (the intake, the "
       "postgame, the learning record, the NBA intake) lists it through export_names",
       names == sorted(["contest-standings-198150093.csv", "contest-standings-198416490.zip",
                        os.path.join("contest-standings-198005475", "contest-standings-198005475.csv")])
       and not readers and DS.export_names(os.path.join(d, "nope")) == [], f"{names} {readers}")

    # ---- PCC8 the watcher's step: a file must hold still for a look, and runs one pass ---------------------
    looks = iter([{}, {}, {"a": (100, 1)}, {"a": (900, 2)}, {"a": (900, 2)}, {"a": (900, 2)},
                  {"a": (900, 2), "b": (5, 3)}, {"a": (900, 2), "b": (5, 3)}])
    passes, syncs, relays = [], [], []
    state = {}
    out = []
    for i in range(8):
        r = W.watch_step(state, snapshot=lambda: next(looks),
                         standings=lambda: (passes.append(1), [123] if len(passes) > 1 else [])[1],
                         relay=lambda: relays.append(1) or 0, sync=lambda: syncs.append(1))
        out.append(r["standings"])
    ck("PCC8 the watcher asks the relay on every look and runs a standings pass only when the folder differs from "
       "the last pass's look AND held still for a whole look (a download still growing waits): its first two looks "
       "run one pass (files dropped while it was down), a growing file waits, each new file then runs exactly one "
       "pass, and the summaries are uploaded at once only when a pass wrote something",
       len(relays) == 8 and len(passes) == 3 and out[1] == [] and out[4] == [123] and out[7] == [123]
       and [o is None for o in out] == [True, False, True, True, False, True, True, False] and len(syncs) == 2,
       f"{out} passes={len(passes)} syncs={len(syncs)}")

    # ---- PCC8b a pass skipped because another holds the folder is NOT marked read -----------------------
    looks_b = iter([{"a": (1, 1)}, {"a": (1, 1)}, {"a": (1, 1)}, {"a": (1, 1)}])
    answers = iter([None, [5], [5]])
    calls_b, out_b = [], []
    state_b = {}
    for i in range(4):
        r = W.watch_step(state_b, snapshot=lambda: next(looks_b),
                         standings=lambda: (calls_b.append(1), next(answers))[1])
        out_b.append(r["standings"])
    ck("PCC8b a look whose pass was skipped because another pass held pc-standings (None) is not marked read: the "
       "next look runs it (the cycle's pass may have listed the folder before the file arrived; marked read, the file "
       "waited for the next cycle -- Fable's review)",
       len(calls_b) == 2 and out_b[1] is None and out_b[2] == [5] and out_b[3] is None, f"{out_b} {len(calls_b)}")

    # ---- PCC9 one standings pass at a time, and a killed pass releases the folder -------------------------
    import subprocess
    sdir = tempfile.mkdtemp()
    saved_env = os.environ.get("VIGIL_SIM_CACHE_DIR")
    saved_pass = W._standings_pass
    ran = []
    child_said, after_kill = "", "?"
    try:
        os.environ["VIGIL_SIM_CACHE_DIR"] = sdir
        W._standings_pass = lambda: ran.append(1) or [7]
        held = W._standings_lock()
        busy = W._task_standings()
        W._standings_unlock(held)
        free = W._task_standings()
        open(W._standings_lock_path(), "w").write("left behind")      # a file with no holder: free
        leftover = W._task_standings()
        # a pass in ANOTHER process holds it, then is killed (no finally runs: an update's terminate, a closed window)
        child = subprocess.Popen(
            [sys.executable, "-c", "import sys, time; sys.path.insert(0, sys.argv[1]); import pc_worker as W; "
             "fh = W._standings_lock(); print('held' if fh else 'no', flush=True); time.sleep(120)", _ROOT],
            stdout=subprocess.PIPE, text=True, env=dict(os.environ, VIGIL_SIM_CACHE_DIR=sdir, VIGIL_NO_BG="1"))
        try:
            child_said = child.stdout.readline().strip()
            during = W._task_standings()
        finally:
            child.kill()
            child.wait(timeout=30)
        after_kill = W._task_standings()
    finally:
        W._standings_pass = saved_pass
        if saved_env is None:
            os.environ.pop("VIGIL_SIM_CACHE_DIR", None)
        else:
            os.environ["VIGIL_SIM_CACHE_DIR"] = saved_env
    ck("PCC9 the cycle's standings pass and the watcher's never run at once (both rewrite the deep store's index), "
       "by the OPERATING SYSTEM's lock on an open handle: a held lock skips the pass (None), a released one runs it, "
       "a lock file left with no holder is free, and a pass in another process that is KILLED mid-run releases it "
       "with its process -- the first version's lock file blocked all intake for three hours after one",
       held is not None and busy is None and free == [7] and leftover == [7] and child_said == "held"
       and during is None and after_kill == [7] and len(ran) == 3,
       f"{busy} {free} {leftover} {child_said!r} {after_kill}")

    # ---- PCC12 the relay backs off a url that fails on the PC ----------------------------------------------
    url_f = "https://api.draftkings.com/contests/v1/contests/198999999?format=json"
    saved = (W._api, W._cfg_value)
    fetched = []

    def _boom(u):
        fetched.append(u)
        raise OSError("refused here too")
    try:
        W._cfg_value = lambda key: None
        W._api = lambda u, t, path, **kw: {"wanted": [{"url": url_f, "relay_age": None}], "refresh_s": 240}
        W._RELAY_FAILED.pop(url_f, None)
        t0 = 1_000_000.0
        for k in range(20):                                      # the watcher's 15-s looks for five minutes
            W._task_dk_relay("u", "t", fetch=_boom, post=lambda u, b: None, quiet=True, now=t0 + 15 * k)
        n_inside = len(fetched)
        W._task_dk_relay("u", "t", fetch=_boom, post=lambda u, b: None, quiet=True, now=t0 + W.RELAY_FAIL_BACKOFF_S)
        n_after = len(fetched)
        W._task_dk_relay("u", "t", fetch=lambda u: {"ok": 1}, post=lambda u, b: None, quiet=True,
                         now=t0 + 2 * W.RELAY_FAIL_BACKOFF_S)
        cleared = url_f not in W._RELAY_FAILED
    finally:
        W._api, W._cfg_value = saved
        W._RELAY_FAILED.pop(url_f, None)
    ck("PCC12 a wanted url the PC cannot fetch (or send) is tried again only after RELAY_FAIL_BACKOFF_S, not on every "
       "15-s look -- without it a url failing here was read from the owner's home address four times a minute for "
       "up to two days (Fable's review); a success clears it",
       W.RELAY_FAIL_BACKOFF_S >= 300 and n_inside == 1 and n_after == 2 and cleared, f"{n_inside} {n_after} {cleared}")

    # ---- PCC13 the intake reads each file of a contest once (duplicates, a zip beside its CSV) ---------------
    import deep_cache as DC
    d13 = tempfile.mkdtemp()
    for rel, body in (("contest-standings-500.zip", b"zip bytes"), ("contest-standings-500 (1).zip", b"zip bytes"),
                      (os.path.join("contest-standings-500", "contest-standings-500.csv"), b"csv bytes"),
                      ("contest-standings-600.csv", b"csv bytes")):           # same bytes, ANOTHER contest
        p13 = os.path.join(d13, rel)
        os.makedirs(os.path.dirname(p13), exist_ok=True)
        open(p13, "wb").write(body)
    mem, reads = {}, []
    saved13 = (DC.load, DC.save, DS.read_text, DS.parse, DS.summarize)
    try:
        DC.load = lambda key: (mem.get(key), 1.0)
        DC.save = lambda key, val: mem.__setitem__(key, val)
        DS.read_text = lambda path: (reads.append(os.path.basename(path)),
                                     (open(path, "rb").read().decode(), __import__("hashlib").sha256(
                                         open(path, "rb").read()).hexdigest()))[1]
        DS.parse = lambda text: {"entries": []}
        DS.summarize = lambda parsed, **kw: {"kind": "showdown", "entries": 1, "points": {"first": 1.0}}
        passes13 = [DS.intake(drop_dir=d13, detail_fn=lambda cid: {"name": "c"}, players_fn=lambda dg: [], log=lambda m: None)
                    for _ in range(3)]
    finally:
        DC.load, DC.save, DS.read_text, DS.parse, DS.summarize = saved13
    ck("PCC13 every file a contest is read from is remembered: a zip and the CSV extracted from it (different bytes, "
       "one contest) are each read ONCE -- keyed on the last file alone they re-read each other every pass, for ever "
       "-- and an identical copy under another name ('(1)') is hashed once and then skipped by name, size and mtime; "
       "identical bytes under ANOTHER contest's number are that contest's own file (summarized, never a duplicate)",
       passes13[0] == [500, 500, 600] and passes13[1] == [] and passes13[2] == [] and len(reads) == 4
       and sorted(reads) == sorted(["contest-standings-500.zip", "contest-standings-500 (1).zip",
                                    "contest-standings-500.csv", "contest-standings-600.csv"]), f"{passes13} {reads}")

    # ---- PCC10 the lane is wired and can be switched off --------------------------------------------------
    saved_cfg = W._cfg_value
    try:
        W._cfg_value = lambda key: False if key == "watch" else None
        off = W.watch_main()
    finally:
        W._cfg_value = saved_cfg
    main_src = inspect.getsource(L.main)
    pw_src = open(os.path.join(_ROOT, "pc_worker.py")).read()
    ck("PCC10 pc_loop keeps one `pc_worker.py --watch` running beside the evaluator and the book recorder (started "
       "in main, stopped with the others before an update restarts the loop), the worker dispatches --watch, and "
       '"watch": false in vigil-pc.cfg exits it at once (0; the lane then waits an hour before asking again)',
       "--watch" in inspect.getsource(L._watch_lane) and "_watch_lane" in main_src and "_stop_watch()" in main_src
       and 'if "--watch" in sys.argv[1:]:' in pw_src and off == 0 and "3600 if rc == 0" in inspect.getsource(L._watch_lane),
       str(off))
    # every lane pc_loop spawns (`"pc_worker.py"), "--x"]`) is in the worker's lane tuple, so a lane added later
    # (--ai, 2026-12-08) cannot start printing the notes every time it restarts
    import re as _re
    m11 = _re.search(r"_lane = any\(a in sys\.argv\[1:\] for a in \(([^)]*)\)\)", pw_src)
    lane_flags = set(_re.findall(r'"(--[a-z]+)"', m11.group(1))) if m11 else set()
    spawned = set(_re.findall(r'"pc_worker\.py"\), "(--[a-z]+)"\]', open(os.path.join(_ROOT, "pc_loop.py")).read()))
    ck("PCC11 the vigil-pc.cfg notes print once a cycle, not with every 5-minute boards pass or lane start (the "
       "banners are what the owner reads in that window): every lane pc_loop spawns is in the worker's lane tuple",
       m11 is not None and "if not _lane:" in pw_src and spawned and spawned <= lane_flags
       and {"--boards", "--eval", "--book", "--watch", "--nba", "--ai"} <= lane_flags,
       f"spawned {sorted(spawned)} lane tuple {sorted(lane_flags)}")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
