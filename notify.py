"""Email the owner when a simulation lands (2026-12-06; the owner: "Could you have it send me an email when a
simulation has been ran. Like the mega million, showdown, NBA, and any other simulation we run?").

FROM THE PC ONLY. Every simulation now runs there -- the tournament boards (the Millionaire's classic board, the
showdowns, the picked builds), NBA DFS's 50,000 worlds and the injury recalculations, the lineup evaluator, the
nightly deep jobs -- and the PC knows the moment one lands. It sends through the owner's OWN Gmail (SMTP, STARTTLS on
587, signed in with a Google app-specific sign-in code made under Google Account > Security > 2-Step Verification)
set in vigil-pc.cfg, which is gitignored: no third-party service, no address or code in git, and the server (no
vigil-pc.cfg; app.py never imports this) never sends anything. The config file is read only inside the PC worker
(VIGIL_PC_WORKER set by pc_worker's __main__) and never in a test run (VIGIL_NO_BG), so running the guard suite in the
PC's own checkout can never mail anyone.

    "email": {"to": "you@gmail.com",
              "app_pass": "the 16-character code Google shows once",
              "from": optional, the Gmail ACCOUNT address (default "to"; not "Name <addr>", not an alias),
              "smtp": optional ("smtp.gmail.com:587" -- STARTTLS only; port 465 is not supported),
              "events": optional, default every one: ["tourney", "failed", "nba", "eval", "nightly"],
              "swap": optional, false switches the late-swap answers off (a list of events written before they
                      existed, 2026-12-23, never does),
              "message": optional, the owner's own opening line for every FINISHED simulation, "{sim}" replaced
                         by what finished (the contest's name, "HOU @ PIT showdown", "NBA DFS slate on 2026-12-06")}

The opening line lives in vigil-pc.cfg, not here, on purpose (the owner, 2026-12-06, asked for his own wording, with
his name in it): this repository is public, the config file is not. A failure email never uses it.

No block, no "to" or no code: nothing is sent and nothing is logged (off is the default). A send that fails is
ledgered NOTIFY-send (its reason kept in LAST_ERROR for --email-test) and NEVER raises into a build. Bounded so a loop
can never flood the inbox (Fable's review, 2026-12-06):
  - each event KEY is sent once (a board's key is its draft group AND its build time, so a rebuild is a new email,
    and the same board is never mailed twice by a retried upload); a FAILURE's key is its thing and reason for the
    Mountain-time day -- a nightly job that raises every 10-minute cycle mails once a day, not hourly;
  - a key with `min_gap_s` (an NBA night's SUCCESSFUL recalculations: one email a date per NBA_MIN_GAP_S) is sent
    again only after that gap; a failed recalculation has its own key, so it never hides the next success;
  - MAX_PER_DAY emails in all a Mountain-time day; the one that reaches the cap says so. Late-swap answers
    ("swap", 2026-12-23) have SWAP_EXTRA more: a busy night's simulations must not eat the ones that cannot wait.
The state file is shared by the PC's processes (the cycle, the boards pass, the NBA and evaluator lanes): it is read
again and merged just before every write, and a write that Windows refuses is retried once and its temp file removed.
`python3 pc_worker.py --email-test` sends one test email and prints what happened (and why, when it fails).
"""
import json
import os
import re
import time

import errlog

SITE = "https://vigil-vdoh.onrender.com"
EVENTS = ("tourney", "failed", "nba", "eval", "nightly", "swap")
MAX_PER_DAY = 40                # a busy Sunday: ~6 boards, a few NBA nights' recalcs, nightly digests -- well under
SWAP_EXTRA = 20                 # late-swap answers past the cap: only when there is something to change
NBA_MIN_GAP_S = 15 * 60         # an NBA night's recalculations: at most one email a date this often
KEEP_KEYS_S = 8 * 86400         # sent keys remembered this long (a board's key never repeats after it)
SMTP_TIMEOUT_S = 20
LAST_ERROR = [None]             # the last send's failure ("Type: message"), for --email-test; never holds the code
# The state this process recorded itself: when the state file cannot be written (pc-simcache unwritable, a lock that
# never clears) dedupe and the cap still hold for this process -- without it a nightly job raising every cycle
# mailed every 10 minutes (Fable's review). Kept per state file and merged into every read of it.
_MEM = {}


def _mem(path):
    return _MEM.setdefault(os.path.abspath(path), {"sent": {}, "day": None, "count": 0})


_HERE = os.path.dirname(os.path.abspath(__file__))
# A showdown contest's own matchup, "(HOU @ PIT)": the board's slate["teams"] is SORTED, so joining it would read
# PIT @ DEN as "DEN @ PIT" (Fable's review)
_MATCHUP = re.compile(r"\(([A-Z]{2,4}) (?:@|vs\.?) ([A-Z]{2,4})\)")


def config(cfg=None):
    """The "email" block, or None when emailing is off (no block, no "to", no code). With no `cfg` given it is read
    from vigil-pc.cfg -- only inside the PC worker, never in a test run."""
    if cfg is None:
        if os.environ.get("VIGIL_PC_WORKER") != "1" or os.environ.get("VIGIL_NO_BG"):
            return None
        try:
            with open(os.path.join(_HERE, "vigil-pc.cfg")) as fh:
                cfg = (json.load(fh) or {}).get("email")
        except (OSError, ValueError, AttributeError):
            return None
    if not isinstance(cfg, dict) or not cfg.get("to") or not cfg.get("app_pass"):
        return None
    return cfg


def wants(event, cfg=None):
    """Whether this event type is switched on (every one, unless "events" lists the ones wanted; the late-swap
    answers have a switch of their own)."""
    c = config(cfg)
    if c is None:
        return False
    if event == "swap":
        return c.get("swap") is not False
    ev = c.get("events")
    return event in EVENTS and (ev is None or event in ev)


def _state_path():
    base = os.environ.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache")
    return os.path.join(base, "notify_state.json")


def _load_state(path):
    """The state file merged with what this process recorded itself (`_MEM`): the later send time of each key, the
    larger count of the day."""
    mem = _mem(path)
    try:
        with open(path) as fh:
            st = json.load(fh)
        st = st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        st = {}
    sent = dict(st.get("sent") or {})
    for k, v in mem["sent"].items():
        sent[k] = max(float(sent.get(k) or 0), v)
    day, count = st.get("day"), int(st.get("count") or 0)
    if mem["day"] is not None and (day is None or mem["day"] > day):
        day, count = mem["day"], mem["count"]
    elif mem["day"] == day:
        count = max(count, mem["count"])
    return {"sent": sent, "day": day, "count": count}


def _record(path, key, now, day):
    """Mark `key` sent and count it: re-read the file first and merge (another PC process may have written since this
    one read it), write a temp file, replace -- retried once when Windows refuses (another process has the file open)
    -- and the temp file removed if it could not land."""
    st = _load_state(path)
    sent = {k: v for k, v in (st.get("sent") or {}).items() if now - float(v or 0) < KEEP_KEYS_S}
    sent[key] = now
    count = (int(st.get("count") or 0) if st.get("day") == day else 0) + 1
    mem = _mem(path)
    mem["sent"] = {k: v for k, v in mem["sent"].items() if now - v < KEEP_KEYS_S}
    mem["sent"][key] = float(now)
    mem["day"], mem["count"] = day, count
    tmp = f"{path}.tmp-{os.getpid()}"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w") as fh:
            json.dump({"sent": sent, "day": day, "count": count}, fh)
        for attempt in (0, 1):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt:
                    raise
                time.sleep(0.2)
    except OSError as e:
        errlog.note("NOTIFY-state", e)
        try:
            os.remove(tmp)
        except OSError:
            pass


def _fail_path(path):
    return path + ".failed"


def _note_failed(path, failed):
    """Remember that the last email did not go out (a mark beside the state file), or forget it once one has."""
    try:
        if failed:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(_fail_path(path), "w") as fh:
                fh.write("the last email did not go out")
        elif os.path.exists(_fail_path(path)):
            os.remove(_fail_path(path))
    except OSError as e:
        errlog.note("NOTIFY-state", e)


def state(event="swap", cfg=None, state_path=None):
    """One word for the site, so an email it promises is one that can arrive: "off" (no email block, or this event is
    switched off), "failing" (the last email did not go out), "untested" (none has gone out in KEEP_KEYS_S) or "on"."""
    if not wants(event, cfg):
        return "off"
    path = state_path or _state_path()
    if os.path.exists(_fail_path(path)):
        return "failing"
    return "on" if _load_state(path)["sent"] else "untested"


def _mt_day(now):
    import datetime
    import clock
    return datetime.datetime.fromtimestamp(now, clock.MT).date().isoformat()


def _mt_time(ts):
    import datetime
    import clock
    if not ts:
        return "-"
    dt = datetime.datetime.fromtimestamp(float(ts), clock.MT)
    # no dash-padded hour flag: Windows' strftime (the PC) refuses it
    return f"{dt.strftime('%a')} {int(dt.strftime('%I'))}:{dt.strftime('%M %p')} MT"


def _smtp_send(c, subject, body):
    """One message through the owner's SMTP server (STARTTLS)."""
    import smtplib
    import ssl
    from email.message import EmailMessage
    host, _, port = str(c.get("smtp") or "smtp.gmail.com:587").partition(":")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = c.get("from") or c["to"]
    msg["To"] = c["to"]
    msg.set_content(body)
    with smtplib.SMTP(host, int(port or 587), timeout=SMTP_TIMEOUT_S) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(c.get("from") or c["to"], str(c["app_pass"]).replace(" ", ""))
        s.send_message(msg)


def opening(c, sim):
    """The owner's own opening line (vigil-pc.cfg "message") with "{sim}" replaced, or None. A plain replace, never
    str.format: a brace in his wording must not break the email."""
    msg = (c or {}).get("message")
    if not isinstance(msg, str) or not msg.strip() or sim is None:
        return None
    return msg.replace("{sim}", str(sim)).strip()


def send(event, key, subject, lines, cfg=None, now=None, min_gap_s=None, transport=None, state_path=None, sim=None):
    """Email one event. Returns what happened: "sent", "off" (emailing off or this event switched off), "dup" (this
    key was sent already, or within min_gap_s), "capped" (MAX_PER_DAY reached) or "failed" (ledgered NOTIFY-send,
    the reason in LAST_ERROR). Never raises. `sim` names what finished, for the owner's opening line (`opening`); a
    failure passes none. `transport(cfg, subject, body)` and `state_path` are for the guards."""
    path = None
    try:
        c = config(cfg)
        if c is None or not wants(event, c):
            return "off"
        now = time.time() if now is None else now
        path = state_path or _state_path()
        st = _load_state(path)
        last = (st.get("sent") or {}).get(key)
        if last is not None and now - float(last) < KEEP_KEYS_S and (min_gap_s is None
                                                                     or now - float(last) < min_gap_s):
            return "dup"
        day = _mt_day(now)
        count = int(st.get("count") or 0) if st.get("day") == day else 0
        if count >= MAX_PER_DAY + (SWAP_EXTRA if event == "swap" else 0):
            return "capped"
        body = "\n".join(str(x) for x in lines if x is not None)
        first = opening(c, sim)
        if first:
            body = f"{first}\n\n{body}"
        if count == MAX_PER_DAY - 1:
            body += (f"\n\n(This is the {MAX_PER_DAY}th email today, the daily cap: only late-swap answers are sent "
                     "until midnight Mountain time. The site still has everything.)")
        body += f"\n\n{SITE}\n-- Vigil, from your PC"
        (transport or _smtp_send)(c, f"Vigil: {subject}", body)
        _record(path, key, now, day)
        _note_failed(path, False)
        LAST_ERROR[0] = None
        return "sent"
    except Exception as e:
        LAST_ERROR[0] = f"{type(e).__name__}: {e}"[:300]
        errlog.note("NOTIFY-send", e, path=str(event))
        if path:
            _note_failed(path, True)
        return "failed"


# ---- the messages ------------------------------------------------------------------------------------------------
def _money(x):
    try:
        return f"${float(x):,.0f}"
    except (TypeError, ValueError):
        return "-"


def _day_key(prefix, now=None):
    return f"{prefix}:{_mt_day(time.time() if now is None else now)}"


def board_ready(art, dg, secs=None, picked=False, **kw):
    """A tournament board landed (classic or showdown, plain or picked): which slate, its contest, how deep, how long,
    who asked, how long before lock."""
    art = art or {}
    kind = art.get("kind") or "board"
    contests = art.get("contests") or ([art["contest"]] if isinstance(art.get("contest"), dict) else [])
    top = max(contests, key=lambda c: float(c.get("prize_pool") or 0), default={}) if contests else {}
    slate = art.get("slate") or {}
    if kind == "showdown":
        m = _MATCHUP.search(str(top.get("name") or ""))
        what = f"{m.group(1)} @ {m.group(2)}" if m else (" vs ".join(slate.get("teams") or []) or f"draft group {dg}")
        title = f"{what} showdown board ready"
    else:
        games = slate.get("games")
        title = f"{'Classic ' + str(games) + '-game' if games else 'Classic'} board ready"
        if top.get("name"):
            title = f"{top['name']} board ready"
    if picked:
        title = title.replace(" board ready", " board ready (your picks)")
    sim = title.replace(" board ready", "")
    req = art.get("requested_by") or {}
    mbl = art.get("mins_before_lock")
    lines = [title + ".", "",
             f"Contest: {top.get('name') or '-'} ({_money(top.get('prize_pool'))} pool)" if top else None,
             f"Simulated: {int(art.get('worlds') or art.get('sims') or 0):,} worlds"
             + (f", {int(art['candidates']):,} candidate lineups" if art.get("candidates") else "")
             + (f", {int(art['lineups_legal']):,} legal lineups" if art.get("lineups_legal") else ""),
             f"Built in {secs / 60:.0f} min, finished {_mt_time(art.get('built_ts'))}" if secs else
             f"Finished {_mt_time(art.get('built_ts'))}",
             f"{mbl} min before lock" if isinstance(mbl, (int, float)) else None,
             f"Requested by: {req.get('by')} ({req.get('why')})" if req.get("by") else None,
             "", "Open the NFL page, DFS view, to see it."]
    return send("tourney", f"board:{art.get('kind')}:{dg}:{'pick' if picked else 'plain'}:{art.get('built_ts')}",
                title, lines, sim=sim, **kw)


def build_failed(dg, why, req=None, kind="classic", now=None, **kw):
    """A build the owner queued did not land, or any build raised. Once per (slate, request, reason) a day."""
    req_ts = int((req or {}).get("ts") or 0)
    who = "Your Build" if req else "The scheduled build"
    title = f"{kind} board for draft group {dg} did not build"
    return send("failed", _day_key(f"failed:{kind}:{dg}:{req_ts}:{str(why)[:80]}", now), title,
                [f"{who} for draft group {dg} ({kind}) did not land.", "", f"Why: {why}", "",
                 "The PC tries again on its next cycle where it can; the slate's card on the site says the same."],
                now=now, **kw)


def nba_recalc(date, n_players, secs, ok, why=None, now=None, **kw):
    """An NBA DFS injury recalculation finished on the PC (50,000 worlds). A success: one email a date per
    NBA_MIN_GAP_S. A failure: its OWN key, once per (date, reason) a day -- the server asks a failed one again every
    5 minutes, and on the success key it mailed 4 times an hour and hid the success that followed."""
    if ok:
        return send("nba", f"nba:recalc:{date}", f"NBA DFS projections recalculated for {date}",
                    [f"The injury watch saw a change and your PC re-simulated the night ({n_players} players, 50,000 "
                     f"worlds) in {secs:.0f} s.", "", "Open the NBA page, DFS view, and rebuild to use it."],
                    min_gap_s=NBA_MIN_GAP_S, sim=f"NBA DFS slate on {date}", now=now, **kw)
    return send("nba", _day_key(f"nba:recalc-failed:{date}:{str(why)[:80]}", now),
                f"NBA DFS recalculation for {date} failed",
                [f"The PC could not recalculate: {why}", "", "The site keeps the last good one."], now=now, **kw)


def nba_store(res, **kw):
    """The night's NBA DFS projection store was simulated (the boards pass; nba_dfs_proj.precompute's summary:
    date, rows, n_worlds, secs, inputs_sig). Keyed on the inputs, so a rebuild on new inputs is a new email."""
    res = res or {}
    date = res.get("date") or "today"
    n = res.get("n_worlds") or 50000
    return send("nba", f"nba:store:{date}:{res.get('inputs_sig') or ''}",
                f"NBA DFS projections ready for {date}",
                [f"Your PC simulated the night's NBA slate: {int(n):,} worlds"
                 + (f", {int(res['rows'])} players" if isinstance(res.get("rows"), int) else "")
                 + (f", in {float(res['secs']):.0f} s" if isinstance(res.get("secs"), (int, float)) else "") + ".",
                 "", "Open the NBA page, DFS view, to build lineups from it."], sim=f"NBA DFS slate on {date}", **kw)


def eval_ready(rid, dg, n_lineups, error=None, **kw):
    """The lineup evaluator answered a request."""
    title = (f"Lineup evaluation ready (draft group {dg})" if not error
             else f"Lineup evaluation for draft group {dg} failed")
    return send("eval" if not error else "failed", f"eval:{rid}", title,
                [f"{n_lineups} lineup(s) scored against the slate's final simulated worlds." if not error
                 else f"Why: {error}", "", "Open the NFL page, DFS view, Evaluate your own lineup."],
                sim=(None if error else f"lineup evaluation on draft group {dg}"), **kw)


def nightly(jobs, now=None, **kw):
    """The nightly deep jobs one cycle ran: (job, True) shipped, (job, False) failed or refused by its quality gate.
    The jobs that shipped: one email per set a Mountain-time day. A failure: once per job a day -- a job that raises
    saves nothing, so it is due again every 10-minute cycle, and an hourly key mailed it up to 24 times a day."""
    jobs = [j for j in jobs or [] if j]
    ok = [j for j, good in jobs if good]
    bad = [j for j, good in jobs if not good]
    out = "off"
    if ok:
        out = send("nightly", _day_key(f"nightly:{','.join(sorted(ok))}", now),
                   f"Nightly simulations done ({len(ok)} ran)",
                   ["Ran: " + ", ".join(ok), "", "Season odds, deep engines and the Matchups data refresh from these."],
                   sim=f"nightly season sims ({', '.join(ok)})", now=now, **kw)
    for j in bad:
        got = send("failed", _day_key(f"nightly-failed:{j}", now), f"Nightly simulation {j} failed",
                   [f"The nightly {j} run failed or its quality gate refused it; the server keeps its last good copy.",
                    "", "The PC's console shows why; it tries again next cycle."], now=now, **kw)
        out = got if out in ("off", "dup") else out
    return out


def _swap_steps(look, v, at):
    link = f"{SITE}/#{look['sport']}/dfs/{v['id']}"
    if not v["lineup"]:
        return ["", f"You have until {at}: DraftKings locks each player when his own game starts, and that is when his game starts.",
                "Open your lineup here. Vigil never touches your DraftKings entry:", link]
    return ["", "The new lineup is on Vigil, not in this email. Open it here:", link,
            "1. Tap Use it, then Save change. Vigil then watches the lineup you really have.",
            "2. Make the same change in your DraftKings entry. Vigil never touches the entry.", "",
            f"You have until {at}: DraftKings locks each player when his own game starts, and nobody in this change starts before then."]


def swap_found(look, v, **kw):
    """Vigil ran Late swap on a saved lineup by itself and there is a reason to change it (swap_watch's verdict `v` on
    the look it was made for). The time to do it by is the first start among the men the change touches (`by_ts`,
    swap_watch._by). The same answer is sent once; one about a man who is out, once for each start time of the slate
    (`next_ts`: with two starts closer than the lead, the later one's look runs while the earlier is still ahead).

    It never says who goes in or comes out, only what the change is worth (2026-12-25, the owner: "Remove the players from
    the email so I don't do it again. But still tell me the point gain"). The emailed lineup had been
    entered on DraftKings and never saved here, so every later look was at a lineup no longer played. A man who is out or in doubt is still
    named: that is the news, and nobody can enter a lineup from it."""
    import hashlib
    nxt = v.get("next_ts") or look["wave_ts"]
    by = v.get("by_ts") or nxt
    sport, at = str(look["sport"]), _mt_time(by)
    gain = v.get("gain")
    size = f"{gain:+.1f} {v['measure']}" if gain is not None else ""
    title = (f"{', '.join(v['out'])} OUT, swap before {at}" if v["out"] else
             f"check {', '.join(v['doubt'])} before {at}" if v["doubt"] else f"better lineup, {size}, before {at}")
    lines = [f"Vigil ran Late swap on the {sport.upper()} lineup you saved {_mt_time(v.get('saved_ts'))}.", ""]
    lines += [f"OUT: {x}" for x in v["out"]]
    lines += [f"In doubt, and you have not confirmed him: {x}. Late swap leaves him out until you do." for x in v["doubt"]]
    if v["lineup"]:
        lines.append(f"Point change: {size}")
    if v.get("note"):
        lines += ["", f"Note: {v['note']}."]
    lines += _swap_steps(look, v, at) + ["", "Projections are not results."]
    sig = hashlib.sha1("|".join(v["out"] + v["doubt"] + [r["name"] for r in v["lineup"]]).encode()).hexdigest()[:12]
    return send("swap", f"swap:{v['id']}:{sig}" + (f":{int(nxt)}" if v["out"] else ""),
                f"{sport.upper()} {title}", lines, **kw)


def swap_unrun(look, v, **kw):
    """Vigil could not run Late swap (no projections, no fresh injury read, the site down): he is told to look himself,
    once a sport and start time. Silence would read as "nothing better"."""
    sport, at = str(look["sport"]), _mt_time(look["wave_ts"])
    return send("swap", f"swap-unrun:{sport}:{int(look['wave_ts'])}", f"{sport.upper()} run Late swap yourself before {at}",
                [f"Vigil could not check your saved lineup for the games at {at}.", f"Why: {v.get('error')}", "",
                 "Open it and tap Late swap:", f"{SITE}/#{sport}/dfs/{v['id']}"], **kw)
