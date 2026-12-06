"""Guards for the simulation emails (2026-12-06, notify.py; section NT). The owner: "Could you have it send me an email
when a simulation has been ran. Like the mega million, showdown, NBA, and any other simulation we run?"

  NT1  off by default: no "email" block, no "to" or no code sends nothing and calls no transport; the config file is
       read only inside the PC worker (VIGIL_PC_WORKER) and never in a test run (VIGIL_NO_BG), so the suite run in
       the PC's own checkout can never mail anyone
  NT2  each event key is sent once; an NBA date's successful recalculations at most one per NBA_MIN_GAP_S;
       MAX_PER_DAY in all a Mountain-time day (the last one says so; the next day starts again); the events list
       switches types off
  NT3  a failed send is "failed", ledgered NOTIFY-send with its reason kept for --email-test, never raised into the
       build, never marked sent, and the owner's code is never in the ledger or the reason
  NT4  the messages: a classic board names its richest contest, a showdown its contest's own matchup (the board's
       teams are sorted: PIT @ DEN never reads DEN @ PIT), a picked build says so, a rebuild is a new email and a
       retried upload is not; the NBA store is keyed on its inputs and reads the real summary's fields; the time
       format is Windows-safe
  NT5  the PC's landing points all email, AFTER their upload: classic, showdown and picked boards; a queued Build that
       did not land or any crash (never a scheduled slate's routine refusal); NBA recalculations and the night's
       store; the evaluator; the nightly jobs (True shipped, False failed or refused by the quality gate, None a skip
       never mailed); `--email-test` reports "off" without a block
  NT6  never the server, never git: app.py does not import notify, vigil-pc.cfg is gitignored, the example holds
       placeholders only
  NT7  the owner's own opening line (vigil-pc.cfg "message", "{sim}" replaced) opens every FINISHED simulation's
       email, never a failure's; it lives in the private config, the public example's line is generic
  NT8  (Fable's review) bounded failures: a nightly job failing every 10-minute cycle mails once a day, not hourly; a
       failed NBA recalculation mails once per reason a day on its OWN key and never hides the success that follows;
       a state file that cannot be written still dedupes and caps within the process

Self-registered (tests/guards_auto_*.py); also runs alone:

    python3 tests/guards_auto_notify.py      # exits 1 on any failed check
"""
import json
import os
import re
import subprocess
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

CODE = "abcd efgh ijkl mnop"
CFG = {"to": "owner@example.com", "app_pass": CODE}


def run(ck):
    import notify as N
    tmp = tempfile.mkdtemp(prefix="notify_guard_")
    sp = os.path.join(tmp, "state.json")
    sent = []

    def tr(c, subject, body):
        sent.append((subject, body))

    # ---- NT1 ------------------------------------------------------------------------------------------------------
    off = [N.send("tourney", "k", "s", ["x"], cfg=c, transport=tr, state_path=sp)
           for c in ({}, {"to": "a@b.c"}, {"app_pass": "p"}, "not a dict")]
    with open(os.path.join(tmp, "vigil-pc.cfg"), "w") as fh:
        json.dump({"email": CFG}, fh)
    saved_here = N._HERE
    saved_env = {k: os.environ.get(k) for k in ("VIGIL_PC_WORKER", "VIGIL_NO_BG")}
    N._HERE = tmp
    try:
        os.environ["VIGIL_PC_WORKER"] = "1"
        os.environ["VIGIL_NO_BG"] = "1"
        in_test = N.config()                                  # a test run, even inside the PC worker's environment
        in_test_send = N.send("tourney", "k-test", "s", ["x"], transport=tr, state_path=sp)
        os.environ.pop("VIGIL_NO_BG", None)
        on_pc = N.config()                                    # the PC worker
        os.environ.pop("VIGIL_PC_WORKER", None)
        elsewhere = N.config()                                # neither: the server, a shell
    finally:
        N._HERE = saved_here
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    ck("NT1 emailing is off unless the config has an \"email\" block with a \"to\" and an \"app_pass\"; the file is "
       "read only inside the PC worker (VIGIL_PC_WORKER) and never in a test run (VIGIL_NO_BG) -- the suite run in the "
       "PC's own checkout cannot mail anyone (Fable's review)",
       off == ["off"] * 4 and in_test is None and in_test_send == "off" and not sent and on_pc == CFG
       and elsewhere is None,
       str((off, in_test, in_test_send, on_pc is not None, elsewhere)))

    # ---- NT2 ------------------------------------------------------------------------------------------------------
    t0 = 2000000000.0
    a = N.send("tourney", "board:1", "A", ["one"], cfg=CFG, now=t0, transport=tr, state_path=sp)
    b = N.send("tourney", "board:1", "A", ["one"], cfg=CFG, now=t0 + 60, transport=tr, state_path=sp)
    g1 = N.send("nba", "nba:recalc:d", "N", ["x"], cfg=CFG, now=t0, min_gap_s=N.NBA_MIN_GAP_S, transport=tr,
                state_path=sp)
    g2 = N.send("nba", "nba:recalc:d", "N", ["x"], cfg=CFG, now=t0 + N.NBA_MIN_GAP_S - 1, min_gap_s=N.NBA_MIN_GAP_S,
                transport=tr, state_path=sp)
    g3 = N.send("nba", "nba:recalc:d", "N", ["x"], cfg=CFG, now=t0 + N.NBA_MIN_GAP_S + 1, min_gap_s=N.NBA_MIN_GAP_S,
                transport=tr, state_path=sp)
    ev_off = N.send("nba", "nba:x", "N", ["x"], cfg=dict(CFG, events=["tourney"]), now=t0, transport=tr,
                    state_path=sp)
    first_subject, first_body = sent[0]
    sp2 = os.path.join(tmp, "cap.json")
    n0 = len(sent)
    caps = [N.send("tourney", f"k{i}", "C", ["x"], cfg=CFG, now=t0 + i, transport=tr, state_path=sp2)
            for i in range(N.MAX_PER_DAY + 2)]
    next_day = N.send("tourney", "k-next", "C", ["x"], cfg=CFG, now=t0 + 86400, transport=tr, state_path=sp2)
    ck("NT2 each event key is sent once (a retried upload of the same board never mails twice); an NBA date's "
       "recalculations at most one per 15 minutes; 40 emails a Mountain-time day at most, the 40th saying so, the next "
       "day starting again; the events list switches a type off; every subject starts 'Vigil:' and every body ends "
       "with the site",
       (a, b, g1, g2, g3, ev_off) == ("sent", "dup", "sent", "dup", "sent", "off")
       and first_subject == "Vigil: A" and first_body.startswith("one") and N.SITE in first_body
       and caps.count("sent") == N.MAX_PER_DAY and caps[-2:] == ["capped", "capped"]
       and len(sent) - n0 == N.MAX_PER_DAY + 1 and "daily cap" in sent[n0 + N.MAX_PER_DAY - 1][1]
       and "daily cap" not in sent[n0][1] and next_day == "sent" and "daily cap" not in sent[-1][1],
       str(((a, b, g1, g2, g3, ev_off), caps[-3:], next_day)))

    # ---- NT3 ------------------------------------------------------------------------------------------------------
    import errlog
    notes = []
    saved_note = errlog.note
    errlog.note = lambda *x, **k: notes.append((x, k))

    def refuse(c, subject, body):
        # Gmail's own refusal, as smtplib raises it: it names the account, never the code
        raise OSError("(535, b'5.7.8 Username and credentials not accepted for owner@example.com')")
    fp = os.path.join(tmp, "f.json")
    try:
        f = N.send("tourney", "board:fail", "F", ["x"], cfg=CFG, now=t0, transport=refuse, state_path=fp)
        why = N.LAST_ERROR[0]
        f2 = N.send("tourney", "board:fail", "F", ["x"], cfg=CFG, now=t0 + 1, transport=refuse, state_path=fp)
    finally:
        errlog.note = saved_note
    ledger = json.dumps([[str(v) for v in x] + [str(v) for v in k.values()] for x, k in notes])
    ck("NT3 a send that fails returns 'failed', is ledgered NOTIFY-send, keeps its reason for --email-test (Gmail's "
       "refusal), never raises into the build and never marks the key sent (tried again next time); the owner's code "
       "is in neither the ledger nor the reason",
       (f, f2) == ("failed", "failed") and bool(notes) and notes[0][0][0] == "NOTIFY-send"
       and "5.7.8" in (why or "") and not os.path.exists(fp) and CODE not in ledger
       and CODE.replace(" ", "") not in ledger and CODE not in (why or ""),
       str((f, f2, why, notes[:1])))

    # ---- NT4 ------------------------------------------------------------------------------------------------------
    sent.clear()
    sp4 = os.path.join(tmp, "msg.json")
    kw = dict(cfg=CFG, transport=tr, state_path=sp4)
    classic = {"kind": "classic", "built_ts": t0, "worlds": 160000, "candidates": 30000,
               "contests": [{"name": "NFL $5 Millionaire", "prize_pool": 1500000},
                            {"name": "NFL $100 Millionaire", "prize_pool": 2000000}],
               "slate": {"games": 11}, "requested_by": {"by": "Schedule", "why": "pre-lock rebuild"},
               "mins_before_lock": 42}
    sd = {"kind": "showdown", "built_ts": t0, "worlds": 60000, "lineups_legal": 900000,
          "contest": {"name": "NFL Showdown $1M Sunday Night (HOU @ PIT)", "prize_pool": 1000000},
          "slate": {"teams": ["HOU", "PIT"]}}
    sd_rev = {"kind": "showdown", "built_ts": t0, "worlds": 60000,
              "contest": {"name": "NFL Showdown $1M (PIT @ DEN)", "prize_pool": 1000000},
              "slate": {"teams": ["DEN", "PIT"]}}
    store = {"date": "2026-12-06", "rows": 214, "n_worlds": 50000, "secs": 61.4, "inputs_sig": "abc123"}
    r1 = N.board_ready(classic, 1, secs=2520, **kw)
    r1b = N.board_ready(classic, 1, secs=2520, **kw)                             # a retried upload
    r1c = N.board_ready(dict(classic, built_ts=t0 + 900), 1, secs=2400, **kw)   # a rebuild
    r2 = N.board_ready(sd, 2, secs=1200, **kw)
    r3 = N.board_ready(sd, 2, secs=1200, picked=True, **kw)
    r4 = N.board_ready(sd_rev, 5, secs=1200, **kw)
    s1 = N.nba_store(store, **kw)
    s1b = N.nba_store(dict(store), **kw)
    s2 = N.nba_store(dict(store, inputs_sig="def456"), **kw)
    subj = [x[0] for x in sent]
    bodies = [x[1] for x in sent]
    src = open(os.path.join(_ROOT, "notify.py")).read()
    ck("NT4 the messages: a classic board names its richest contest, a showdown its contest's OWN matchup (the board's "
       "teams are sorted, so PIT @ DEN never reads DEN @ PIT), a picked build says so; a rebuild is a new email and a "
       "retried upload is not; the NBA store reads the real summary (rows, secs) and is keyed on its inputs; the time "
       "format is Windows-safe",
       (r1, r1b, r1c, r2, r3, r4, s1, s1b, s2) == ("sent", "dup", "sent", "sent", "sent", "sent", "sent", "dup", "sent")
       and subj[0] == "Vigil: NFL $100 Millionaire board ready" and "160,000 worlds" in bodies[0]
       and "42 min before lock" in bodies[0] and "Schedule" in bodies[0] and "$2,000,000 pool" in bodies[0]
       and subj[2] == "Vigil: HOU @ PIT showdown board ready"
       and subj[3] == "Vigil: HOU @ PIT showdown board ready (your picks)"
       and subj[4] == "Vigil: PIT @ DEN showdown board ready"
       and "214 players" in bodies[5] and "50,000 worlds" in bodies[5] and "in 61 s" in bodies[5]
       and len(sent) == 7 and not re.search(r"strftime\([^)]*%-", src) and N._mt_time(t0).endswith(" MT"),
       str((r1, r1b, r1c, r2, r3, r4, s1, s1b, s2, subj)))

    # ---- NT8 bounded failures --------------------------------------------------------------------------------------
    sent.clear()
    sp8 = os.path.join(tmp, "fail.json")
    kw8 = dict(cfg=CFG, transport=tr, state_path=sp8)
    t8 = t0 - 13.5 * 3600            # 08:03 MT: five hours of cycles stay inside one Mountain-time day
    cycles = [N.nightly([("nba_season", False)], now=t8 + 600 * i, **kw8) for i in range(30)]     # five hours
    shipped = N.nightly([("nfl_deep", True)], now=t8, **kw8)
    tomorrow = N.nightly([("nba_season", False)], now=t8 + 86400, **kw8)
    nf = [N.nba_recalc("2026-12-06", 0, 0, False, why="no Matchups board yet", now=t8 + 300 * i, **kw8)
          for i in range(4)]
    ns = N.nba_recalc("2026-12-06", 210, 40, True, now=t8 + 1000, **kw8)   # 100 s after the last failed look
    subj8 = [x[0] for x in sent]
    # a state file that cannot be written (its folder is a file): the process's own record still dedupes and caps
    blocked = os.path.join(tmp, "not-a-dir")
    open(blocked, "w").close()
    spx = os.path.join(blocked, "state.json")
    import errlog
    saved_note, xnotes = errlog.note, []
    errlog.note = lambda *x, **k: xnotes.append(x[0])
    try:
        unw = [N.nightly([("nba_season", False)], now=t8 + 600 * i, cfg=CFG, transport=tr, state_path=spx)
               for i in range(6)]
        unw_cap = [N.send("tourney", f"u{i}", "U", ["x"], cfg=CFG, now=t8 + i, transport=tr, state_path=spx)
                   for i in range(N.MAX_PER_DAY + 1)]
        # a file that holds TODAY's state but then stops taking writes (a lock that never clears): the process's own
        # larger count still caps
        spl = os.path.join(tmp, "locked.json")
        with open(spl, "w") as fh:
            json.dump({"sent": {}, "day": N._mt_day(t8), "count": 0}, fh)
        saved_replace = N.os.replace

        def locked(*a, **k):
            raise PermissionError("the file is open in another process")
        N.os.replace = locked
        try:
            lock_cap = [N.send("tourney", f"l{i}", "L", ["x"], cfg=CFG, now=t8 + i, transport=tr, state_path=spl)
                        for i in range(N.MAX_PER_DAY + 1)]
        finally:
            N.os.replace = saved_replace
    finally:
        errlog.note = saved_note
    ck("NT8 bounded failures (Fable's review): a nightly job failing every 10-minute cycle for five hours mails ONCE "
       "that day (an hourly key mailed it up to 24 times) and again the next day; the jobs that shipped mail apart; a "
       "failed NBA recalculation, asked again every 5 minutes, mails once per reason a day on its own key, and the "
       "success that follows still mails; a state file that cannot be written (an unwritable pc-simcache) still dedupes "
       "and caps within the process, ledgered NOTIFY-state (it mailed every 10 minutes)",
       unw == ["sent"] + ["dup"] * 5 and unw_cap.count("sent") == N.MAX_PER_DAY - 1 and unw_cap[-1] == "capped"
       and "NOTIFY-state" in xnotes and not os.path.exists(spx)
       and lock_cap.count("sent") == N.MAX_PER_DAY and lock_cap[-1] == "capped"
       and json.load(open(spl))["count"] == 0 and not [f for f in os.listdir(tmp) if ".tmp-" in f]
       and cycles.count("sent") == 1 and set(cycles[1:]) == {"dup"} and shipped == "sent" and tomorrow == "sent"
       and nf == ["sent", "dup", "dup", "dup"] and ns == "sent"
       and subj8.count("Vigil: Nightly simulation nba_season failed") == 2
       and "Vigil: Nightly simulations done (1 ran)" in subj8
       and "Vigil: NBA DFS projections recalculated for 2026-12-06" in subj8,
       str((cycles[:3], shipped, tomorrow, nf, ns, subj8, unw, unw_cap[-3:], lock_cap[-3:], xnotes[:2])))

    # ---- NT7 the owner's own opening line ------------------------------------------------------------------------
    sent.clear()
    sp7 = os.path.join(tmp, "open.json")
    mine = dict(CFG, message="Hey {sim} -- {no format here} done.")
    kw7 = dict(cfg=mine, transport=tr, state_path=sp7)
    o = [N.board_ready(classic, 11, secs=60, **kw7),
         N.board_ready(sd, 12, secs=60, **kw7),
         N.nba_store(store, **kw7),
         N.nba_recalc("2026-12-06", 40, 30, True, **kw7),
         N.eval_ready("r1", 13, 2, **kw7),
         N.nightly([("nfl_deep", True)], **kw7),
         N.build_failed(14, "the build failed (X)", None, **kw7),
         N.nba_recalc("2026-12-07", 40, 30, False, why="no board", **kw7),
         N.eval_ready("r2", 15, 0, error="no artifact", **kw7)]
    plain = N.board_ready(classic, 16, secs=60, cfg=CFG, transport=tr, state_path=sp7)
    firsts = [b.split("\n", 1)[0] for _s, b in sent]
    ex7 = json.load(open(os.path.join(_ROOT, "vigil-pc.cfg.example"))).get("email") or {}
    ck("NT7 the owner's own opening line (vigil-pc.cfg \"message\", private: the repository is public) opens every "
       "FINISHED simulation's email with {sim} replaced by what finished -- the contest, the showdown, the NBA slate, "
       "the evaluation, the nightly sims -- by a plain replace (a brace in his wording breaks nothing); a failure email "
       "never uses it; without one the body is unchanged; the public example's line is generic",
       o == ["sent"] * 9 and plain == "sent"
       and firsts[:6] == ["Hey NFL $100 Millionaire -- {no format here} done.",
                          "Hey HOU @ PIT showdown -- {no format here} done.",
                          "Hey NBA DFS slate on 2026-12-06 -- {no format here} done.",
                          "Hey NBA DFS slate on 2026-12-06 -- {no format here} done.",
                          "Hey lineup evaluation on draft group 13 -- {no format here} done.",
                          "Hey nightly season sims (nfl_deep) -- {no format here} done."]
       and not any(x.startswith("Hey") for x in firsts[6:9])
       and firsts[9] == "NFL $100 Millionaire board ready."
       and ex7.get("message") == "Your PC finished a simulation for the {sim}.",
       str((o, plain, firsts)))

    # ---- NT5 the PC's landing points ------------------------------------------------------------------------------
    import pc_worker as PW
    pcw = open(os.path.join(_ROOT, "pc_worker.py")).read()
    hooks = {"picked": "_notify(lambda N: N.board_ready(art, dg, secs=time.time() - t0, picked=True))",
             "nba store": '_add("nba-dfs-proj", lambda: _nba_store_notify(',
             "eval": "_notify(lambda N: N.eval_ready(rid, dg,",
             "nightly": "_notify(lambda N: N.nightly(ran))"}
    missing = [k for k, v in hooks.items() if v not in pcw]
    # classic and showdown each: the email AFTER the board shipped
    after_ship = [m.start() for m in re.finditer(re.escape("_notify(lambda N: N.board_ready(art, dg"), pcw)]
    ship_first = all(pcw.rfind("_ship_boards(", 0, i) > pcw.rfind("\ndef ", 0, i) for i in after_ship)
    deep = pcw[pcw.index("def _task_deep("):pcw.index("_SD_MIN_POOL = ")]
    tri = (deep.count("return True") >= 4 and deep.count("return False") >= 3
           and "return True if done else None" in deep and "return bool(" not in deep
           and "if got is not None:" in deep and "ran.append((key, bool(got)))" in deep
           and "ran.append((key, False))" in deep)
    order = []
    saved = (PW._api, N.build_failed)
    PW._api = lambda *a, **k: order.append("post") or {}
    N.build_failed = lambda dg, why, req=None, kind="classic", **k: order.append(("mail", dg)) or "sent"
    try:
        PW._report_attempt("u", "t", 7, None, "nothing to build (no $1M contest)")
        PW._report_attempt("u", "t", 8, {"ts": 3}, "DraftKings no longer lists this slate")
        PW._report_attempt("u", "t", 9, None, "the build failed (RuntimeError: x)")
    finally:
        PW._api, N.build_failed = saved
    # the NBA lane: the upload first, then the email; a raising notifier never stops it
    lane = []
    saved_rc = N.nba_recalc

    def bad_recalc(*a, **k):
        lane.append("mail")
        raise RuntimeError("smtp down")
    N.nba_recalc = bad_recalc
    try:
        req = {"date": "2026-12-06", "sig": "s1", "req_ts": 1, "payload": {"pool": [1, 2, 3]}}
        got_lane = PW.nba_step("u", "t", {}, set(), api=lambda path: {"requests": [req]},
                               run=lambda d, r: {"players": [1]}, upload=lambda url, tok, d: lane.append("upload"))
        lane_ok = got_lane == ["2026-12-06"]
    except Exception as e:
        lane_ok = f"{type(e).__name__}: {e}"
    finally:
        N.nba_recalc = saved_rc
    stored = []
    saved_store = N.nba_store
    N.nba_store = lambda res, **k: stored.append(res) or "sent"
    try:
        PW._nba_store_notify({"skipped": "the store is current with the board"})
        PW._nba_store_notify(None)
        PW._nba_store_notify(dict(store))
        held = list(PW._NBA_STORE_DONE)             # kept for the mail after the sync, not mailed from the builder
        before_sync = list(stored)
        PW._mail_nba_stores()
    finally:
        N.nba_store = saved_store
    # the night's NBA store: mailed only after the boards sync that uploads it (Fable's review: from the builder it
    # said "ready" for a store the server did not have, and an SMTP stall held every board's upload)
    import boardshare
    bm = []
    saved_bm = (PW._config, PW._fetch_params, PW._task_dk_relay, PW._task_boards, PW._sync_boards, N.nba_store,
                boardshare.held_claims)
    PW._config = lambda: ("u", "t")
    PW._fetch_params = PW._task_dk_relay = lambda *a, **k: None
    PW._task_boards = lambda: (PW._nba_store_notify(dict(store)), PW._nba_store_notify({"skipped": "current"}),
                               bm.append("built"))
    PW._sync_boards = lambda url, tok: bm.append("sync")
    N.nba_store = lambda res, **k: bm.append(("mail", res.get("inputs_sig"))) or "sent"
    boardshare.held_claims = lambda: set()
    try:
        PW.boards_main()
    finally:
        (PW._config, PW._fetch_params, PW._task_dk_relay, PW._task_boards, PW._sync_boards, N.nba_store,
         boardshare.held_claims) = saved_bm
    out = subprocess.run([sys.executable, "-c", "import notify, pc_worker\nnotify.config = lambda cfg=None: None\n"
                          "import sys; sys.exit(pc_worker.email_test())"], cwd=_ROOT, capture_output=True, text=True,
                         timeout=120, env=dict(os.environ, VIGIL_NO_BG="1"))
    ck("NT5 every landing point on the PC emails, after its upload: the classic and showdown boards, the picked board, "
       "the evaluator, the night's NBA store (a skipped build mails nothing) and the nightly jobs (True shipped, False "
       "failed or refused by the quality gate, None a skip never mailed); a queued Build that did not land and any "
       "crash email after the report reached the server, a scheduled slate's routine refusal does not; the NBA lane "
       "uploads before it emails and a raising notifier never stops it; `--email-test` says it is off without a block",
       not missing and len(after_ship) == 3 and ship_first and tri
       and order == ["post", "post", ("mail", 8), "post", ("mail", 9)]
       and lane == ["upload", "mail"] and lane_ok is True and held == [store] and before_sync == [] and stored == [store]
       and not PW._NBA_STORE_DONE
       and bm == ["built", "sync", ("mail", "abc123")]
       and out.returncode == 1 and "email: off" in out.stdout and '"--email-test" in sys.argv[1:]' in pcw,
       str((missing, len(after_ship), ship_first, tri, order, lane, lane_ok, len(stored), bm, out.returncode,
            out.stdout[-200:], out.stderr[-300:])))

    # ---- NT6 never the server, never git ---------------------------------------------------------------------------
    app = open(os.path.join(_ROOT, "app.py")).read()
    ign = subprocess.run(["git", "check-ignore", "-q", "vigil-pc.cfg"], cwd=_ROOT).returncode == 0
    ex = json.load(open(os.path.join(_ROOT, "vigil-pc.cfg.example"))).get("email") or {}
    ck("NT6 the server never sends (app.py does not import notify; it has no vigil-pc.cfg) and nothing private is in "
       "git: vigil-pc.cfg stays ignored, the example's address and code are placeholders",
       "import notify" not in app and "__import__(\"notify\")" not in app and ign
       and ex.get("to", "").startswith("YOUR-") and ex.get("app_pass", "").startswith("PASTE-"),
       str((ign, ex)))
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
