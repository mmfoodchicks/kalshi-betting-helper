"""Vigil PC worker loop — fast update checks, measured sim cadence.

The .bat bootstrap runs this in a restart loop and NEVER changes again (a
batch file that git-pulls itself is a corruption hazard: cmd reads .bat files
by byte offset, so rewriting one mid-run can garble the running copy). All
looping logic lives here, where an update is applied safely: pull, reinstall
deps if they changed, and EXIT — the .bat restarts this file, which is now
the new version.

Three speeds:
  - every CHECK_S (60s): `git fetch` + hash compare. An update pulls,
    reinstalls, exits for restart, and the fresh loop runs a sim cycle
    immediately — so the PC is current within about a minute of a push,
    ready to backfill the server the moment its deploy swaps.
  - every CYCLE_S (600s), or right after an update/restart: run one
    pc_worker.py cycle in a subprocess (fresh import of the fresh code).
  - every BOARDS_S (300s), on a thread of its own: one boards pass
    (pc_worker.py --boards) in a subprocess, beside the cycle, so the boards
    never wait behind a tournament or deep build (see BOARDS_S).
  - and as things come, three lanes kept running beside them: the lineup
    evaluator (--eval), the crypto book recorder (--book) and the watcher
    (--watch: a standings file within ~30 s, a refused DraftKings read within
    ~15 s), and the NBA lane (--nba: the injury watch's recalculations, 50,000
    worlds over several processes, never on the server), Vigil AI (--ai: the site's questions answered by
    the local model), and the remote arena (--arena-lane: arena runs the owner authorizes on the site). Every piece of work prints a banner saying why it ran
    (pcstamp.banner: Code update, Site refresh, Schedule build, File entry...).

The loop WAITS on the worker, so "within about a minute" held only between
cycles: a cycle that rebuilds every board runs for hours, and on 2026-10-16
the PC sat on older code from the morning on, each push landing before the
previous cycle ended. The worker now checks for newer code BETWEEN builds and
exits with UPDATE_WAITING when one is waiting (pc_worker._yield_point); the
loop pulls straight away. A pull that fails is reported through the
heartbeat (the light shows the error) and switches yielding off, so a broken
pull leaves the PC building on old code instead of stopping every cycle.
"""

import os
import subprocess
import sys
import threading
import time

import pcstamp

_HERE = os.path.dirname(os.path.abspath(__file__))
CHECK_S = 60
CYCLE_S = 600
# The boards: a pass of their own every BOARDS_S, in a process of its own,
# beside the main cycle. Inside the cycle they waited behind 13-45 minute
# tournament builds and the deep jobs, the server's copies aged past their
# TTLs, and the server rebuilt them in its web workers (tens to ~175 MB each);
# the server now serves a PC copy up to boardshare.pc_grace(ttl) old (30 min,
# or the board's TTL plus PC_SLACK_S when that is longer).
BOARDS_S = 300
BOARDS_TIMEOUT_S = 1800
UPDATE_WAITING = 3              # pc_worker's exit code when it stopped for newer code
_PULL_ERR = [""]                # the last pull's failure, "" while pulls succeed


# git here runs unattended. If the repository ever needs credentials the PC has
# not stored (the owner is weighing making it private, research/reports/
# standings_privacy.md), git must FAIL rather than open a terminal prompt or Git
# Credential Manager's sign-in window and wait for a person -- an unanswered
# prompt would hang the loop for good. With prompts off, a missing credential is
# an ordinary fetch failure: the loop says so on the light and keeps building on
# the code it has. The timeout covers a stalled network the same way.
_GIT_ENV = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
_GIT_TIMEOUT_S = 300


def _git(*args):
    try:
        r = subprocess.run(["git", *args], cwd=_HERE, capture_output=True, text=True,
                           env={**os.environ, **_GIT_ENV}, timeout=_GIT_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return 1, f"git {args[0] if args else ''} timed out after {_GIT_TIMEOUT_S}s"
    # a failure's reason is on stderr ("Your local changes would be overwritten
    # ..."); the heartbeat carries it to the light
    out = r.stdout if r.returncode == 0 else (r.stderr or r.stdout)
    return r.returncode, (out or "").strip()


def _update_available():
    rc, _ = _git("fetch", "-q")
    if rc != 0:
        print("[vigil-pc] git fetch failed (offline?) - carrying on with current code")
        return False
    _, local = _git("rev-parse", "HEAD")
    rc2, remote = _git("rev-parse", "@{u}")
    return rc2 == 0 and local and remote and local != remote


def _head():
    """(short commit, its subject) of the code checked out here, for the banners; ("?", "") when git cannot say."""
    rc, out = _git("log", "-1", "--format=%h%x09%s")
    if rc != 0 or "\t" not in out:
        return "?", ""
    sha, subj = out.split("\t", 1)
    return sha, subj[:90]


def _apply_update():
    print("[vigil-pc] update found - pulling")
    old, _ = _head()
    rc, out = _git("pull", "--ff-only")
    print(out or "(pulled)")
    if rc != 0:
        _PULL_ERR[0] = (out or "pull failed").splitlines()[0][:200]
        print("[vigil-pc] pull failed - will retry next check; building on the current code meanwhile")
        return False
    _PULL_ERR[0] = ""
    new, subj = _head()
    pcstamp.banner("update", [f"{old} -> {new}: {subj}", "restarting on the new code"])
    # requirements-pc.txt is the PC-only extras (numpy for the DFS
    # tournament); the server's requirements.txt stays lean on purpose.
    for fn in ("requirements.txt", "requirements-pc.txt"):
        req = os.path.join(_HERE, fn)
        if os.path.exists(req):
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", req],
                           cwd=_HERE)
    return True


def _run_cycle():
    """One worker cycle; its exit code (UPDATE_WAITING when it stopped early)."""
    print(f"[vigil-pc] cycle starting ({time.strftime('%H:%M:%S')})")
    env = dict(os.environ, VIGIL_PC_YIELD="0" if _PULL_ERR[0] else "1")
    return subprocess.run([sys.executable, os.path.join(_HERE, "pc_worker.py")],
                          cwd=_HERE, env=env).returncode


def _task_header():
    """What the worker is doing now (its pc_task.json), as "label, N min in"."""
    try:
        import json
        d = os.environ.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache")
        with open(os.path.join(d, "pc_task.json")) as fh:
            t = json.load(fh)
        return f"{t.get('task')}, {max(0, (time.time() - float(t.get('since') or 0)) / 60):.0f} min in"
    except (OSError, ValueError, TypeError):
        return ""


def _diag_headers():
    """The heartbeat's two diagnostics (2026-12-17, handoff 10.3): the free and total disk, in GB, of the drive the
    PC's stores live on (pc-simcache: worlds cache, checkpoints, captures), and the cycle jobs failing now with how
    many runs in a row (pc_worker._job_result's file; label and count only, never the failure's text). Either is
    left out when it cannot be read; the server keeps what it had."""
    out = {}
    d = os.environ.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache")
    try:
        import shutil
        du = shutil.disk_usage(d if os.path.isdir(d) else _HERE)
        out["X-PC-Disk"] = f"{du.free / 1e9:.1f}/{du.total / 1e9:.1f}"
    except OSError as e:
        print(f"[vigil-pc] disk not read ({type(e).__name__})")
    try:
        import json
        with open(os.path.join(d, "pc_jobs.json")) as fh:
            jobs = json.load(fh)
        bad = sorted(((str(k), int(v.get("fails") or 0)) for k, v in (jobs or {}).items()
                      if isinstance(v, dict) and int(v.get("fails") or 0) > 0), key=lambda kv: -kv[1])
        clean = lambda t: "".join(c for c in t if c not in ";=").encode("ascii", "replace").decode()[:40]
        # whole entries only, worst first (Fable: a cut inside an entry made the server drop the list, or read
        # "=12" as "=1")
        sent = ""
        for k, n in bad:
            ent = f"{clean(k)}={n}"
            if len(sent) + len(ent) + 1 > 300:
                break
            sent = f"{sent};{ent}" if sent else ent
        out["X-PC-Fails"] = sent
    except FileNotFoundError:
        out["X-PC-Fails"] = ""                    # no cycle has run on this checkout yet: nothing failing
    except (OSError, ValueError, TypeError, AttributeError) as e:
        print(f"[vigil-pc] job record not read ({type(e).__name__})")
    return out


def _ping_server():
    """60-second heartbeat that feeds the app's PC status light. Best-effort:
    a failed ping IS the red light doing its job, never a reason to disturb
    the loop. Sent from here rather than pc_worker because a long deep-sim
    cycle can keep the worker away from the API for an hour -- and from a
    thread of its own (_heartbeat), because this loop WAITS on the worker:
    the first 60,000-world tournament build ran 1,241s (2026-09-09) with no
    ping in between, and the light sat red while the PC was at full tilt."""
    try:
        import json
        import urllib.request
        cfg = {}
        path = os.path.join(_HERE, "vigil-pc.cfg")
        if os.path.exists(path):
            with open(path) as fh:
                cfg = json.load(fh)
        url = (os.environ.get("VIGIL_APP_URL")
               or cfg.get("app_url") or "").rstrip("/")
        tok = os.environ.get("SIM_TOKEN") or cfg.get("sim_token") or ""
        if not url or not tok:
            return
        _, commit = _git("rev-parse", "HEAD")
        ascii_ = lambda v: (v or "").encode("ascii", "replace").decode()[:200]
        req = urllib.request.Request(
            url + "/api/pc/ping",
            headers={"X-Sim-Token": tok, "X-PC-Commit": commit or "",
                     "X-PC-Task": ascii_(_task_header()), "X-PC-Pull": ascii_(_PULL_ERR[0]),
                     **_diag_headers(), "User-Agent": "vigil-pc-loop"})
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:
        # Same volume as the offline fetch note above; the light is already red.
        print(f"[vigil-pc] ping failed ({type(e).__name__}) - light goes red")


def _heartbeat():
    """The ping every CHECK_S seconds, on a daemon thread, so a worker cycle
    of any length cannot silence it. Daemon: the loop's exit-to-restart
    after an update must not wait on it."""
    while True:
        time.sleep(CHECK_S)
        _ping_server()


_BOARDS_PROC = [None]           # the boards pass in flight, so an update can stop it


def _boards_pass():
    """One `pc_worker.py --boards` run; its exit code, or None when it was killed
    for running past BOARDS_TIMEOUT_S or could not start."""
    try:
        p = subprocess.Popen([sys.executable, os.path.join(_HERE, "pc_worker.py"), "--boards"], cwd=_HERE)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"[vigil-pc] boards pass could not run ({type(e).__name__}: {e})")
        return None
    _BOARDS_PROC[0] = p
    try:
        return p.wait(timeout=BOARDS_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        print(f"[vigil-pc] boards pass ran past {BOARDS_TIMEOUT_S // 60} min - stopped; the next one starts fresh")
        return None
    finally:
        _BOARDS_PROC[0] = None


def _stop_boards():
    """Stop a boards pass still running (an update restarts the loop on new code;
    left alone, the old pass ran on beside the new one for up to half an hour)."""
    p = _BOARDS_PROC[0]
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill()


_EVAL_PROC = [None]             # the lineup evaluator's poller (pc_worker.py --eval)


def _eval_loop():
    """Keep one `pc_worker.py --eval` poller running (it answers the tab's
    lineup evaluations within ~15 s, independent of the cycle and the boards
    pass); restarted if it exits, stopped by an update (_stop_eval)."""
    while True:
        try:
            p = subprocess.Popen([sys.executable, os.path.join(_HERE, "pc_worker.py"), "--eval"], cwd=_HERE)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"[vigil-pc] evaluator could not start ({type(e).__name__}: {e})")
            time.sleep(60)
            continue
        _EVAL_PROC[0] = p
        p.wait()
        _EVAL_PROC[0] = None
        time.sleep(15)


def _stop_eval():
    p = _EVAL_PROC[0]
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill()


_BOOK_PROC = [None]             # the crypto book recorder (pc_worker.py --book)


def _book_lane():
    """Keep one `pc_worker.py --book` recorder running (one paced Kalshi read every ~5 s and an upload every
    three minutes; nice 10, no build's CPU); restarted if it exits, stopped by an update (_stop_book)."""
    while True:
        try:
            p = subprocess.Popen([sys.executable, os.path.join(_HERE, "pc_worker.py"), "--book"], cwd=_HERE)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"[vigil-pc] book recorder could not start ({type(e).__name__}: {e})")
            time.sleep(60)
            continue
        _BOOK_PROC[0] = p
        p.wait()
        _BOOK_PROC[0] = None
        time.sleep(60)


def _stop_book():
    p = _BOOK_PROC[0]
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill()


_WATCH_PROC = [None]            # the watcher (pc_worker.py --watch)


def _watch_lane():
    """Keep one `pc_worker.py --watch` running: a standings file dropped in pc-standings is summarized and
    uploaded within ~30 s, and a DraftKings read the server was just refused is fetched within ~15 s, instead
    of waiting for the cycle (hours behind a tournament build) or the 5-minute boards pass. Restarted if it
    exits, stopped by an update (_stop_watch); `"watch": false` in vigil-pc.cfg makes it exit at once."""
    while True:
        try:
            p = subprocess.Popen([sys.executable, os.path.join(_HERE, "pc_worker.py"), "--watch"], cwd=_HERE)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"[vigil-pc] watcher could not start ({type(e).__name__}: {e})")
            time.sleep(60)
            continue
        _WATCH_PROC[0] = p
        rc = p.wait()
        _WATCH_PROC[0] = None
        # 0 is the switched-off exit: do not respawn it every minute
        time.sleep(3600 if rc == 0 else 30)


def _stop_watch():
    p = _WATCH_PROC[0]
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill()


_NBA_PROC = [None]              # the NBA lane (pc_worker.py --nba)


def _nba_lane():
    """Keep one `pc_worker.py --nba` running: the NBA injury watch's recalculations (50,000 worlds, the night's
    games over several processes) are played here within ~20 s of the server asking, never on the server
    (2026-12-05). Restarted if it exits, stopped by an update (_stop_nba); `"nba_recalc": false` in vigil-pc.cfg
    makes it exit at once."""
    while True:
        try:
            p = subprocess.Popen([sys.executable, os.path.join(_HERE, "pc_worker.py"), "--nba"], cwd=_HERE)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"[vigil-pc] NBA lane could not start ({type(e).__name__}: {e})")
            time.sleep(60)
            continue
        _NBA_PROC[0] = p
        rc = p.wait()
        _NBA_PROC[0] = None
        time.sleep(3600 if rc == 0 else 30)


def _stop_nba():
    p = _NBA_PROC[0]
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill()


_AI_PROC = [None]               # Vigil AI's lane (pc_worker.py --ai)


def _ai_lane():
    """Keep one `pc_worker.py --ai` running: the site's questions answered by the local model (Ollama at 127.0.0.1)
    within ~5 s of being asked. Restarted if it exits, stopped by an update (_stop_ai); `"ai": false` in vigil-pc.cfg
    makes it exit at once."""
    while True:
        try:
            p = subprocess.Popen([sys.executable, os.path.join(_HERE, "pc_worker.py"), "--ai"], cwd=_HERE)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"[vigil-pc] Vigil AI lane could not start ({type(e).__name__}: {e})")
            time.sleep(60)
            continue
        _AI_PROC[0] = p
        rc = p.wait()
        _AI_PROC[0] = None
        time.sleep(3600 if rc == 0 else 30)


def _stop_ai():
    p = _AI_PROC[0]
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill()


_ARENA_PROC = [None]            # the remote arena lane (pc_worker.py --arena-lane)


def _arena_lane():
    """Keep one `pc_worker.py --arena-lane` running: arena jobs the owner authorizes on the site (doctor, smoke, a
    stage, a resume), run one at a time with Vigil's jobs first. An update stops it (_stop_arena) mid-run; the fresh
    lane takes its job back and RESUMES the run (ai_arena_remote). `"arena_remote": false` in vigil-pc.cfg makes it
    exit at once."""
    while True:
        try:
            p = subprocess.Popen([sys.executable, os.path.join(_HERE, "pc_worker.py"), "--arena-lane"], cwd=_HERE)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"[vigil-pc] remote arena lane could not start ({type(e).__name__}: {e})")
            time.sleep(60)
            continue
        _ARENA_PROC[0] = p
        rc = p.wait()
        _ARENA_PROC[0] = None
        time.sleep(3600 if rc == 0 else 30)


def _stop_arena():
    p = _ARENA_PROC[0]
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill()


def _boards_loop():
    """A boards pass every BOARDS_S, start to start, on a daemon thread: the
    main loop's exit-to-restart after an update does not wait on it -- it stops
    the pass in flight (_stop_boards) and the fresh loop starts one on the new
    code at once."""
    while True:
        t0 = time.time()
        _boards_pass()
        time.sleep(max(30.0, BOARDS_S - (time.time() - t0)))


def main():
    sha, subj = _head()
    pcstamp.banner("start", [f"code {sha}: {subj}",
                             f"git check every {CHECK_S}s, sim cycle every {CYCLE_S // 60} min (or right after an "
                             f"update), site refresh every {BOARDS_S // 60} min, standings files and DraftKings "
                             "relays as they come"])
    _ping_server()
    threading.Thread(target=_heartbeat, daemon=True).start()
    threading.Thread(target=_boards_loop, daemon=True).start()
    threading.Thread(target=_eval_loop, daemon=True).start()
    threading.Thread(target=_book_lane, daemon=True).start()
    threading.Thread(target=_watch_lane, daemon=True).start()
    threading.Thread(target=_nba_lane, daemon=True).start()
    threading.Thread(target=_ai_lane, daemon=True).start()
    threading.Thread(target=_arena_lane, daemon=True).start()
    rc = _run_cycle()                              # fresh start = fresh cycle
    last_cycle = time.time()
    while True:
        early = rc == UPDATE_WAITING
        if not early:
            time.sleep(CHECK_S)
        rc = None
        if _update_available():
            if _apply_update():
                print("[vigil-pc] restarting on the new code...")
                _stop_boards()
                _stop_eval()
                _stop_book()
                _stop_watch()
                _stop_nba()
                _stop_ai()
                _stop_arena()
                sys.exit(0)                   # the .bat loop restarts us fresh
        # a cycle that stopped early for an update the pull could not take
        # runs again now, on the current code with yielding off (_run_cycle)
        if early or time.time() - last_cycle >= CYCLE_S:
            rc = _run_cycle()
            last_cycle = time.time()


if __name__ == "__main__":
    pcstamp.install()                 # the local date and time on every console line (the owner, 2026-11-28)
    main()
