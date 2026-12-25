"""Vigil PC compute worker — one cycle: build every simulator's artifacts
locally, upload whatever is fresher than the server's copy.

Runs on the app owner's desktop, not the server. pc_loop.py keeps this file
current (git check every minute) and runs a cycle every 10 minutes or right
after an update. The server adopts uploads atomically and computes for itself
whenever this worker is off — the PC can only add speed or be ignored.

What one cycle covers (each task independently guarded — one broken sport
never strands the rest):

  1. MLB game sims — every non-Final game the server doesn't have fresh
     (the combo maker's cost center: ~4s a game here vs 200s+ there).
  2. Every boardshare board: NFL game board + DFS board + parlay slate sims,
     the Kalshi NFL index, golf, LoL, NBA/WNBA, NHL, tennis, UFC, futures.
     Builders are the SAME functions the server runs; they write into the
     local boards store and re-invoking them is cheap once fresh.
  3. The nightly deep run (4,000 seasons + quality gate + day history) when
     the server's copy is older than 19h, OR when the server has asked for
     one (the site's "run deep sim" button and its own nightly both hand the
     job here while this worker is on; the request rides on the deep
     inventory call as {key: epoch}). Uploading mlb_deep.pkl answers the
     request and makes the server's daily scheduler see "already ran today".
     Coherence/ump extras stay server-side (they feed the GitHub history
     flow, not the artifact stores).
  4. Sync: upload every local artifact meaningfully fresher than the
     server's copy, gzip'd, through the schema-gated door.
"""

import gzip
import json
import os
import sys
import threading
import time
import urllib.request

import pcstamp

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

# Local stores live next to the checkout (Windows has no /tmp). MUST be set
# before any model module import resolves its store path.
os.environ.setdefault("VIGIL_SIM_CACHE_DIR", os.path.join(_HERE, "pc-simcache"))
os.environ.setdefault("DEEP_CACHE_DIR", os.path.join(_HERE, "pc-deepcache"))
# The simulated worlds on disk (pool_cache, 2026-11-26): only the PC sets it,
# so a tournament build, a picked build and the lineup evaluator read the same
# games instead of simulating them again. Inside pc-simcache (gitignored).
os.environ.setdefault("VIGIL_POOL_CACHE_DIR", os.path.join(os.environ["VIGIL_SIM_CACHE_DIR"], "poolcache"))


def _config():
    cfg = {}
    path = os.path.join(_HERE, "vigil-pc.cfg")
    if os.path.exists(path):
        with open(path) as fh:
            cfg = json.load(fh)
    url = (os.environ.get("VIGIL_APP_URL") or cfg.get("app_url") or "").rstrip("/")
    tok = os.environ.get("SIM_TOKEN") or cfg.get("sim_token") or ""
    if not url or not tok:
        print("[vigil-pc] missing config: set app_url + sim_token in "
              "vigil-pc.cfg (see vigil-pc.cfg.example)")
        sys.exit(1)
    return url, tok


# The owner's DraftKings username, for the learning record's REAL entries (dfs_learn.tick_pc). The owner, 2026-12-03,
# away from the PC: "Idc if git has my username my git username is mmfoodchicks so it's not exactly being hidden" --
# so it is the default here, and vigil-pc.cfg's "dk_username" still overrides it. Only the NAME is in git: his entries
# stay in the private deep store (dfs_mine), never tracked, never pulled by a workflow (guards BG11, LN11).
OWNER_DK_USERNAME = "mmfoodchicks"


def _cfg_value(key):
    """One setting from vigil-pc.cfg; absent or unreadable is None."""
    try:
        with open(os.path.join(_HERE, "vigil-pc.cfg")) as fh:
            return json.load(fh).get(key)
    except (OSError, ValueError, AttributeError):
        return None


def _cfg_flag(key):
    """A true/false switch from vigil-pc.cfg; absent or unreadable is False."""
    return bool(_cfg_value(key))


# ---- build profiles and the resumable-build limits (2026-11-26; pc_profiles, build_ckpt) ----
def _cfg_all():
    """vigil-pc.cfg as a dict; absent or unreadable is {} (every default)."""
    try:
        with open(os.path.join(_HERE, "vigil-pc.cfg")) as fh:
            cfg = json.load(fh)
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


def _profile():
    """(the configured profile, notes on anything in the config that was
    ignored). No "profile" key is standard: production's numbers."""
    import pc_profiles
    return pc_profiles.from_cfg(_cfg_all())


def _ram_gb():
    """This PC's physical memory in GB: "ram_gb" in vigil-pc.cfg, else the
    operating system's figure (Windows: GlobalMemoryStatusEx; elsewhere
    sysconf), else None -- and a profile above standard is then refused, never
    guessed into a swap storm."""
    v = _cfg_value("ram_gb")
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 1 <= v <= 4096:
        return float(v)
    # Through memprobe's private reader, never a call of our own on ctypes.windll's SHARED kernel32: memprobe's
    # Watch had declared that pointer's argument type with its structure, our structure then raised ArgumentError
    # (not one of the errors caught here) and the Sunday main slate's build died before its first world
    # (2026-11-28, "expected LP__MS instance instead of pointer to _Mem"). Never raises: a build stands.
    try:
        import memprobe
        return memprobe.total_gb()
    except Exception as e:
        import errlog
        errlog.note("PC-ram", e)
        return None


# The GPU must beat the CPU pool by this much before a tournament's scoring pass moves to it: a pass that only
# ties the CPU buys nothing and still holds ~5.7 GB of VRAM and a first-chunk CPU recheck.
GPU_SCORE_MIN_SPEEDUP = 1.1


def _apply_limits(env=None):
    """Where the worker RUNS (never at import: the guard suite imports this
    module and must build its boards the old way): the checkpoint directory
    beside the worlds cache, and the disk limits, process count and VRAM
    budget the profile and vigil-pc.cfg set, as the environment variables
    pool_cache, build_ckpt, dfs_tourney._workers and dfs_evaluate read -- in
    this process and every child. Returns the notes to print."""
    env = os.environ if env is None else env
    p, notes = _profile()
    env.setdefault("VIGIL_CKPT_DIR", os.path.join(env.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache"),
                                                  "ckpt"))
    if _cfg_value("checkpoints") is False:
        env["VIGIL_CKPT_DIR"] = ""              # "checkpoints": false switches resumable builds off
    env["VIGIL_CKPT_GB"] = f"{p['checkpoint_gb']:g}"
    env["VIGIL_POOL_CACHE_GB"] = f"{p['cache_gb']:g}"
    env["VIGIL_POOL_CACHE_ENTRIES"] = str(int(p["cache_entries"]))
    if p.get("workers"):
        env["VIGIL_TOURNEY_WORKERS"] = str(int(p["workers"]))
    if p.get("gpu_vram_fraction"):
        env["VIGIL_GPU_VRAM_FRAC"] = f"{p['gpu_vram_fraction']:g}"
    # The portfolio pass's make-it matrix moves to a file past this many GB (dfs_tourney.makeit_file):
    # "makeit_ram_gb" in vigil-pc.cfg, else a quarter of this PC's memory (8 GB on 32: today's standard
    # build, ~2.3 GB, stays in memory), the file beside the worlds cache.
    env.setdefault("VIGIL_SCRATCH_DIR", os.path.join(env.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache"),
                                                     "scratch"))
    # The tournament's scoring pass on the GPU (dfs_tourney._score_range_dev): only where CuPy is installed,
    # vigil-pc.cfg does not say "gpu": false, and this PC's own bench compared the GPU path with the CPU's on a
    # real classic slate, every figure equal, for the scoring code that is running now (_task_gpu_bench,
    # "score_exact"). Each pass still checks its first chunk against the CPU and falls back on any difference.
    # And FASTER (2026-12-04): the PC's real-slate bench on 12-02 found the GPU pass exact on all 320,000
    # figures but 1,331 s against the CPU pool's 714 s (speedup 0.54 -- the per-world tables and gathers stay in
    # the CPU's own arithmetic on one process, so the device sat at ~2%), and the switch, which asked only
    # "exact?", would have scored the 12-05 Millionaire at half speed, ten minutes of the 85-40-minute
    # pre-lock rebuild. A bench with no speed figure counts as not faster.
    import importlib.util
    sdir_b = env.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache")
    try:
        with open(os.path.join(sdir_b, "gpu_bench_state.json")) as fh:
            se = json.load(fh).get("score_exact") or {}
        ok, speed = se.get("sig"), se.get("speedup")
    except (OSError, ValueError, AttributeError):
        ok, speed = None, None                   # no bench state yet: the CPU scores
    if (ok and _cfg_value("gpu") is not False and importlib.util.find_spec("cupy") is not None
            and ok == _score_sig()):
        if isinstance(speed, (int, float)) and speed >= GPU_SCORE_MIN_SPEEDUP:
            env["VIGIL_TOURNEY_GPU"] = "1"
            notes.append(f"tournament scoring on the GPU (validated on this PC against the CPU, every figure "
                         f"equal, {speed:.2f}x its speed)")
        else:
            notes.append("tournament scoring stays on the CPU: the GPU matched every figure on this PC but "
                         + (f"ran at {speed:.2f}x the CPU's speed" if isinstance(speed, (int, float))
                            else "its speed was not measured"))
    mk = _cfg_value("makeit_ram_gb")
    ram = _ram_gb()
    try:
        mk = float(mk) if mk is not None else (0.25 * ram if ram else None)
    except (TypeError, ValueError):
        notes.append(f"makeit_ram_gb {mk!r} is not a size in GB: the default used")
        mk = None
    if mk and mk > 0:
        env["VIGIL_MAKEIT_RAM_GB"] = f"{mk:g}"
    return notes


def _cl_profile(start_ts, board, window, picked=False, now=None):
    """The profile this classic build runs (pc_profiles.choose): the
    configured one when it fits the time to lock and this PC's memory, the
    next one down when it does not, standard in the pre-lock window and
    whenever nothing larger fits. With no "profile" in vigil-pc.cfg this is
    standard and the caller makes production's call unchanged."""
    import pc_profiles
    req, _notes = _profile()
    return pc_profiles.choose(req, start_ts, time.time() if now is None else now, board, window=window,
                              picked=picked, ram_gb=_ram_gb())


_COMMIT_CACHE = [None]


def _git_commit():
    """This checkout's HEAD, for the X-PC-Commit header the status light
    compares against the server's build."""
    if _COMMIT_CACHE[0] is None:
        try:
            import subprocess
            r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=_HERE,
                               capture_output=True, text=True)
            _COMMIT_CACHE[0] = (r.stdout or "").strip()
        except Exception as e:
            print(f"[vigil-pc] rev-parse failed ({type(e).__name__})")
            _COMMIT_CACHE[0] = ""
    return _COMMIT_CACHE[0]


# ---- yielding to an update ------------------------------------------------------
# pc_loop checks git only BETWEEN worker cycles, and one cycle is every board
# and nightly job this machine owns, back to back: the showdowns at 60,000
# worlds (20-25 min each), the Sunday main's classic board (the better part of
# an hour), the deep season sims. On 2026-10-16 every push that moved the
# engine or the pools made the next cycle rebuild all of them, the next push
# landed before it ended, and the PC sat on older code from the morning on
# while the light said "self-updates within a minute". The worker now checks
# BETWEEN builds -- never mid-build -- and when a newer commit is waiting it
# ships what it has finished and exits with UPDATE_WAITING, so the loop pulls
# at once: current within one build, not one cycle. pc_loop sets
# VIGIL_PC_YIELD=1 only while its pulls succeed; a PC whose pull is broken
# keeps building on the code it has instead of stopping at every check.
UPDATE_WAITING = 3
_YIELD_EVERY_S = 60
_yield_last = [0.0]


class UpdateWaiting(Exception):
    """A newer commit is waiting upstream; raised between builds, caught in main."""


def _update_waiting():
    """Is a newer commit waiting upstream? At most one `git fetch` a minute,
    and only when the loop asked the worker to yield."""
    if os.environ.get("VIGIL_PC_YIELD") != "1":
        return False
    if time.time() - _yield_last[0] < _YIELD_EVERY_S:
        return False
    _yield_last[0] = time.time()
    import subprocess
    try:
        if subprocess.run(["git", "fetch", "-q"], cwd=_HERE, capture_output=True,
                          timeout=120).returncode != 0:
            return False                      # offline: keep building
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=_HERE,
                              capture_output=True, text=True).stdout.strip()
        up = subprocess.run(["git", "rev-parse", "@{u}"], cwd=_HERE,
                            capture_output=True, text=True)
        return up.returncode == 0 and bool(head) and bool(up.stdout.strip()) and head != up.stdout.strip()
    except Exception as e:
        print(f"[vigil-pc] update check failed ({type(e).__name__}: {e}) - carrying on")
        return False


def _task_path():
    return os.path.join(os.environ["VIGIL_SIM_CACHE_DIR"], "pc_task.json")


def _task_note(label):
    """What this cycle is doing now, for the loop's heartbeat to report (the
    light says "updating after: classic board 154941, 12 min in" instead of
    guessing). None clears it. A label that is real work (pc_activity.HEAVY_LABEL: a board, a nightly sim, the probe,
    the GPU benchmark's run, a capture) also holds the cycle's heavy-job marker, so Vigil AI unloads its model and
    stands aside first; any other label, or None, lets it go (2026-12-08, the owner's resource coordination)."""
    _cycle_marker(label)
    try:
        if label is None:
            if os.path.exists(_task_path()):
                os.remove(_task_path())
            return
        os.makedirs(os.path.dirname(_task_path()), exist_ok=True)
        tmp = _task_path() + ".tmp"
        with open(tmp, "w") as fh:
            json.dump({"task": str(label)[:120], "since": time.time()}, fh)
        os.replace(tmp, _task_path())
    except OSError as e:
        print(f"[vigil-pc] task note not written ({e})")


# ---- each cycle job's run of failures (2026-12-17, handoff 10.3: "retry count") ------------------------------
# Every path kept its own backoff time, never a count, so the light could not say "the deep nightly has failed six
# cycles running". The cycle (one process) records each labelled job's outcome here; pc_loop's heartbeat sends the
# jobs that are failing, label and count only (a failure's text can carry anything, and the version answer is pulled
# to a public branch), and the light shows them. A success resets the count. The PC's console keeps the reason.
def _jobs_path():
    return os.path.join(os.environ["VIGIL_SIM_CACHE_DIR"], "pc_jobs.json")


def _job_result(label, err=None, now=None):
    """Record one run of the cycle job `label`: err None is a success (the run of failures ends), else a failure
    (one more in a row). Never raises: bookkeeping must not stop the cycle."""
    now = time.time() if now is None else now
    try:
        path = _jobs_path()
        try:
            with open(path) as fh:
                jobs = json.load(fh)
            if not isinstance(jobs, dict):
                jobs = {}
        except (OSError, ValueError):
            jobs = {}
        key = str(label)[:60]                     # read and written under one key (Fable: a long label never counted)
        j = jobs.get(key) if isinstance(jobs.get(key), dict) else {}
        if err is None:
            j = {"fails": 0, "last_ok": now, "last_fail": j.get("last_fail")}
        else:
            j = {"fails": int(j.get("fails") or 0) + 1, "last_ok": j.get("last_ok"), "last_fail": now,
                 "why": f"{type(err).__name__}: {err}"[:200]}
        jobs[key] = j
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(jobs, fh)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError) as e:
        print(f"[vigil-pc] job record not written ({type(e).__name__}: {e})")


def _cycle_marker(label):
    try:
        import pc_activity
        pc_activity.release("cycle")          # each piece of work its own hold: the label says what runs now
        if label is not None and pc_activity.HEAVY_LABEL.match(str(label)):
            pc_activity.hold("cycle", "cycle", str(label)[:120])
    except Exception as e:                    # the marker is housekeeping: the build runs regardless
        import errlog
        errlog.note("ACT-cycle", e)


def _yield_point(label):
    """Between two builds: say what comes next, and stop if newer code waits."""
    _task_note(label)
    if _update_waiting():
        raise UpdateWaiting(label)


def _api(url, tok, path, data=None, headers=None, timeout=90):
    req = urllib.request.Request(url + path, data=data, headers={
        "X-Sim-Token": tok, "User-Agent": "vigil-pc-worker",
        "X-PC-Commit": _git_commit(),
        **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _sync_kind(url, tok, kind, min_fresher_s=60):
    """Upload every local artifact of `kind` that is fresher than the server's
    copy by a meaningful margin. Returns how many were adopted."""
    import artifacts
    have = _api(url, tok, f"/api/art/have?kind={kind}")
    if have.get("schema") != artifacts.SCHEMA:
        print(f"[vigil-pc] {kind}: schema skew (server {have.get('schema')} vs "
              f"local {artifacts.SCHEMA}) - next git pull converges; skipping")
        return 0
    server = have.get("have") or {}
    local_dir = artifacts.dir_for(kind)
    sent = 0
    for name, l_age in sorted(artifacts.ages(kind).items()):
        s_age = server.get(name)
        if s_age is not None and (s_age - l_age) < min_fresher_s:
            continue                        # server copy as fresh or fresher
        try:
            with open(os.path.join(local_dir, name), "rb") as fh:
                raw = fh.read()
        except OSError:
            continue
        body = gzip.compress(raw)
        try:
            # X-Art-Age: the server stamps a board with its age here, not the
            # upload's moment (app.api_art_upload; boardshare.pc_grace reads it)
            res = _api(url, tok,
                       f"/api/art/upload?kind={kind}&name={name}&schema={artifacts.SCHEMA}",
                       data=body, headers={"Content-Encoding": "gzip",
                                           "Content-Type": "application/octet-stream",
                                           "X-Art-Age": f"{max(0.0, l_age):.0f}"})
            if res.get("adopted"):
                sent += 1
                print(f"[vigil-pc]   ↑ {kind}/{name} ({len(body)//1024}KB)")
        except Exception as e:
            print(f"[vigil-pc]   {kind}/{name}: upload failed "
                  f"({type(e).__name__}: {e}) - server will self-compute")
    if sent == 0:
        print(f"[vigil-pc] {kind}: server already current")
    return sent


def _task_mlb_sims(url, tok):
    import datetime
    import baseball
    import clock
    if baseball.MLB_SIMS_PAUSED:
        # The season switch, read from this checkout's baseball.py (the server's
        # environment does not reach this machine, so the default lives in code).
        print("[vigil-pc] MLB sims: paused for the season (baseball.MLB_SIMS_PAUSED) - skipping")
        return
    have_resp = _api(url, tok, "/api/sim/have")
    have = have_resp.get("have") or {}
    # sim/have keys are bare game pks (art/have's were "<pk>.pkl" filenames);
    # normalize so the membership test below can't silently never match.
    server_has = {str(n).removesuffix(".pkl")
                  for n, age in have.items() if age < 1800}
    today = clock.today_et().isoformat()
    # Which DAYS to sim. Hard-coding today made the PC useless every evening:
    # by 8pm all of today's games are live, todo comes back empty, and the
    # server crawls tomorrow's cold slate alone on its half core while this
    # machine idles behind a green light. So: today, plus whatever date the
    # server's warmer is on (it follows the slate a user is viewing), plus
    # tomorrow once today has nothing pre-game left -- the midnight roll then
    # lands on already-warm sims.
    dates = [today]
    wd = have_resp.get("warm_date")
    if wd and wd not in dates:
        dates.append(wd)
    todo, seen_pk = [], set()
    for date in dates:
        try:
            games = baseball.analyze_slate(date, date[:4])
        except Exception as e:
            print(f"[vigil-pc] MLB slate {date}: failed "
                  f"({type(e).__name__}: {e}) - skipping that day")
            continue
        # Pre-game only: a live game is priced by the server's live-resume
        # path, never by this pregame cache -- simming it is upload noise.
        day_todo = [g for g in games
                    if (g.get("live") or {}).get("state") not in ("Final", "Live")
                    and g.get("game_pk") and g["game_pk"] not in seen_pk
                    and str(g["game_pk"]) not in server_has]
        seen_pk.update(g["game_pk"] for g in day_todo)
        todo.extend(day_todo)
        if date == today and not any(
                (g.get("live") or {}).get("state") not in ("Final", "Live")
                for g in games):
            nxt = (datetime.date.fromisoformat(today)
                   + datetime.timedelta(days=1)).isoformat()
            if nxt not in dates:
                dates.append(nxt)
    print(f"[vigil-pc] MLB: {len(todo)} game sim(s) needed "
          f"across {'/'.join(dates)}")
    for i, gm in enumerate(todo, 1):
        pk = gm.get("game_pk")
        # The server asked because ITS copy is over 30 minutes old. Answering
        # from our own aging local pickle takes 1s and re-stamps old work as
        # fresh at upload (the mtime restarts at the door) -- the "simmed in
        # 1s" lines that made a whole cycle a no-op. If the local copy is
        # nearly that old too, drop it so _game_sim really re-simulates.
        try:
            path = os.path.join(baseball._SIM_DISK, f"{pk}.pkl")
            if time.time() - os.stat(path).st_mtime > 1500:
                os.remove(path)
                baseball._cache.pop(("game_sim", pk), None)
        except OSError:
            pass
        t0 = time.time()
        try:
            baseball._game_sim(gm)
            print(f"[vigil-pc]   {i}/{len(todo)} {gm.get('matchup')}: "
                  f"simmed in {time.time()-t0:.0f}s")
        except Exception as e:
            print(f"[vigil-pc]   {i}/{len(todo)} {gm.get('matchup')}: "
                  f"failed ({type(e).__name__}: {e})")


# The NFL Battle Royale draft table (nfl_br.pc_build) is a whole week of tournament-engine worlds in a niced child:
# 107 s for 4,000 worlds of a 14-game week on 2 workers, measured on a shared 4-core box (2026-12-02). It is a
# convenience, never worth slowing a slate's board, so it waits out every window in which this PC builds a board on
# its own -- and "nfl_br": false in vigil-pc.cfg switches it off.
_BR_BUDGET_S = 15 * 60          # the overlap checks' allowance for one build (the measured 107 s, with room)
_BR_CLEAR_S = 4 * 3600 + _BR_BUDGET_S   # the showdown pre-lock refreshes start 4 h out (_PRELOCK_WINDOWS T-4h), the
                                        # main slate's 85-40 min (_CL_PREGAME_MIN): clear of both, for ANY NFL slate
_BR_BUSY = ("classic board", "showdown board", "deep profile probe", "GPU benchmark", "showdown capture")


def _br_gate(now=None, next_start_s=None, task=None, cache_only=False):
    """Why the Battle Royale table must not build now, or None. Off when vigil-pc.cfg says "nfl_br": false; never
    inside the Saturday-night main-slate window (_CL_WEEK_WINDOWS), never within _BR_CLEAR_S of any NFL DraftKings
    slate's start (every pre-lock rebuild window, classic and showdown) or with the lobby unreadable, never while
    the cycle's own note (pc_task.json) says it is building a board. `next_start_s` / `task` let a guard stand in
    for the lobby and the note. Checked once, at the start: a cycle build that begins seconds after the table's
    child started runs beside it until the child ends (two workers at nice 10, about two minutes -- accepted).
    `cache_only`: a table read from the worlds cache alone simulates nothing, so only the switch and the cycle's
    own board builds hold it -- the windows and the lobby are about a SIMULATION competing with a slate's build."""
    if _cfg_value("nfl_br") is False:
        return 'switched off in vigil-pc.cfg ("nfl_br": false)'
    if cache_only:
        return _br_busy(task)
    now = time.time() if now is None else now
    if _overlaps_window(now, now + _BR_BUDGET_S):
        return "the Saturday-night main-slate window"
    if next_start_s is None:
        try:
            next_start_s = _next_nfl_start_s()
        except Exception as e:
            return f"the DraftKings lobby is unreadable ({type(e).__name__}: {e})"
    if next_start_s is not None and next_start_s < _BR_CLEAR_S:
        return f"an NFL slate starts in {int(next_start_s // 60)} min (its pre-lock builds come first)"
    return _br_busy(task)


def _br_busy(task=None):
    """Why the cycle's own note (pc_task.json) holds the table, or None."""
    if task is None:
        try:
            with open(_task_path()) as fh:
                task = (json.load(fh) or {}).get("task") or ""
        except (OSError, ValueError, KeyError, AttributeError):
            task = ""
    if str(task).startswith(_BR_BUSY):
        return f"the cycle is building ({task})"
    return None


def _br_build():
    """The boards pass's Battle Royale builder: nfl_br.pc_build() when _br_gate is clear; inside a slate window (or
    the lobby unreadable) the cache-only build -- the table read game by game from the worlds the cycle's own builds
    filed, seconds and no simulation, so the post-inactives pre-lock rebuild reaches the draft board (the owner drafts
    in the hours before the lock; until 2026-12-06 the table froze 4 h 15 min before it); {"skipped": why} while the
    switch or a board build holds even that."""
    why = _br_gate()
    if not why:
        import pc_activity
        with pc_activity.busy("heavy", "Battle Royale table (2,000 engine worlds)"):
            return __import__("nfl_br").pc_build()
    if _br_gate(cache_only=True):
        return {"skipped": why}
    out = __import__("nfl_br").pc_build(cache_only=True)
    return dict(out, held=why) if isinstance(out, dict) else {"skipped": why}


def _task_boards():
    """Invoke every board builder the server serves. boardshare's nonblocking
    pattern kicks a background build and returns stale-or-None meanwhile, so
    each builder is re-invoked over a wait window until its board is fresh
    (a fresh board returns instantly — re-invoking is then free)."""
    import nfl_preseason

    def _nfl_tasks():
        import nfl_game_sim
        import nfl_dfs_sim
        import kalshi_nfl
        pre = nfl_preseason.is_preseason()
        wk = nfl_game_sim.current_week(preseason=pre)
        kalshi_nfl.index()
        nfl_game_sim.board(wk, pre)
        nfl_dfs_sim.board(wk, pre)
        nfl_game_sim._slate_sims(wk, pre, 4000)
    def _cfb_tasks():
        import cfb_board
        import kalshi_cfb
        kalshi_cfb.index()
        cfb_board.board(cfb_board.current_week())
    builders = [("nfl", _nfl_tasks), ("cfb", _cfb_tasks)]

    import sport_pause

    def _add(label, fn, sport=None):
        if not (sport and sport_pause.paused(sport)):          # a paused sport's board is None for good: nothing to wait for
            builders.append((label, fn))
    import clock
    date = clock.today_et().isoformat()
    _add("golf", lambda: __import__("golf").board("pga"))
    _add("tennis", lambda: __import__("tennis_prices").board(), sport="tennis")
    _add("ufc", lambda: __import__("ufc_sim").board(), sport="ufc")
    _add("lol", lambda: __import__("lol").board(6))
    _add("nba", lambda: __import__("basket").board("nba", date))
    _add("wnba", lambda: __import__("basket").board("wnba", date))
    _add("nhl", lambda: __import__("hockey").board(date))
    _add("futures", lambda: __import__("mfutures").rows())
    # Soccer was never here: its board thread and the 6-hourly model refit
    # (a ~120 MB child) always ran on the server (Fable's review, 2026-10-29).
    # Built here, the board and the refit's soccer_model ship with the boards
    # and deep syncs, and the server's copy stays inside its PC grace.
    _add("soccer", lambda: __import__("soccer").board(), sport="soccer")
    # Racing DFS boards: correlated race sims + DK lineup search. Cheap on a
    # desktop, and the server then serves the uploaded board instead of
    # simulating on the shared CPU.
    _add("dfs-f1", lambda: __import__("racing_dfs").board("f1"))
    _add("dfs-nascar", lambda: __import__("racing_dfs").board("nascar"))
    # The locked daily slips: built here on warm local sims, published into
    # the boards store, adopted by the server like any board. pc_build never
    # touches a ledger -- the server's tick files the slips in ITS DB when it
    # adopts. This pulls five combo builds per lineup change off the shared
    # core the health probe lives on.
    _add("presets", lambda: __import__("presets").pc_build())
    # The NFL and UFC recipes, same rules (2026-10-29): the server's own
    # rebuilds were 505 + 596 runs over the two weeks before; it now files
    # the PC's slips and builds only when the PC is off or not delivering.
    _add("nfl-presets", lambda: __import__("nfl_presets").pc_build())
    _add("ufc-presets", lambda: __import__("ufc_presets").pc_build(), sport="ufc")
    # The Matchups tab's boards (index + one piece a game, matchups.py), for
    # the owner's Mountain-time today. pc_board, not board(): synchronous, and
    # an empty slate (no book on this machine yet) is never published, so it
    # can never out-freshen the server's full board through the boards sync.
    # LAST, because they build inline (~25 s each): every board above has been
    # started once before they take the loop's 300 s.
    _add("matchups-nba", lambda: __import__("matchups").pc_board("nba"))
    _add("matchups-nfl", lambda: __import__("matchups").pc_board("nfl"))
    # The NFL game viewer's pieces (nfl_viewer): every upcoming game of the week
    # whose piece is missing or 12 h old, 5,000 deep-engine games each, in a
    # niced child capped at a few minutes a pass (the rest go next pass). After
    # the matchups for the same reason they come last: they build inline. Most
    # passes have nothing due and return at once.
    _add("nfl-viewer", lambda: __import__("nfl_viewer").pc_build())
    # The NFL Battle Royale draft table (nfl_br): the week's QB/RB/WR/TE DraftKings-points distributions and
    # 2,000 JOINT worlds from the tournament engine (the worlds cache when an entry covers the whole week, else
    # simulated here in a niced child), shipped by the boards sync for the DFS tab's draft board. At most every
    # 6 h, or when the server's copy came from the weaker legacy simulator; last, because it builds inline; never
    # inside a slate build window or with "nfl_br": false in vigil-pc.cfg (_br_gate).
    _add("nfl-br", _br_build)
    # The NBA DFS projections' simulation store (nba_dfs_proj.precompute: 50,000 worlds since 2026-12-05, a niced
    # child playing the night's games over nba_dfs_proj.pc_workers() processes -- a minute or more where 2,000 worlds
    # were ~12 s on a 9-game night): only when the Matchups NBA board's inputs changed, and LAST, so the boards above
    # have each started before it takes the pass's 300 s. Only the PC builds it; the server never simulates.
    _add("nba-dfs-proj", lambda: _nba_store_notify(__import__("nba_dfs_proj").pc_build()))

    deadline = time.time() + 300
    pending = dict(builders)
    while pending and time.time() < deadline:
        for label, fn in list(pending.items()):
            try:
                out = fn()
                # A builder that hands back a payload is done; None/(None, age)
                # means its background build is still running.
                val = out[0] if isinstance(out, tuple) else out
                if isinstance(val, dict) and val.get("skipped"):
                    print(f"[vigil-pc] board {label}: skipped - {val['skipped']}")
                    pending.pop(label, None)
                elif val is not None:
                    print(f"[vigil-pc] board {label}: fresh")
                    pending.pop(label, None)
            except Exception as e:
                print(f"[vigil-pc] board {label}: failed "
                      f"({type(e).__name__}: {e}) - skipping")
                pending.pop(label, None)
        if pending:
            time.sleep(12)
    for label in pending:
        print(f"[vigil-pc] board {label}: still building after the window - "
              "the pass waits for its own builds before its last upload")


_BUILD_LOOK_S = 300          # the nightly jobs let a waiting build in once this long has passed since the last look


def _owed_builds(url, tok):
    """Between two nightly jobs: the captures, showdown boards and classic boards the cycle does first, looked at again.
    A PC that was off comes back to a dozen of those jobs, and the cycle ran every one before it read the Build queue
    again: a Build pressed as they began waited for all of them, and so did the rebuild after the inactives. A failure
    is reported as the cycle reports it, and never stops the nightly jobs."""
    for label, fn in (("showdown captures", _task_sd_capture), ("showdown tourney", _task_showdown_tourney),
                      ("classic tourney", _task_classic_tourney)):
        try:
            fn(url, tok)
            _job_result(label)
        except UpdateWaiting:
            raise
        except Exception as e:
            _job_result(label, e)
            print(f"[vigil-pc] task {label} failed ({type(e).__name__}: {e}) - moving on")


_MIN_CAREER_FRAC = float(os.environ.get("VIGIL_MIN_CAREER_FRAC") or 0.70)


def _task_deep(url, tok):
    """Every registered season sim the server runs nightly, PC edition. Each
    job saves under the same deep_cache key with the SAME payload shape the
    server's runner returns, so the server's daily scheduler sees "already
    ran today" from the uploaded file and skips its own rebuild. The
    coherence/ump extras stay server-side (they feed the GitHub history
    flow). model_trust used to be listed with them on the claim that it
    replays the server's DB -- it doesn't: both backtests replay ESPN
    point-in-time, so the FULL fits run here now."""
    inv = _api(url, tok, "/api/art/have?kind=deep")
    have = inv.get("have") or {}
    # {key: epoch} the server stamped when it handed a run to this machine.
    # A request newer than the server's copy is due NOW regardless of age --
    # the server-side run it replaces is the one that took the instance down
    # (2026-09-05 08:56 ET: the sim ran inside a web worker on Render's
    # one-core quota, beside a slate child; the instance was gone in a minute).
    requested = inv.get("requested") or {}
    import deep_cache

    def _due(key, hours=19):
        age = have.get(f"{key}.pkl")
        req = requested.get(key)
        if req and (age is None or time.time() - req < age):
            print(f"[vigil-pc] deep {key}: requested by the site "
                  f"{(time.time() - req)/60:.0f} min ago - running now")
            return True
        if age is not None and age < hours * 3600:
            print(f"[vigil-pc] deep {key}: server copy {age/3600:.1f}h old - not due")
            return False
        return True

    def _mlb():
        """Same pipeline as the server's run_mlb: run, QUALITY GATE (a run
        built on partial roster hydration tracks record, not talent -- refuse
        to ship it), save the same {"agg", "season"} wrapper, day history."""
        import baseball
        import clock
        import deep_season
        if baseball.MLB_SIMS_PAUSED:
            print("[vigil-pc] deep mlb: paused for the season (baseball.MLB_SIMS_PAUSED) - skipping")
            return
        season = str(clock.today_et().year)
        print("[vigil-pc] deep mlb: 4,000-season sim (the big one)...")
        t0 = time.time()
        profs = {}
        agg = deep_season.run_deep(season, n_seasons=4000, ret_profiles=profs)
        q = (agg or {}).get("quality") or {}
        if not agg or q.get("career_frac", 0) < _MIN_CAREER_FRAC:
            print(f"[vigil-pc] deep mlb: REJECTED by the quality gate "
                  f"(career coverage {100*q.get('career_frac', 0):.0f}%) - "
                  "not shipping; the server keeps its previous board")
            return False
        deep_cache.save("mlb_deep", {"agg": agg, "season": season})
        try:
            import deep_history
            deep_history.build_day(agg, season, profs)
        except Exception as e:
            print(f"[vigil-pc] deep mlb: history step failed "
                  f"({type(e).__name__}: {e}) - the run itself still ships")
        print(f"[vigil-pc] deep mlb: done in {(time.time()-t0)/60:.1f} min "
              f"({q.get('teams_ok', '?')}/{q.get('teams', '?')} teams clean)")
        return True

    def _nfl_deep():
        """The play-by-play NFL season, same pipeline as the server's
        run_nfl_deep: the season's play-by-play store (fetched here, uploaded
        with the rest of the deep store), 4,000 seasons on this machine's
        cores, the quality gate, the same payload the server saves."""
        import nfl_deep_season
        import nfl_season
        import pro_sim
        if not pro_sim.in_season("nfl"):
            print("[vigil-pc] deep nfl_deep: out of season - skipping")
            return
        season = nfl_season._season()
        t0 = time.time()
        agg = nfl_deep_season.run_deep(season, n_seasons=4000, log=print)
        if not nfl_deep_season.publishable(agg):
            print(f"[vigil-pc] deep nfl_deep: REJECTED by the quality gate {agg.get('quality')} - "
                  "not shipping; the server keeps its previous board")
            return False
        deep_cache.save("nfl_deep", agg)
        print(f"[vigil-pc] deep nfl_deep: done in {(time.time()-t0)/60:.1f} min "
              f"({agg.get('n')} seasons, {agg.get('n_games_left')} games left)")
        return True

    def _mt():
        """Full-sample model-trust backtests -- the server only ever runs the
        quick pass (60 bouts / 120 games); a desktop can afford the real one.
        refresh() saves its own weights via deep_cache (no _plain wrapper),
        and model_trust.record refuses to let a smaller recent sample clobber
        the full fit -- which also stops the server rewriting the file every
        night, so the server-copy age gates this to a daily re-run."""
        import model_trust
        done = model_trust.refresh(quick=False)
        print(f"[vigil-pc] deep model_trust: fitted {sorted(done)}")
        # nothing refitted ({}) is a skip, never a failure: False mailed "model_trust failed" daily (Fable's review)
        return True if done else None

    def _season(league):
        import pro_season_job
        import pro_sim
        if not pro_sim.in_season(league):
            print(f"[vigil-pc] deep {league}_season: out of season - skipping")
            return
        t0 = time.time()
        payload = pro_season_job.run(league, workers=max(1, (os.cpu_count() or 2) - 1),
                                     n_deep=pro_season_job.DEEP_N_PC, log=print)
        if not pro_season_job.publishable(payload):
            print(f"[vigil-pc] deep {league}_season: REJECTED by the quality gate {payload.get('quality')} - "
                  "the server keeps its own")
            return False
        deep_cache.save(f"{league}_season", payload)
        print(f"[vigil-pc] deep {league}_season: done in {(time.time()-t0)/60:.1f} min ({payload['n']} seasons)")
        return True

    def _plain(key, fn):
        ret = fn()
        if ret is not None:
            deep_cache.save(key, ret)
            print(f"[vigil-pc] deep {key}: done")
            return True
        print(f"[vigil-pc] deep {key}: nothing to run (out of season?)")
        return None

    jobs = [
        ("mlb_deep", _mlb),
        ("f1", lambda: _plain("f1", lambda: __import__("racing_sim").sim_f1(3000))),
        ("nascar", lambda: _plain("nascar", lambda: __import__("racing_sim").sim_nascar(3000))),
        ("nfl_season", lambda: _plain("nfl_season", lambda: __import__("nfl_season").run_season(n=4000))),
        ("nfl_deep", _nfl_deep),
        # the NHL deep engine's season state -- the PC builds the NHL board
        # too, and its deep figures must come from the same profiles the
        # server's do, not from the priors alone
        ("nhl_deep", lambda: _plain("nhl_deep", lambda: (
            None if not __import__("pro_sim").in_season("nhl") else
            __import__("nhl_deep_data").update(__import__("nhl_deep_data").season_of(
                __import__("clock").today_et().isoformat()))))),
        # the NBA deep engine's season state, for the same reason
        ("nba_deep", lambda: _plain("nba_deep", lambda: (
            None if not __import__("pro_sim").in_season("nba") else
            __import__("nba_deep_data").update(__import__("nba_deep_data").season_of(
                __import__("clock").today_et().isoformat()))))),
        # the NBA matchup engine's book (last night's games, the as-of replay):
        # the Matchups tab's NBA board reads it, here and on the server
        ("nba_matchup", lambda: _plain("nba_matchup", lambda: __import__("nba_matchup").run_job(log=print))),
        # the NFL matchup data (nflverse pbp / participation / FTN, cut into the
        # per-season store the matchup profiles read)
        ("nfl_matchup", lambda: _plain("nfl_matchup", lambda: (
            None if not __import__("pro_sim").in_season("nfl") else
            __import__("matchups").nfl_data_job(log=print)))),
        ("cfb", lambda: _plain("cfb", lambda: __import__("cfb").run_season(n=4000))),
        ("nfl", lambda: _plain("nfl", lambda: __import__("pro_sim").project("nfl", 4000))),
        # the NBA / NHL seasons through their real formats: the same run as
        # the server's nightly, the NHL deep pair pricing on every core at the
        # card's own 300 games a pair (the server runs 150 in one child)
        ("nba_season", lambda: _season("nba")),
        ("nhl_season", lambda: _season("nhl")),
        ("model_trust", lambda: _mt()),
    ]
    # (job, shipped?) for the owner's email: True shipped, False failed or refused by its quality gate, None (a skip:
    # out of season, paused, nothing to run) not listed
    ran, looked = [], 0.0                     # a press since the cycle's own look goes in before the first job too
    for key, fn in jobs:
        if not _due(key):
            continue
        if time.time() - looked >= _BUILD_LOOK_S:
            _owed_builds(url, tok)
            looked = time.time()
        _yield_point(f"deep {key}")
        pcstamp.banner("nightly", f"{key}: the season sim the server would otherwise run itself")
        # each nightly job is its own entry in the failure record (Fable: this loop catches every job's failure,
        # so the cycle's "deep nightly" label alone would read "nothing failing" while a job failed every night)
        try:
            got = fn()
            if got is not None:
                ran.append((key, bool(got)))
                _job_result(f"deep {key}", None if got else RuntimeError("refused by its quality gate"))
        except Exception as e:
            ran.append((key, False))
            _job_result(f"deep {key}", e)
            print(f"[vigil-pc] deep {key}: failed ({type(e).__name__}: {e}) - "
                  "the server's own nightly still covers it")
    if ran:
        _notify(lambda N: N.nightly(ran))


_SD_BEFORE_PRESS_S = 2 * 3600    # a scheduled showdown this near its lock still goes before a classic Build he pressed
_SD_MIN_POOL = 500_000
# A showdown slate builds on its own only when its richest contest is a real
# Millionaire -- Thursday, Sunday and Monday night. The Sunday 1:00 and 4:25
# single-game "$20K Specials" are not worth 25 minutes of the PC each (the
# first cycle after the engine shipped spent its afternoon on NO @ DET while
# Sunday night's slate waited behind eleven of them). Owner, 2026-09-10: "I
# do not want it to EVERY showdown, only pivotal ones like Monday, Sunday and
# Thursday." The tab's Build button queues any slate regardless.
_CL_MIN_POOL = 1_000_000
# Classic worlds (research/cl_worlds.py, rule written first, 2026-10-18):
# picking with 160,000 evaluation worlds instead of 40,000 did better on
# fresh worlds and a fresh field on every list. The gain was tiny on the
# primary lists (top 1% 7.368% -> 7.373%, money 55.31% -> 55.32%) and ~11-12%
# on the noisy ones (first place, EV), and a 1.2M-lineup field bought
# nothing. The full build is ~3x the old one, so a build that would land
# after kickoff runs the old 60,000 instead: on 2026-10-18 the 60k build,
# pressed at 10:48 MT, landed at 11:01, a minute after lock.
_CL_SIMS_FULL = 180000          # 20,000 generate the candidates, 160,000 score them
_CL_SIMS_QUICK = 60000          # 20,000 + 40,000: the board before 2026-10-18
_CL_FULL_GUESS_S = 2700         # no timed board to scale from yet
# The Sunday main slate builds against every contest with a seven-figure
# pool (the $5, $100 and $4,444 Millionaires share one board). Owner: "as a
# rule only list and do Sunday ones that are over 1 Mil in pool."
_STATUS_WINDOWS = (("nightly", 3, 0, 3, 59, None), ("sunday", 11, 35, 12, 15, 6))
# When a SHOWDOWN board is re-checked for STATUS changes (Eastern): every
# night at 3:00, and Sunday 11:35-12:15 after the inactives post at 11:30.
# Owner: "let it run nightly to check ONLY for players changing their status
# ... yes Sunday before the games run rebuild it." The Sunday main slate's
# board no longer reads these: it runs on _CL_WEEK_WINDOWS below.

# The Sunday main slate's board (the Millionaires) is the better part of an
# hour of the PC (2,578 s on 2026-10-22, 180,000 worlds). It built the moment
# the slate posted and then on every name DraftKings dropped from the pool
# (each Out / IR through the week: 40 by Thursday of week 7), every nightly
# status move and every engine bump -- 8+ builds of week 7's board by
# Thursday. The owner, 2026-10-22: "the mega millions really doesnt need to
# be built until ... the games really start. which is at the end of the
# week, no reason to have it automatically run on like monday or tuesday."
# So on its own it builds once Saturday night and once after Sunday's
# inactives -- nothing else; any other time is a pick in the tab's Build on
# the PC. Mountain time (the owner's clock): (name, weekday Mon=0, from, to).
_CL_WEEK_WINDOWS = (("saturday night", 5, (18, 0), (23, 59)),)
# ... and after the inactives (posted 90 minutes before kickoff): from 85 to
# 40 minutes before the slate locks, ~9:35-10:20 am MT for a 1 pm ET Sunday.
# A full build (~43 min) started at the window's open lands ~40 minutes
# before lock; a late start runs the quick count (_cl_sims).
_CL_PREGAME_MIN = (85, 40)


def _tourney_requests(url, tok):
    """{dg: request} the owner queued from the tab and no board has answered
    yet (the server drops a request once a newer board arrives). A queue that
    did not answer is asked once more, and one that stayed silent is a failure
    the light shows: read as an empty queue it was only a console line."""
    rows = None
    for again in (True, False):
        try:
            rows = _api(url, tok, "/api/dfs/tourney/requests").get("requests") or []
            _job_result("Build queue")
            break
        except Exception as e:
            print(f"[vigil-pc] tourney: request queue unreadable ({type(e).__name__}: {e})")
            if again:
                time.sleep(2)
            else:
                _job_result("Build queue", e)
    if rows is None:
        return {}
    out = {}
    for r in rows:
        try:
            out[int(r.get("dg") or 0)] = r
        except (TypeError, ValueError):
            continue
    out.pop(0, None)
    return out


def _press_waiting(url, tok, kind=None):
    """Whether a Build the owner pressed (of `kind`, or any) waits and has not been tried yet. One the PC tried and could
    not build is tried again every cycle, but it holds nothing else back."""
    return any(not r.get("attempt") and (kind is None or (r.get("kind") or "classic") == kind)
               for r in _tourney_requests(url, tok).values())


def _build_ahead(url, tok, slates, now=None):
    """What goes before a showdown capture, in words, or None: a Build the owner pressed, or a classic slate's rebuild
    after the inactives. On Sunday 2026-12-20 the PC came back at about 7:45 am with his classic queued and saved
    single-game showdowns' inputs, five minutes each, until 8:32 before it read the queue; the captures are research
    and their lead window is four hours long."""
    if _press_waiting(url, tok):
        return "a Build is queued"
    main = _main_slate(slates)
    rows = [(int(main["draft_group_id"]), main)] if main else []
    done = _tourney_state().get("cl_windows") or {}
    for dg, sl in rows + _cl_after_inactives(slates, {d for d, _s in rows}, now=now):
        window = _cl_window_key(_dt_ts(sl.get("starts")), now=now) or ""
        if window.endswith(" pregame") and done.get(str(dg)) != window:
            return "a classic board's rebuild after the inactives is due"
    return None


def _notify(fn):
    """Email the owner that a simulation landed (notify.py: his own Gmail, from vigil-pc.cfg's "email" block; off
    without one). `fn(notify)` sends; nothing here ever raises into a build or prints his sign-in code."""
    try:
        import notify
        got = fn(notify)
        if got in ("sent", "failed", "capped"):
            print(f"[vigil-pc] email: {got}" + (" (ledgered NOTIFY-send)" if got == "failed" else ""))
        return got
    except Exception as e:
        print(f"[vigil-pc] email: skipped ({type(e).__name__})")
        return "failed"


_NBA_STORE_DONE = []      # the boards pass's simulated NBA stores, emailed after the sync that uploads them


def _nba_store_notify(res):
    """The boards pass's NBA store build: kept for its email when it actually simulated (a skip says why and sends
    nothing). The email goes from boards_main AFTER the boards sync uploads the store (`_mail_nba_stores`): sent from
    the builder it said "ready" for a store the server did not have yet, and an SMTP stall held every board's upload
    (Fable's review)."""
    if isinstance(res, dict) and not res.get("skipped"):
        _NBA_STORE_DONE.append(res)
    return res


def _mail_nba_stores():
    """Email each NBA store the last boards sync uploaded (called after `_sync_boards`)."""
    while _NBA_STORE_DONE:
        res = _NBA_STORE_DONE.pop(0)
        _notify(lambda N: N.nba_store(res))


def email_test():
    """`python3 pc_worker.py --email-test`: one test email through vigil-pc.cfg's "email" block, and what happened."""
    import notify
    c = notify.config()
    if c is None:
        print('[vigil-pc] email: off -- add an "email" block to vigil-pc.cfg (see vigil-pc.cfg.example): your Gmail '
              'address as "to" and the 16-character code from Google (Security > 2-Step Verification > app-specific '
              'codes) as "app_pass"')
        return 1
    got = notify.send("tourney", f"test:{time.time()}", "test email",
                      ["This is a test from your PC. Simulation emails are on."], cfg=c, sim="email test")
    # the reason, on the console: the PC's error ledger is local and nothing shows it (Fable's review). Gmail's
    # refusal names the account at most, never the code.
    print(f"[vigil-pc] email test: {got}" + (f" -- {notify.LAST_ERROR[0]}" if got == "failed" else ""))
    return 0 if got == "sent" else 1


def _report_attempt(url, tok, dg, req, why, kind="classic"):
    """Tell the server why a slate was not built this cycle
    (/api/dfs/tourney/attempt): one the owner queued (`req`, the request it
    was made against) or a build the PC's own schedule owed (`req` None,
    req_ts 0). The tab shows it beside the request or the slate, and the
    server's ledger keeps it (TOURN-attempt). A queued slate used to read
    "queued" and nothing more for days -- week 8's main slate, 2026-10-24 --
    and a scheduled build that failed left nothing at all ("the million nfl
    hasn't ran"). Best-effort; the build is tried again next cycle."""
    print(f"[vigil-pc] tourney {dg}: {'queued from the tab' if req else 'scheduled build'}, not built - {why}")
    try:
        _api(url, tok, "/api/dfs/tourney/attempt",
             data=json.dumps({"dg": int(dg), "req_ts": int((req or {}).get("ts") or 0),
                              "why": str(why)[:240], "kind": kind}).encode(),
             headers={"Content-Type": "application/json"}, timeout=30)
    except Exception as e:
        print(f"[vigil-pc] tourney {dg}: that report did not reach the server ({type(e).__name__}: {e})")
    if req or str(why).startswith("the build failed"):
        # the owner's own Build, or a crash: worth an email (after the report reached the server). A scheduled
        # slate's routine "nothing to build" is not.
        _notify(lambda N: N.build_failed(dg, why, req, kind))


def _tourney_state_path():
    import boardshare
    return os.path.join(os.path.dirname(boardshare._DIR), "tourney_state.json")


def _tourney_state():
    try:
        with open(_tourney_state_path()) as fh:
            return json.load(fh) or {}
    except (OSError, ValueError):
        return {}


def _tourney_state_save(state):
    try:
        with open(_tourney_state_path(), "w") as fh:
            json.dump(state, fh)
    except OSError as e:
        print(f"[vigil-pc] tourney: state not saved ({e})")


def _status_window_key():
    """The status-check window we are in right now, as a once-per-window
    key ('2026-09-13 sunday'), or None outside the windows."""
    import datetime
    try:
        from zoneinfo import ZoneInfo
        now = datetime.datetime.now(ZoneInfo("America/New_York"))
    except Exception:
        now = datetime.datetime.now()
    hm = (now.hour, now.minute)
    for name, h1, m1, h2, m2, wd in _STATUS_WINDOWS:
        if wd is not None and now.weekday() != wd:
            continue
        if (h1, m1) <= hm <= (h2, m2):
            return f"{now.date().isoformat()} {name}"
    return None


def _status_changed(board):
    """(changed, detail) -- the board's pivotal players re-read from Sleeper.
    A class change in either direction counts: playing -> questionable ->
    doubtful/out/dropped, and back."""
    import dfs_tourney
    old = board.get("status") or {}
    if not old:
        return False, "no status recorded"
    cur = dfs_tourney.status_classes(sorted(old))
    moved = [f"{nm} {old[nm]}->{cur.get(nm)}" for nm in sorted(old) if cur.get(nm) != old[nm]]
    return bool(moved), ", ".join(moved[:6]) + (" ..." if len(moved) > 6 else "")


def _classic_engine():
    import dfs_tourney
    return dfs_tourney.ENGINE


def _expected_engine(kind):
    """The semantic engine a board of this kind should carry. Classic and
    showdown version separately: a classic field-model change says nothing
    about a single-game board, and each rebuild is expensive enough (an hour
    against twenty minutes) that one shared number would spend the PC's
    evening on boards whose meaning never moved."""
    import dfs_tourney
    return dfs_tourney.SD_ENGINE if kind == "showdown" else dfs_tourney.ENGINE


# Minutes before kickoff, and the name of the window. A showdown board built
# on Thursday was being served at Sunday kickoff unchanged, because the only
# rebuild triggers were pool MEMBERSHIP and an explicit request -- neither of
# which fires for a price move, a demotion, or news. These windows make a
# refresh mandatory as lock approaches, at a cadence a twenty-minute build can
# actually keep: four hours out, two hours out, one hour out, and a last look
# ~25 minutes before kickoff.
_PRELOCK_WINDOWS = ((240, 121, "T-4h"), (120, 61, "T-2h"), (60, 26, "T-1h"), (25, 6, "T-25m"))


def _prelock_window(starts_ts, now_ts=None):
    """(window key, minutes to lock) for the pre-lock refresh window a slate
    is in right now, or (None, minutes). Outside every window the key is None
    and nothing is forced."""
    if not starts_ts:
        return None, None
    now = time.time() if now_ts is None else now_ts
    mins = (float(starts_ts) - now) / 60.0
    for hi, lo, name in _PRELOCK_WINDOWS:
        if lo <= mins <= hi:
            return name, mins
    return None, mins


def _rebuild_reason(board, pool_sig, req, state, dg, status_key, prelock_key=None):
    """(why to rebuild now or None, the once-per-window key this decision
    used or None).

    PURE: it reads state and never writes it. The window is consumed by the
    caller, and only after the outcome is known. It used to be stamped here,
    before the build was even attempted, so a build that then threw -- a DK
    timeout, a bad slate -- burned the window and the board sat unrebuilt
    until the next one. A failed rebuild is now retried on the next cycle."""
    if not board:
        return "no board yet", None
    kind = board.get("kind") or "classic"
    if (board.get("engine") or 0) < _expected_engine(kind):
        # an artifact with no engine stamp at all reads as 0 and rebuilds,
        # which is what every showdown board written before SD_ENGINE existed
        # should do rather than stay quietly authoritative
        return "engine updated", None
    if pool_sig and board.get("pool_sig") and board.get("pool_sig") != pool_sig:
        return "the DraftKings pool changed", None
    if req and (req.get("ts") or 0) > (board.get("built_ts") or 0):
        return "queued from the tab", None
    if prelock_key:
        done = state.get("prelock_checks", {})
        if done.get(str(dg)) != prelock_key:
            # mandatory: the board is remade on the pool and prices as they
            # stand, whether or not anything we can see has changed
            return f"pre-lock refresh ({prelock_key})", prelock_key
    if status_key:
        done = state.get("status_checks", {})
        if done.get(str(dg)) != status_key:
            changed, detail = _status_changed(board)
            print(f"[vigil-pc] tourney {dg}: status check ({status_key}): "
                  f"{'changed - ' + detail if changed else 'no change'}")
            # a clean "no change" still consumes the window; a rebuild
            # consumes it only once it has succeeded
            return (f"status changed: {detail}" if changed else None), status_key
    return None, None


def _consume_window(state, dg, key, kind="status_checks"):
    """Mark a once-per-window check done. Called only after the outcome is
    known: a successful build, or a look that found nothing to do."""
    if not key:
        return
    state.setdefault(kind, {})[str(dg)] = key
    _tourney_state_save(state)


def _tourney_resave(name, board, url, tok):
    """A board that is current but was written by an older dfs_tourney: save
    it again through dfs_tourney.plain and ship it, without rebuilding. The
    first classic board (2026-09-10) carried numpy scalars the server could
    not unpickle (BOARD-read x41 while the tab said "not built yet"); the
    72-minute build itself was fine, so the fix is a re-save, one PC cycle
    after the pull. Returns whether it re-saved."""
    import boardshare
    import dfs_tourney
    if (board.get("version") or 0) >= dfs_tourney.VERSION:
        return False
    fresh = dfs_tourney.plain(board)
    fresh["version"] = dfs_tourney.VERSION
    boardshare.put(name, fresh)
    print(f"[vigil-pc] {name}: re-saved for the server "
          f"(artifact v{board.get('version') or 0} -> v{dfs_tourney.VERSION}, no rebuild)")
    _ship_boards(url, tok)
    return True


def _main_slate(slates):
    """The Sunday main slate (dk.main_slate, the rule the tab's "built
    automatically" entry reads too): an untagged classic slate of eight-plus
    games within the next eight days, the NEAREST week's -- the most games
    across weeks picked next Sunday's slate from 2026-10-24 on, and week 7's
    Millionaire board was never rebuilt. Epochs on both sides: DraftKings'
    lobby string is EASTERN, and the old comparison set it against this PC's
    naive local clock (Mountain), so a main slate stayed "upcoming" until six
    hours after kickoff."""
    import dk
    return dk.main_slate(slates, now=time.time())


def _sd_pool_sig(slate):
    """Showdown's signature: prices and status included (dfs_tourney
    .pool_sig_rich). Classic stays on the names-only signature on purpose --
    an hour of rebuild for a price tweak is a bad trade there and a good one
    here, where the build is twenty minutes and the price decides the
    affordable universe."""
    import dfs_tourney
    return dfs_tourney.pool_sig_rich(slate["csv"])


def _dt_ts(starts):
    """A slate's kickoff as epoch seconds, or None."""
    import dfs_tourney
    return dfs_tourney._iso_ts(starts)


def _pool_sig(slate):
    """The board's pool signature (dfs_tourney.pool_sig): playable names only."""
    import dfs_tourney
    return dfs_tourney.pool_sig(slate["csv"])



def _cl_window_key(starts_ts, now=None):
    """The scheduled window the Sunday main slate's board is in right now, as
    a once-per-window key ('2026-10-24 saturday night'), or None. Only ahead
    of the slate's lock: a window after it builds nothing."""
    import datetime
    now = time.time() if now is None else now
    if starts_ts is not None and now >= float(starts_ts):
        return None
    if starts_ts is not None:
        mins = (float(starts_ts) - now) / 60.0
        if _CL_PREGAME_MIN[1] <= mins <= _CL_PREGAME_MIN[0]:
            lock_day = datetime.datetime.fromtimestamp(float(starts_ts), _mt_zone()).date()
            return f"{lock_day.isoformat()} pregame"
    t = datetime.datetime.fromtimestamp(now, _mt_zone())
    for name, wd, lo, hi in _CL_WEEK_WINDOWS:
        if t.weekday() == wd and lo <= (t.hour, t.minute) <= hi:
            return f"{t.date().isoformat()} {name}"
    return None


def _fresh_kw(window):
    """build_nfl_classic's `fresh_inputs` for a build in the 85-40-minute pre-lock window (_cl_window_key's
    "<date> pregame"), else nothing -- the call is then production's, unchanged. The owner, 2026-11-27: "The
    pre-lock refresh must always fetch current information": a build after the inactives never resumes on
    inputs a restart froze earlier (build_ckpt.inputs_usable holds every other build to the inactives too)."""
    return {"fresh_inputs": True} if (window or "").endswith(" pregame") else {}


def _mt_zone():
    """Mountain time; the PC's own clock (it is in Mountain) when the tz
    database is missing."""
    try:
        import clock
        return clock.MT
    except Exception as e:
        print(f"[vigil-pc] no Mountain tz ({type(e).__name__}: {e}) - using the local clock")
        return None


def _cl_after_inactives(slates, have, now=None):
    """[(dg, slate)]: the classic slates besides the Sunday main one that this PC has already built a board for -- the
    owner asked for it: nothing builds one on its own -- and that are in their own 85-40 minutes before lock. They are
    rebuilt once after the inactives, as the main slate is (_cl_rebuild_reason's window). Until 2026-12-25 only the main
    slate was: Christmas's three games would have gone to lock on the morning's statuses unless he pressed Build again
    inside those 45 minutes. A board is looked for only inside the window (a file time, never opened)."""
    import boardshare
    out = []
    for sl in slates or []:
        if sl.get("contest_type") != 21 or (sl.get("games") or 0) < 2 or not sl.get("draft_group_id"):
            continue
        dg = int(sl["draft_group_id"])
        st = _dt_ts(sl.get("starts"))
        if dg in have or st is None or not (_cl_window_key(st, now=now) or "").endswith(" pregame"):
            continue
        if boardshare.mtime(f"cl_tourney_nfl_{dg}"):
            out.append((dg, sl))
    return out


def _cl_started(state, dg, window):
    """Mark a classic build under way in the state file. Only this process dying leaves the mark behind (the terminal
    closed, a power cut): every end of a build takes it off (_cl_ended)."""
    state.setdefault("cl_started", {})[str(dg)] = {"window": window, "ts": time.time()}
    _tourney_state_save(state)


def _cl_ended(state, dg):
    """Take the mark off: the build landed, failed or had nothing to build."""
    if (state.get("cl_started") or {}).pop(str(dg), None) is not None:
        _tourney_state_save(state)


def _cl_left_over(state, dg, starts_ts, board, now=None):
    """The scheduled window whose build of this slate the PC was closed in the middle of, or None. On Saturday
    2026-12-19 the owner closed the terminal 14 minutes into the Saturday-night build and opened it again on Sunday
    morning: the window had passed, so nothing went back to it and there was no board until 10:21, after the inactives.
    It is finished as soon as the PC is back, while a full build and ten minutes still fit before the slate's own
    after-the-inactives window opens (that build is coming anyway, on newer news)."""
    window = ((state.get("cl_started") or {}).get(str(dg)) or {}).get("window")
    if not window or starts_ts is None:
        return None
    now = time.time() if now is None else now
    room = float(starts_ts) - now - _CL_PREGAME_MIN[0] * 60
    return window if room > _cl_full_estimate(board) + 600 else None


def _cl_rebuild_reason(board, req, state, dg, window):
    """Why the main slate's board builds now, or None: a press of Build on
    the PC newer than the board, or a scheduled window not yet built in
    (_CL_WEEK_WINDOWS). No board, a dropped player, a status move or an
    engine bump no longer builds it on its own."""
    if req and (req.get("ts") or 0) > ((board or {}).get("built_ts") or 0):
        return "queued from the tab"
    if window and state.get("cl_windows", {}).get(str(dg)) != window:
        return f"scheduled ({window})"
    return None


def _slate_label(sl, dg):
    """A slate as the terminal's banner names it: "KC @ LAR showdown", "Sunday main (9 games)", or the id."""
    sl = sl or {}
    if sl.get("matchup"):
        return f"{sl['matchup']} showdown (draft group {dg})"
    g = sl.get("games")
    return f"{sl.get('tag') or 'classic'} slate, {g} games (draft group {dg})" if g else f"draft group {dg}"


def _build_banner(why, what, sl, dg):
    """The terminal's banner over a tournament build: "Requested build" for a Build pressed on the tab,
    "Schedule build" for one the PC's own rules started (pcstamp.KINDS), the slate and the reason under it."""
    pcstamp.banner("request" if _requested_by(why) == "PC request" else "schedule",
                   [f"{what}: {_slate_label(sl, dg)}", f"why: {why}"])


def _requested_by(why):
    """Who asked for a build, as the tab says it: the owner's Build on the PC
    ("PC request") or the PC's own rules ("Schedule"). The owner,
    2026-10-22: "add a 'Build requested by -' ... PC request and Schedule?
    That way we know whats building it." """
    return "PC request" if why == "queued from the tab" else "Schedule"


def _cl_full_estimate(board):
    """Seconds a full-world classic build takes on this PC: the last board's
    own time when it was a full build, else its stages scaled -- the sims by
    the worlds simulated (3x), the scoring and portfolio passes by the worlds
    scored (4x), the rest (best lineups on the 20,000 generation worlds, the
    field, the candidates) unchanged."""
    t = (board or {}).get("timings") or {}
    sims = (board or {}).get("sims")
    if not t.get("total_s") or t.get("resumed"):     # a resumed build's times are not a build's (_stamp_profile)
        return float(_CL_FULL_GUESS_S)
    if sims == _CL_SIMS_FULL:
        return float(t["total_s"])
    if sims != _CL_SIMS_QUICK:
        return float(_CL_FULL_GUESS_S)
    grow = t.get("sims_s", 0.0) + t.get("score_s", 0.0) + t.get("portfolio_s", 0.0)
    fixed = float(t["total_s"]) - grow
    return fixed + 3.0 * t.get("sims_s", 0.0) + 4.0 * (t.get("score_s", 0.0) + t.get("portfolio_s", 0.0))


def _cl_sims(start_ts, board, now=None, picked=False):
    """Worlds for this classic build: the full count unless the slate's first
    kickoff is nearer than a full build takes plus ten minutes, when the old
    count runs so the board still lands before lock. A `picked` build (the
    player picker's) adds a second solve the size of the first, so the plain
    board's `optimal_s` is added to the estimate (Fable R5)."""
    if start_ts is None:
        return _CL_SIMS_FULL
    now = time.time() if now is None else now
    est = _cl_full_estimate(board) + (float(((board or {}).get("timings") or {}).get("optimal_s") or 0.0)
                                      if picked else 0.0)
    return _CL_SIMS_FULL if start_ts - now > est + 600 else _CL_SIMS_QUICK


def _mem_watch():
    """A memprobe.Watch for one build, or None when it cannot start (it never stops a build)."""
    try:
        import memprobe
        return memprobe.Watch()
    except Exception as e:
        import errlog
        errlog.note("PCMEM-watch", e)
        return None


def _mem_stop(mem):
    """Stop a build's Watch with no report: the builder returned nothing, so there is no board to stamp and no
    build to measure. Without it every refused build left a thread reading the machine's memory once a second
    until the process exited (found 2026-11-29: the picker guard's refused builds left eight running, and one
    raced memprobe's own guard)."""
    if mem is None:
        return
    try:
        mem.stop()
    except Exception as e:
        import errlog
        errlog.note("PCMEM-stop", e)


def _mem_report(url, tok, art, prof, mem, dg, kind, error=None):
    """The build's measured memory (memprobe) beside pc_profiles' estimate for it: stamped on the board as
    `memory` and posted once to /api/pc/bench as a "build_memory" report, so the owner's real builds test the
    memory model the profiles choose by (research/hp_memory.py fitted it on a synthetic slate here). Never
    raises: a build stands whatever this does."""
    if mem is None:
        return
    try:
        got = mem.stop()
        if prof is not None:
            import pc_profiles
            pl, co, ca = pc_profiles._board_shape(art)
            got["estimate_gb"] = round(pc_profiles.memory_gb(prof, pl, co, ca, ram_gb=_ram_gb()), 1)
            got["profile"] = prof.get("name")
        if isinstance(art, dict):
            art["memory"] = got
            got["worlds"] = art.get("sims")
            got["players"] = len(art.get("players") or ())
        rep = {"kind": "build_memory", "real_data": True, "results": [dict(got, dg=int(dg), build=kind,
                                                                        error=error, ts=int(time.time()))]}
        _api(url, tok, "/api/pc/bench", data=json.dumps(rep).encode(), headers={"Content-Type": "application/json"},
             timeout=30)
    except Exception as e:
        import errlog
        errlog.note("PCMEM-report", e)


def _stamp_profile(art, prof):
    """The profile a classic board ran, the one asked for and why they differ
    (pc_profiles.stamp), on the board -- so research can compare boards by the
    worlds behind them. A showdown board (prof None) carries none: its counts
    are not a profile's."""
    if not isinstance(art, dict):
        return
    if ((art.get("checkpoint") or {}).get("resumed")) and isinstance(art.get("timings"), dict):
        # a resumed build's stage times are the restart's, not a build's: the
        # next build's time estimate (_cl_full_estimate, pc_profiles.estimate_s)
        # must not be scaled from them
        art["timings"]["resumed"] = True
    if prof is None:
        return
    import pc_profiles
    art["profile"] = pc_profiles.stamp(prof, sims=art.get("sims"))


def _ckpt_landed(art):
    """The board stands on disk: its build's checkpoint goes (build_ckpt).
    Never raises -- a checkpoint left behind is pruned by age and size."""
    try:
        import build_ckpt
        build_ckpt.landed(art)
    except Exception as e:
        import errlog
        errlog.note("CKPT-landed", e)


def _split_picked(wanted):
    """({dg: request} the player picker made, {dg: request} plain). A picked
    request is the owner's Build of the `_pick` board: the automatic paths
    (_rebuild_reason, _cl_rebuild_reason, the showdown `soon` list, the
    scheduled windows) never see it, so it can neither trigger the automatic
    board's rebuild nor consume a window (Fable M5)."""
    return ({dg: r for dg, r in wanted.items() if r.get("pick")},
            {dg: r for dg, r in wanted.items() if not r.get("pick")})


def _pick_mode(pick):
    """(eligibility mode or None, the pick without it -- None when it set nothing else). The mode is the tab's
    selector (dfs_eligibility, experimental); the builders' own pick never sees the key."""
    if not pick or not pick.get("mode"):
        return None, pick
    rest = {k: v for k, v in pick.items() if k != "mode"}
    if not any(rest.get(k) for k in ("exclude", "force", "captain", "rules", "portfolio", "prefs")):
        rest = None
    return pick["mode"], rest


def _attach_pref_shares(pick, plain):
    """The pick with the AUTOMATIC board's defense / kicker best-lineup shares attached to its preferences, for
    the "only where the model strongly supports it" mode (nfl_dfs.pref_shares); the pick unchanged when it
    reads none, or when there is no automatic board (the build then refuses, naming the rule). Always the
    board's own figures: whatever `shares` a request carried is replaced, never trusted."""
    pf = (pick or {}).get("prefs")
    if not pf or "model" not in (pf.get("dst"), pf.get("k")):
        return pick
    import nfl_dfs
    shares = nfl_dfs.pref_shares(plain)
    return dict(pick, prefs=dict({k: v for k, v in pf.items() if k != "shares"}, **({"shares": shares} if shares else {})))


def _stamp_prefs_compare(art, pick, plain):
    """The cost of a picked tournament board's defense / kicker preferences against the automatic board
    (nfl_dfs.prefs_compare), on the board as `prefs_compare`. Display only; never raises."""
    if not (pick or {}).get("prefs") or not isinstance(art, dict):
        return
    try:
        import nfl_dfs
        art["prefs_compare"] = nfl_dfs.prefs_compare(art, plain)
    except Exception as e:
        import errlog
        errlog.note("PREFS-compare", e)


_PICK_RETRY_S = 6 * 3600     # a refused picked Build is tried again this often, or at once on a new press


def _picked_builds(url, tok, kind, picked, listed):
    """Build the player picker's board for every picked request of `kind`
    (classic | showdown) whose `_pick` board is older than the request, the
    oldest first -- requests before the schedule, which then builds the
    automatic board on its own reasons (R4). `listed` is {dg: lobby row}.

    A press the builder REFUSED with a picker refusal ("player picker: ...") is
    tried again only every _PICK_RETRY_S -- or half the time left to lock when
    that is sooner -- or at once when the owner presses Build again (a new
    request ts): most picker refusals come after the slate's simulation ("no
    candidate lineup holds your picks" after most of a classic build), and
    every cycle repeated one ahead of the scheduled boards (round-2 review). A
    Tuesday's "no projection" can heal, so it is retried, rarely. Any other
    refusal (a roster lookup down, no pool posted yet) and a crash are tried
    again next cycle, as the plain builds are: six hours of a Sunday morning's
    outage would have held the pick past lock (round-3 review)."""
    import boardshare
    import dfs_tourney
    import nfl_dfs
    pre = "cl" if kind == "classic" else "sd"
    state = _tourney_state()
    refused = state.setdefault("pk_refused", {})
    gone = [k for k in refused if int(k) not in {int(d) for d in picked}]
    for k in gone:
        del refused[k]                  # its request is gone (built, cancelled, past lock): so is its refusal
    if gone:
        _tourney_state_save(state)
    for dg, req in sorted(picked.items(), key=lambda kv: kv[1].get("ts") or 0):
        if req.get("kind") != kind:
            continue
        name = f"{pre}_tourney_nfl_{dg}_pick"
        board, _age = boardshare.get(name, None)
        if board and (board.get("built_ts") or 0) >= (req.get("ts") or 0):
            continue
        sl = listed.get(dg)
        if sl is None:
            _report_attempt(url, tok, dg, req, "DraftKings no longer lists this slate (locked or pulled)", kind=kind)
            continue
        st = _dt_ts(sl.get("starts"))
        if st is not None and st < time.time() - 30 * 60:
            _report_attempt(url, tok, dg, req, "this slate has kicked off (no board after lock)", kind=kind)
            continue
        if kind == "showdown":
            # the plain path's own showdown rules (Fable's build review, M3): a picked request on a slate nine
            # days out used to fetch, simulate an unprojected week and refuse, every cycle
            if sl.get("games") != 1 or sl.get("contest_type") != 96 or st is None:
                _report_attempt(url, tok, dg, req, "not a one-game showdown slate, or its start is unreadable",
                                kind=kind)
                continue
            if st > time.time() + 8 * 86400:
                _report_attempt(url, tok, dg, req, "more than eight days out: a showdown is built in its last "
                                "eight days", kind=kind)
                continue
        last = refused.get(str(dg)) or {}
        if last.get("ts") == int(req.get("ts") or 0):
            wait = _PICK_RETRY_S if st is None else min(_PICK_RETRY_S, max(600.0, (st - time.time()) / 2.0))
            if time.time() - (last.get("at") or 0) < wait:
                continue                # this press was refused; its refusal already shows beside the request
        try:
            pick = nfl_dfs.pick_parse(req.get("pick"))
        except ValueError as e:
            _report_attempt(url, tok, dg, req, f"player picker: {e}", kind=kind)
            continue
        # the eligibility mode the tab's selector set (experimental; only ever on this picked path -- every
        # scheduled build stays conservative); a pick that set nothing else builds with no player pick
        elig, pick = _pick_mode(pick)
        plain_pref, _a = boardshare.get(f"{pre}_tourney_nfl_{dg}", None)
        pick = _attach_pref_shares(pick, plain_pref)
        why = "queued from the tab with the player picker" + (f" (eligibility: {elig}, experimental)" if elig else "")
        _yield_point(f"{kind} board {dg} (your picks) - requested by PC request: {why}")
        pcstamp.banner("request", [f"{kind} board with your picks: {_slate_label(listed.get(dg), dg)}", f"why: {why}"])
        t0 = time.time()
        mem = _mem_watch()
        try:
            prof = None
            if kind == "classic":
                plain, _a = boardshare.get(f"cl_tourney_nfl_{dg}", None)
                # the plain board's profile rule, so a picked build at the same
                # count reads the plain board's cached worlds; no scheduled
                # window here (a press is the owner's, whenever it comes) but
                # the pre-lock minutes still run standard
                pk_window = _cl_window_key(st)
                prof = _cl_profile(st, plain, pk_window, picked=True)
                if prof["name"] != "standard":
                    import pc_profiles
                    print(f"[vigil-pc] tourney {dg}: profile {prof['name']} - {prof['why']}")
                    art = dfs_tourney.build_nfl_classic(dg, min_pool=_CL_MIN_POOL, log=print, pick=pick,
                                                        eligibility=elig, **pc_profiles.build_kwargs(prof),
                                                        **_fresh_kw(pk_window))
                else:
                    art = dfs_tourney.build_nfl_classic(dg, min_pool=_CL_MIN_POOL, n_sims=_cl_sims(st, plain, picked=True),
                                                        log=print, pick=pick, eligibility=elig, **_fresh_kw(pk_window))
            else:
                art = dfs_tourney.build_nfl_showdown(dg, n_sims=60000, log=print, pick=pick, eligibility=elig)
        except Exception as e:
            _mem_report(url, tok, None, None, mem, dg, f"{kind} picked", f"{type(e).__name__}: {e}")
            print(f"[vigil-pc] tourney {dg}: picked build failed ({type(e).__name__}: {e})")
            _report_attempt(url, tok, dg, req, f"the picked build failed ({type(e).__name__}: {e})", kind=kind)
            continue
        if not art:
            _mem_stop(mem)
            why_r = dfs_tourney.last_refusal() or "nothing to build"
            _report_attempt(url, tok, dg, req, why_r, kind=kind)
            if why_r.startswith("player picker:"):
                refused[str(dg)] = {"ts": int(req.get("ts") or 0), "at": int(time.time())}
                _tourney_state_save(state)
            continue
        art["requested_by"] = {"by": "PC request (picked)", "why": why}
        _stamp_prefs_compare(art, pick, plain_pref)
        _stamp_profile(art, prof)
        _mem_report(url, tok, art, prof, mem, dg, f"{kind} picked")
        boardshare.put(name, art)
        _ckpt_landed(art)
        print(f"[vigil-pc] tourney {dg}: picked {kind} board done in {time.time() - t0:.0f}s")
        _ship_boards(url, tok)
        _notify(lambda N: N.board_ready(art, dg, secs=time.time() - t0, picked=True))


def _task_classic_tourney(url, tok):
    """The classic-slate tournament (dfs_tourney.build_nfl_classic) for the
    Sunday main slate against its seven-figure contests, plus any classic
    slate queued from the tab. Built here (numpy, the exact best lineup of
    20,000 worlds, a 300,000-lineup field; the better part of an hour) and
    shipped as a board the tab serves."""
    import boardshare
    import dfs_tourney
    import dk
    if not dfs_tourney.available():
        return
    try:
        slates = dk.slates("nfl") or []
    except Exception as e:
        print(f"[vigil-pc] classic tourney: DK lobby failed ({type(e).__name__}: {e})")
        return
    picked, wanted = _split_picked(_tourney_requests(url, tok))
    _picked_builds(url, tok, "classic", picked,
                   {int(sl["draft_group_id"]): sl for sl in slates if sl.get("draft_group_id")})
    todo = []
    main = _main_slate(slates)
    if main:
        todo.append((int(main["draft_group_id"]), main))
    late = _cl_after_inactives(slates, {d for d, _sl in todo})
    todo += late
    late = {d for d, _sl in late} - set(wanted)
    by_dg = {int(sl["draft_group_id"]): sl for sl in slates if sl.get("draft_group_id")}
    for dg, r in sorted(wanted.items(), key=lambda kv: kv[1].get("ts") or 0):
        if r.get("kind") != "classic":
            continue
        if dg not in by_dg:
            _report_attempt(url, tok, dg, r, "DraftKings no longer lists this slate (locked or pulled)")
        elif dg not in [d for d, _ in todo]:
            todo.insert(0, (dg, by_dg[dg]))
    if not todo:
        return
    state = _tourney_state()
    for dg, sl in todo:
        name = f"cl_tourney_nfl_{dg}"
        # whether a build is owed first, then DraftKings' pool: a failure is
        # then always one of an owed build, reported as the request's or the
        # schedule's (wanted.get(dg) None)
        board, age = boardshare.get(name, None)
        window = _cl_window_key(_dt_ts(sl.get("starts")))
        if dg in late and not (window or "").endswith(" pregame"):
            window = None               # its minutes ran out behind a longer build; Saturday night is the main slate's
        left = None if window else _cl_left_over(state, dg, _dt_ts(sl.get("starts")), board)
        window = window or left
        why = _cl_rebuild_reason(board, wanted.get(dg), state, dg, window)
        if left and why and _requested_by(why) != "PC request":
            why = f"{why}: the PC was closed during it, finishing it now"
        if why is None:
            if board is None:
                print(f"[vigil-pc] classic tourney {dg} ({sl.get('games')} games): not built - "
                      f"it builds Saturday night and after Sunday's inactives, or on a Build from the tab")
            elif not _tourney_resave(name, board, url, tok):
                print(f"[vigil-pc] classic tourney {dg} ({sl.get('games')} games): current ({age/60:.0f} min old)")
            continue
        try:
            slate = dk.slate_for("nfl", draft_group_id=dg)
        except Exception as e:
            print(f"[vigil-pc] classic tourney {dg}: slate failed ({type(e).__name__}: {e})")
            _report_attempt(url, tok, dg, wanted.get(dg), f"DraftKings' player pool did not load ({type(e).__name__})")
            continue
        if not slate:
            _report_attempt(url, tok, dg, wanted.get(dg), "DraftKings has no player pool posted for this slate yet")
            continue
        _yield_point(f"classic board {dg} ({sl.get('games')} games) - requested by {_requested_by(why)}: {why}")
        _build_banner(why, "classic board", sl, dg)
        _cl_started(state, dg, window)
        t0 = time.time()
        mem = _mem_watch()              # what the build really holds, stamped beside the estimate
        prof = None
        try:
            # a left-over build must be done before the after-the-inactives window opens, not just before lock
            due = _dt_ts(sl.get("starts"))
            due = due - _CL_PREGAME_MIN[0] * 60 if left and due is not None else due
            n_sims = _cl_sims(due, board)
            # the build profile (vigil-pc.cfg "profile"; pc_profiles): standard
            # -- every PC with no such key -- is the call below, unchanged
            prof = _cl_profile(due, board, window)
            fresh = _fresh_kw(window)       # the pre-lock rebuild: always current information
            if prof["name"] != "standard":
                import pc_profiles
                print(f"[vigil-pc] classic tourney {dg}: profile {prof['name']} "
                      f"({pc_profiles.n_sims(prof):,} worlds, a {prof['field']:,} field) - {prof['why']}")
                art = dfs_tourney.build_nfl_classic(dg, min_pool=_CL_MIN_POOL, log=print,
                                                    **pc_profiles.build_kwargs(prof), **fresh)
            else:
                if prof["requested"] != "standard":
                    print(f"[vigil-pc] classic tourney {dg}: profile standard, not {prof['requested']} - {prof['why']}")
                print(f"[vigil-pc] classic tourney {dg}: {n_sims:,} worlds")
                art = dfs_tourney.build_nfl_classic(dg, min_pool=_CL_MIN_POOL, n_sims=n_sims, log=print, **fresh)
        except Exception as e:
            # the window is NOT consumed: a failed build is retried next cycle while its window is open
            _cl_ended(state, dg)
            _mem_report(url, tok, None, prof, mem, dg, "classic", f"{type(e).__name__}: {e}")
            print(f"[vigil-pc] classic tourney {dg}: failed ({type(e).__name__}: {e})")
            _report_attempt(url, tok, dg, wanted.get(dg), f"the build failed ({type(e).__name__}: {e})")
            continue
        if not art:
            _cl_ended(state, dg)
            _mem_stop(mem)
            why_not = dfs_tourney.last_refusal() or "nothing to build"
            print(f"[vigil-pc] classic tourney {dg}: nothing to build ({why_not})")
            _report_attempt(url, tok, dg, wanted.get(dg), why_not)
            continue
        art["requested_by"] = {"by": _requested_by(why), "why": why}
        _stamp_profile(art, prof)
        _mem_report(url, tok, art, prof, mem, dg, "classic")
        boardshare.put(name, art)
        _ckpt_landed(art)
        # consumed only now the build stands, whatever started it: a Build
        # pressed inside a window is that window's build
        _consume_window(state, dg, window, kind="cl_windows")
        _cl_ended(state, dg)
        print(f"[vigil-pc] classic tourney {dg}: done in {time.time() - t0:.0f}s, "
              f"{art['candidates']:,} candidates x {art['worlds']:,} worlds, "
              f"{len(art['contests'])} contest(s)")
        _ship_boards(url, tok)
        _notify(lambda N: N.board_ready(art, dg, secs=time.time() - t0))


def _task_showdown_tourney(url, tok):
    """The DFS tournament (dfs_tourney) for the primetime NFL showdown
    slates: every legal lineup scored in every one of 60,000 simulated games
    against a weighted field, ranked by how often it wins. Built here
    because it is a desktop's job (numpy, a few gigabytes, minutes), and
    shipped as a board the tab serves; the server never computes it.

    Builds: every showdown slate in the next eight days whose richest
    contest clears _SD_MIN_POOL, plus anything the owner queued from the
    tab (requests first). Rebuilds only when the DraftKings pool changes (a
    scratch, a price) or a request is newer than the board -- never on age:
    the sims do not get better by being re-drawn.

    Boards are synced HERE, before the first build and after each one, not
    only at the cycle's end: the first NE @ SEA board (1,241s to build,
    2026-09-09) sat on this disk through the next slate's 25-minute build
    and the deep task, and reached the tab after kickoff. A board finished
    in a cycle that was killed before its upload ships on the next start."""
    import boardshare
    import dfs_tourney
    import dk
    if not dfs_tourney.available():
        print("[vigil-pc] tourney: numpy missing - pip install -r requirements-pc.txt")
        return
    try:
        slates = dk.slates("nfl") or []
        contests = dk.contests("nfl") or []
    except Exception as e:
        print(f"[vigil-pc] tourney: DK lobby failed ({type(e).__name__}: {e})")
        return
    pool_by_dg = {}
    for c in contests:
        dg = c.get("draft_group_id")
        pool_by_dg[dg] = max(pool_by_dg.get(dg, 0.0), float(c.get("prize_pool") or 0))
    picked, wanted = _split_picked(_tourney_requests(url, tok))
    _picked_builds(url, tok, "showdown", picked,
                   {int(sl["draft_group_id"]): sl for sl in slates if sl.get("draft_group_id")})
    now = time.time()
    soon, small = [], 0
    for sl in slates:
        if sl.get("games") != 1 or sl.get("contest_type") != 96:
            continue                        # showdown captain-mode slates only
        # Epoch on both sides (see _main_slate): the lobby string is Eastern,
        # and against this PC's Mountain clock a showdown that had kicked off
        # stayed buildable for two and a half hours.
        st = _dt_ts(sl.get("starts"))
        if st is None:
            continue
        if not (now - 30 * 60 <= st <= now + 8 * 86400):
            continue                        # a slate that has kicked off is a post-mortem, not a build
        dg = int(sl["draft_group_id"])
        if dg in wanted:
            soon.append((0, wanted[dg].get("ts") or 0, st, sl))     # requests first
        elif pool_by_dg.get(dg, 0.0) >= _SD_MIN_POOL:
            soon.append((1, 0, st, sl))
        else:
            small += 1
    soon.sort(key=lambda x: (x[0], x[1], x[2]))
    taken = {int(x[3]["draft_group_id"]) for x in soon}
    listed = {int(sl["draft_group_id"]): sl for sl in slates if sl.get("draft_group_id")}
    for dg, r in wanted.items():
        if r.get("kind") != "showdown" or dg in taken:
            continue
        st = _dt_ts(listed[dg].get("starts")) if dg in listed else None
        _report_attempt(url, tok, dg, r,
                        "DraftKings no longer lists this slate (locked or pulled)" if dg not in listed
                        else "this game has kicked off (no board after lock)" if st is not None and st < now - 30 * 60
                        else "more than eight days out: a showdown is built in its last eight days"
                        if st is not None and st > now + 8 * 86400
                        else "not a one-game showdown slate, or its start is unreadable", kind="showdown")
    if small:
        print(f"[vigil-pc] tourney: {small} showdown slate(s) under ${_SD_MIN_POOL:,} pool "
              "skipped (the tab's Build button queues any of them)")
    if soon:
        _ship_boards(url, tok)
    state = _tourney_state()
    status_key = _status_window_key()
    for _pri, _rts, _st, sl in soon:
        dg = int(sl["draft_group_id"])
        name = f"sd_tourney_nfl_{dg}"
        if dg not in wanted and _st - time.time() > _SD_BEFORE_PRESS_S and _press_waiting(url, tok, "classic"):
            print(f"[vigil-pc] tourney {dg} {sl.get('tag') or ''}: after the classic board you queued")
            continue                          # the schedule's own: its windows are not consumed, the next look builds it
        try:
            slate = dk.slate_for("nfl", draft_group_id=dg)
        except Exception as e:
            print(f"[vigil-pc] tourney {dg}: slate failed ({type(e).__name__}: {e})")
            if dg in wanted:
                _report_attempt(url, tok, dg, wanted[dg], f"DraftKings' player pool did not load ({type(e).__name__})",
                                kind="showdown")
            continue
        if not slate:
            if dg in wanted:
                _report_attempt(url, tok, dg, wanted[dg], "DraftKings has no player pool posted for this slate yet",
                                kind="showdown")
            continue
        cur, age = boardshare.get(name, None)
        # showdown reads the price- and status-sensitive signature, and its
        # own pre-lock refresh windows
        pl_key, mins_left = _prelock_window(_dt_ts(sl.get("starts")))
        why, window = _rebuild_reason(cur, _sd_pool_sig(slate), wanted.get(dg), state, dg,
                                      status_key, prelock_key=pl_key)
        if why is None:
            _consume_window(state, dg, window)
            if pl_key:
                _consume_window(state, dg, pl_key, kind="prelock_checks")
            if not _tourney_resave(name, cur, url, tok):
                left = "" if mins_left is None else f", {mins_left:.0f} min to lock"
                print(f"[vigil-pc] tourney {dg} {sl.get('tag') or ''}: current ({age/60:.0f} min old{left})")
            continue
        _yield_point(f"showdown board {dg} {sl.get('tag') or ''}".strip()
                     + f" - requested by {_requested_by(why)}: {why}")
        _build_banner(why, "showdown board (60,000 worlds)", sl, dg)
        t0 = time.time()
        try:
            art = dfs_tourney.build_nfl_showdown(dg, n_sims=60000, log=print)
        except Exception as e:
            # neither window is consumed: the refresh is owed again next cycle
            print(f"[vigil-pc] tourney {dg}: failed ({type(e).__name__}: {e})")
            _report_attempt(url, tok, dg, wanted.get(dg), f"the build failed ({type(e).__name__}: {e})",
                            kind="showdown")
            continue
        if not art:
            why_not = dfs_tourney.last_refusal() or "nothing to build"
            print(f"[vigil-pc] tourney {dg}: nothing to build ({why_not})")
            _report_attempt(url, tok, dg, wanted.get(dg), why_not, kind="showdown")
            continue
        art["requested_by"] = {"by": _requested_by(why), "why": why}
        boardshare.put(name, art)
        _consume_window(state, dg, window)
        if pl_key:
            _consume_window(state, dg, pl_key, kind="prelock_checks")
        print(f"[vigil-pc] tourney {dg}: done in {time.time() - t0:.0f}s, "
              f"{art['lineups_legal']:,} lineups x {art['worlds']:,} worlds"
              + ("" if art.get("mins_before_lock") is None
                 else f", {art['mins_before_lock']} min before lock"))
        _ship_boards(url, tok)
        _notify(lambda N: N.board_ready(art, dg, secs=time.time() - t0))


# One standings pass at a time on this PC: the cycle's and the watcher's (watch_main) both read the deep
# store's index, add to it and write it back, so two at once could drop a contest. The lock is the OPERATING
# SYSTEM's, held on an open handle (msvcrt on Windows, flock elsewhere): a pass killed mid-run -- an update's
# terminate() or a closed vigil-pc.bat window, neither of which runs a `finally` -- releases it with its process.
# (Fable's review of the first version, a lock FILE that lapsed after three hours: every watcher start reads the
# folder within 30 s, and an update landing inside that read would have stopped all intake for three hours.)
def _standings_lock_path():
    return os.path.join(os.environ.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache"), "standings.lock")


def _standings_lock():
    """Take the standings lock: the open handle that holds it, or None while another pass holds it."""
    path = _standings_lock_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fh = open(path, "a+b")
    except OSError as e:
        print(f"[vigil-pc] standings lock not taken ({e}) - skipping this pass")
        return None
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)     # one byte; Windows may lock past the end
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fh
    except OSError:
        fh.close()                               # held by another pass (or another process of ours)
        return None


def _standings_unlock(fh):
    """Release the lock (closing the handle releases it too; the unlock first is Windows' good manners)."""
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError as e:
        print(f"[vigil-pc] standings lock: unlock said {e}; closing the handle releases it")
    finally:
        fh.close()


def _task_standings():
    """The owner's DraftKings standings exports (pc-standings/, gitignored), under the standings lock: each
    new one summarized once (_standings_pass). Returns the contest ids summarized, or None when another pass
    holds the folder (the watcher then looks again rather than marking the folder read)."""
    lock = _standings_lock()
    if lock is None:
        print("[vigil-pc] standings: another pass is reading pc-standings now - skipped")
        return None
    try:
        return _standings_pass()
    finally:
        _standings_unlock(lock)


def _standings_pass():
    """Each new export summarized once into the deep store (dk_standings) -- the real field, ownership and
    score lines the DFS tab shows beside the model's -- and shipped by the deep sync (the cycle's, or the
    watcher's at once). Nothing new is a stat per file. Each contest summarized gets a "File entry" banner."""
    import deep_cache
    import dk_standings
    wrote = dk_standings.intake()
    if wrote:
        print(f"[vigil-pc] standings: {len(wrote)} contest(s) summarized")
        idx = deep_cache.load(dk_standings.INDEX)[0] or {}
        for cid in wrote:
            e = idx.get(str(cid)) or {}
            pcstamp.banner("file", [f"{e.get('file') or cid} -> {e.get('name') or f'contest {cid}'}",
                                    f"{int(e.get('entries') or 0):,} entries ({e.get('kind') or '?'}); "
                                    "the field summary goes to the site with the next upload"])
    # the postgame of each summarized contest, once (dk_postgame: the board served against the field that
    # entered); a failure there is ledgered per file and never costs the summaries above
    import dk_postgame
    dk_postgame.tick()
    # the learning record's grading kit (dfs_learn: exact ranks, ties, payouts and the served boards' lineups'
    # copies -- no entrant) and the owner's own REAL entries into the private deep store, under his DraftKings
    # username (vigil-pc.cfg's "dk_username", else OWNER_DK_USERNAME). Its own code: never costs the above.
    try:
        import dfs_learn
        learned = dfs_learn.tick_pc(username=_cfg_value("dk_username") or OWNER_DK_USERNAME)
        if learned:
            print(f"[vigil-pc] standings: graded (with your own entries, where you played) for contest(s) "
                  f"{', '.join(str(c) for c in learned)}")
    except Exception as e:
        import errlog
        errlog.note("LEARN-pc", e)
    # NBA (2026-12-02): the owner's NBA exports in pc-standings-nba/ (gitignored), summarized the same way
    # (dk_standings_nba: names and counts, never an entrant) and their postgames (dk_postgame_nba). After
    # football's and apart from it: an NBA failure is ledgered and never costs the football summaries.
    wrote_nba = []
    try:
        import dk_standings_nba
        wrote_nba = dk_standings_nba.intake() or []
        if wrote_nba:
            print(f"[vigil-pc] NBA standings: {len(wrote_nba)} contest(s) summarized")
            for cid in wrote_nba:
                pcstamp.banner("file", f"NBA contest {cid}: the field summary goes to the site with the next upload")
        import dk_postgame_nba
        dk_postgame_nba.tick()
        # the live contest center's snapshots (nba_contest, 2026-12-16): the same exports read again for every entry
        # as an anonymous row and the owner's own entries by his username -- live or final, several a contest. Both
        # readers only READ pc-standings-nba; each keeps its own index. Its own failure is ledgered per file.
        import nba_contest
        for cid, state in nba_contest.intake(username=_cfg_value("dk_username") or OWNER_DK_USERNAME):
            pcstamp.banner("file", f"NBA contest {cid}: a {state} standings snapshot goes to the site with the "
                                   "next upload (the contest center)")
    except Exception as e:
        import errlog
        errlog.note("STANDNBA-task", e)
        print(f"[vigil-pc] NBA standings failed ({type(e).__name__}: {e}) - football's are unaffected")
    return list(wrote or []) + list(wrote_nba)


def _ship_boards(url, tok):
    """Upload the boards store now (every board fresher than the server's,
    the tournament included); a failure is printed and the cycle's own
    end-of-cycle sync tries again."""
    try:
        _sync_kind(url, tok, "boards")
    except Exception as e:
        print(f"[vigil-pc] tourney: board upload failed ({type(e).__name__}: {e}) "
              "- the end of the cycle retries")


def main():
    """One cycle; UPDATE_WAITING when it stopped early for newer code (after
    shipping what it finished), else 0."""
    url, tok = _config()
    try:
        _cycle(url, tok)
        return 0
    except UpdateWaiting as w:
        print(f"[vigil-pc] newer code is waiting - stopping before {w} to update "
              "(shipping what this cycle finished)")
        for kind in ("gamesim", "boards", "deep"):
            try:
                _sync_kind(url, tok, kind)
            except Exception as e:
                print(f"[vigil-pc] sync {kind} failed ({type(e).__name__}: {e})")
        return UPDATE_WAITING
    finally:
        _task_note(None)


def _fetch_params(url, tok):
    """The server's fitted calibration (calibrate.file_params: every model's
    correction, the combo maker's blend weights, the Matchups tuning), written
    where calibrate reads it -- in this process and in every child a build
    starts (the matchups child, the soccer refit). Without it the PC calibrated
    from its own predlog.db, which nothing grades: every calibrate.apply here
    was the identity, and since the server serves the PC's boards, the site
    showed uncalibrated NFL / college / NBA / NHL games (2026-10-29). A failed
    fetch keeps the last copy (calibrate ignores one past PARAMS_MAX_AGE_S).
    Returns True when a fresh copy was installed."""
    import calibrate
    try:
        d = _api(url, tok, "/api/calibration/params", timeout=30)
    except Exception as e:
        print(f"[vigil-pc] calibration params not fetched ({type(e).__name__}: {e}) - keeping the last copy")
        return False
    if not isinstance(d, dict) or d.get("schema") != calibrate.PARAMS_SCHEMA or not isinstance(d.get("models"), dict):
        print("[vigil-pc] calibration params: an answer this code cannot read - keeping the last copy")
        return False
    try:
        calibrate.install_params(d)
    except OSError as e:
        print(f"[vigil-pc] calibration params not written ({e}) - keeping the last copy")
        return False
    return True


# ---- the GPU benchmark on real data (2026-11-26) ---------------------------------------------------
# The owner, leaving the PC on for Thanksgiving: "Test batch 50 versus 250 on real cached simulation data.
# Report benchmark results back to the server, including actual data source, runtime, memory consumption
# and numerical agreement ... Do not interrupt active slate builds or miss slate deadlines ... without
# introducing arbitrary remote command execution ... Keep temperatures and memory consumption within safe
# limits." So: the configurations are FIXED HERE (nothing the server says changes what runs); the task is
# the cycle's last, after every build it owes; it never starts within _GPU_BENCH_CLEAR_S of an NFL slate's
# start (a slate it cannot see is a reason not to run); research/gpu_bench.py lowers its own priority,
# reads the GPU's temperature through nvidia-smi and skips the GPU above 83 C; each configuration has a
# wall-clock cap; it runs once per version of the bench and these configurations; while one is owed it looks
# again after _GPU_BENCH_RETRY_S, and a configuration that failed runs again only on another slate
# (_GPU_BENCH_FAIL_RETRY_S). The report goes up through the PC's own token door
# (/api/pc/bench). Real data only: the bench refuses synthetic inputs under --source cache.
_GPU_BENCH_CONFIGS = (
    # the lineup evaluator's workload: its 40,000 final worlds against a 300,000-lineup field
    {"name": "evaluator", "worlds": 40000, "field": 300000, "batches": "50,250"},
    # the tournament board's: 160,000 scoring worlds, the same field
    {"name": "tournament", "worlds": 160000, "field": 300000, "batches": "50,250"},
    # the tournament's WHOLE scoring pass, the CPU's process pool against the GPU path (dfs_tourney
    # ._score_range_dev), every figure compared -- on a CLASSIC slate only (the path is the uniform field's);
    # until a classic board has left its worlds and artifact, this one waits and the others stand
    {"name": "score", "kernel": "score", "worlds": 160000, "field": 300000, "cands": 20000,
     "require_kind": "classic", "batches": "250"},
)
# three hours, written as seconds: the schedule guard keeps the three-hour product expression out of this
# file (an old rebuild-on-age rule it was written to catch); this is a deadline margin, not an age
_GPU_BENCH_CLEAR_S = 10_800
_GPU_BENCH_RETRY_S = 6 * 3600
_GPU_BENCH_TIMEOUT_S = 45 * 60
# A configuration that FAILED waits for something to change, never the clock alone: the score configuration
# failed every six hours from 2026-11-27 to 12-02 (26 identical reports; the server keeps the last 20, so they
# pushed every build's memory report but four out of /api/pc/bench). It runs again when the newest evaluator
# artifact it could read is another one (_bench_slate_sig: once per new classic board for the score
# configuration), under a new bench version, or after this long -- a week, one Sunday main slate.
_GPU_BENCH_FAIL_RETRY_S = 7 * 86400


def _bench_slate_sig(kind=None):
    """The newest evaluator artifact on this PC of slate `kind` (any kind when None), as "<id>@<built>", or
    "none": what a failed bench configuration waits to see change. Reads each artifact's meta.json only."""
    try:
        import dfs_evaluate
        root = dfs_evaluate.root()
        best = None
        if root and os.path.isdir(root):
            for slate in os.listdir(root):
                sd = os.path.join(root, slate)
                if not os.path.isdir(sd):
                    continue
                for a in os.listdir(sd):
                    mp = os.path.join(sd, a, "meta.json")
                    if ".tmp-" in a or not os.path.isfile(mp):
                        continue
                    if kind:
                        with open(mp) as fh:
                            if json.load(fh).get("kind") != kind:
                                continue
                    mt = os.path.getmtime(mp)
                    if best is None or mt > best[0]:
                        best = (mt, a)
        return f"{best[1]}@{int(best[0])}" if best else "none"
    except Exception as e:
        import errlog
        errlog.note("PCBENCH-sig", e)
        return "unreadable"


def _score_sig():
    try:
        import dfs_tourney
        return dfs_tourney.score_path_sig()
    except Exception as e:                       # numpy missing on a stand-in: no comparison to match
        return f"unavailable: {type(e).__name__}"


def _gpu_bench_key():
    import hashlib
    with open(os.path.join(_HERE, "research", "gpu_bench.py"), "rb") as fh:
        src = fh.read()
    return hashlib.sha256(src + json.dumps(_GPU_BENCH_CONFIGS, sort_keys=True).encode()).hexdigest()[:16]


def _next_nfl_start_s():
    """Seconds to the next NFL DraftKings slate's start, or None when none is listed."""
    import dk
    import nfl_dfs
    now, best = time.time(), None
    for sl in dk.slates("nfl") or []:
        ts = nfl_dfs.iso_ts(sl.get("starts"))
        if ts and ts > now:
            best = ts - now if best is None else min(best, ts - now)
    return best


def _task_gpu_bench(url, tok, run=None, now_left=None):
    """Run the fixed benchmark configurations once per bench version on the newest real cached slate and
    post the reports. A configuration that failed is not run again -- nor reported again -- until the slate
    it could read changes (_GPU_BENCH_FAIL_RETRY_S). `run` / `now_left` let a guard stand in for the
    subprocess and the lobby."""
    import importlib.util
    import subprocess
    if importlib.util.find_spec("cupy") is None and run is None:
        return "no CuPy"
    sdir = os.environ["VIGIL_SIM_CACHE_DIR"]
    spath = os.path.join(sdir, "gpu_bench_state.json")
    try:
        with open(spath) as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        state = {}
    key = _gpu_bench_key()
    if state.get("done") == key:
        return "done"
    done_cfg = set((state.get("done_configs") or {}).get(key) or [])
    # the scoring-pass comparison belongs to the scoring code it compared: a new version of that code is a
    # new comparison (and the GPU stays off for it until then, _apply_limits)
    if (state.get("score_exact") or {}).get("sig") not in (None, _score_sig()):
        done_cfg.discard("score")
    if state.get("tried_key") == key and time.time() - float(state.get("tried_ts") or 0) < _GPU_BENCH_RETRY_S:
        return "waiting"
    try:
        left = now_left() if now_left else _next_nfl_start_s()
    except Exception as e:
        print(f"[vigil-pc] GPU benchmark: the DraftKings lobby could not be read ({type(e).__name__}); not risking a deadline")
        return "no lobby"
    if left is not None and left < _GPU_BENCH_CLEAR_S:
        print(f"[vigil-pc] GPU benchmark: an NFL slate starts in {left / 60:.0f} min; not now")
        return "deadline"
    failed = dict(state.get("failed")) if isinstance(state.get("failed"), dict) else {}
    todo, held = [], []
    for cfg in _GPU_BENCH_CONFIGS:
        if cfg["name"] in done_cfg:
            continue                      # reported on real data under this bench version already
        sig = _bench_slate_sig(cfg.get("require_kind"))
        f = failed.get(cfg["name"]) if isinstance(failed.get(cfg["name"]), dict) else {}
        if (f.get("key") == key and f.get("sig") == sig
                and time.time() - float(f.get("ts") or 0) < _GPU_BENCH_FAIL_RETRY_S):
            held.append(cfg["name"])      # it failed on exactly this: nothing new to try, nothing new to report
            continue
        todo.append((cfg, sig, int(f.get("n") or 0) if f.get("key") == key else 0))
    if not todo:
        return "waiting" if held else "done"
    _task_note("GPU benchmark on real cached data")
    pcstamp.banner("bench", "configurations: " + ", ".join(c["name"] for c, _s, _f in todo))
    results, real = [], True
    for cfg, sig, fails in todo:
        if run is None:
            _yield_point(f"GPU benchmark ({cfg['name']})")
            if _press_waiting(url, tok):
                break                         # what has run is reported below; the rest is still owed
        out = os.path.join(sdir, f"gpu_bench_{cfg['name']}.json")
        cmd = [sys.executable, os.path.join(_HERE, "research", "gpu_bench.py"), "--source", "cache",
               "--worlds", str(cfg["worlds"]), "--field", str(cfg["field"]), "--gpu-batches", cfg["batches"],
               "--force", "--out", out]
        if cfg.get("kernel"):
            cmd += ["--kernel", cfg["kernel"], "--cands", str(cfg["cands"]), "--require-kind", cfg["require_kind"]]
        t0, rep, err = time.time(), None, None
        try:
            if os.path.exists(out):
                os.remove(out)
            r = (run or subprocess.run)(cmd, cwd=_HERE, capture_output=True, text=True, timeout=_GPU_BENCH_TIMEOUT_S)
            if r.returncode == 0 and os.path.exists(out):
                with open(out) as fh:
                    rep = json.load(fh)
            else:
                err = ((r.stderr or "") + (r.stdout or ""))[-800:]
        except subprocess.TimeoutExpired:
            err = f"timed out after {_GPU_BENCH_TIMEOUT_S}s"
        except (OSError, ValueError) as e:
            err = f"{type(e).__name__}: {e}"[:300]
        on_real = rep is not None and str(rep.get("inputs", "")).startswith("cache:")
        if on_real and cfg.get("kernel") == "score" and not rep.get("agreement"):
            # real worlds, but no GPU pass to compare (too hot, CuPy failed): the comparison is still owed
            err = f"no GPU comparison: {str((rep.get('gpu') or {}).get('error'))[:200]}"
        results.append({"config": dict(cfg), "report": rep, "error": err, "wall_s": round(time.time() - t0, 1),
                        "slate_sig": sig, "failures": fails + (1 if err else 0)})
        if not on_real or err:
            real = real and on_real
            # this one waits for another slate (e.g. no classic slate yet); the others still run
            failed[cfg["name"]] = {"key": key, "sig": sig, "ts": time.time(), "n": fails + 1,
                                   "error": str(err or "the report names no real slate")[-300:]}
            continue
        failed.pop(cfg["name"], None)
        done_cfg.add(cfg["name"])
        if cfg.get("kernel") == "score" and (rep.get("agreement") or {}).get("exact"):
            state["score_exact"] = {"key": key, "sig": _score_sig(), "inputs": rep.get("inputs"),
                                    "speedup": rep.get("speedup"), "ts": time.time()}
    if not results:
        return "done"
    payload = {"key": key, "commit": _git_commit(), "ts": time.time(), "real_data": real, "results": results}
    try:
        _api(url, tok, "/api/pc/bench", data=json.dumps(payload).encode(),
             headers={"Content-Type": "application/json"}, timeout=60)
    except Exception as e:
        print(f"[vigil-pc] GPU benchmark report not delivered ({type(e).__name__}); next cycle retries")
        return "undelivered"
    state.update(tried_key=key, tried_ts=time.time())
    state["done_configs"] = {key: sorted(done_cfg)}
    state["failed"] = {k: v for k, v in failed.items() if isinstance(v, dict) and v.get("key") == key}
    if all(c["name"] in done_cfg for c in _GPU_BENCH_CONFIGS):
        state["done"] = key
    try:
        with open(spath, "w") as fh:
            json.dump(state, fh)
    except OSError as e:
        print(f"[vigil-pc] GPU benchmark state not written ({type(e).__name__})")
    print(f"[vigil-pc] GPU benchmark: {'done on real data' if real else 'no real slate yet'} -- reported")
    return "reported" if real else "no real data"


# The deep-profile probe (research/profile_probe.py; the owner, 2026-11-27: "Run the unattended Deep test
# build on my PC, provided it does not interfere with scheduled production builds or slate deadlines"). Three
# deep builds of the week's main slate -- interrupted, resumed, fresh -- measured and reported once. v2
# (2026-11-27): v1 resumed nothing (every input re-fetched live); with frozen inputs (build_ckpt) one build
# interrupted at three stages and resumed each time, then the uninterrupted build on the same frozen inputs.
_PROBE_KEY = "deep-v2"
# The budget in deep builds: v2 is one build in four runs (three of them killed) plus a fresh one. Resuming
# as designed that is ~2.3 builds; if NOTHING resumed each run would repeat everything before its kill point
# -- at most ~4.2 builds of v1's measured times (A1 and A2 under v1's kill at 40% of scoring, 4,280 s; A3 and B
# under a whole build, 7,129-7,163 s) -- so the budget is four builds at the profiles' 1.25 margin and the cap
# ten hours: the report still arrives.
_PROBE_BUILDS = 4.0
_PROBE_TIMEOUT_S = 10 * 3600
_PROBE_RETRY_S = 6 * 3600
_PROBE_CLEAR_S = 10_800            # never closer than three hours to any NFL slate's start, as the GPU bench
_PROBE_MIN_FREE_GB = 40.0          # the deep pool (~1.2 GB), its checkpoints (make-it ranges up to the 8 GB
                                   # budget) and three boards, with room to spare


def _probe_budget_s(board):
    """Seconds the probe may take: _PROBE_BUILDS deep builds scaled from the last board (pc_profiles
    .estimate_s), with the profiles' own margin, plus half an hour."""
    import pc_profiles
    deep = dict(pc_profiles.PROFILES["deep"], name="deep")
    est, _how = pc_profiles.estimate_s(deep, board)
    return _PROBE_BUILDS * pc_profiles.TIME_MARGIN * float(est) + 1800.0


def _overlaps_window(t0, t1):
    """Whether [t0, t1] touches a scheduled main-slate window (_CL_WEEK_WINDOWS, Mountain time)."""
    import datetime
    step = 900
    t = t0
    while t <= t1:
        d = datetime.datetime.fromtimestamp(t, _mt_zone())
        for _name, wd, lo, hi in _CL_WEEK_WINDOWS:
            if d.weekday() == wd and lo <= (d.hour, d.minute) <= hi:
                return True
        t += step
    return False


def _run_tree(cmd, cwd=None, capture_output=True, text=True, timeout=None):
    """subprocess.run's answer for `cmd`, but a timeout stops the whole process TREE (taskkill /T on Windows,
    the process group elsewhere) before TimeoutExpired is raised: subprocess.run would kill only the direct
    child and leave a build's grandchildren running into a slate."""
    import subprocess
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=text, **_own_group())
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop_tree(proc)
        proc.communicate(timeout=120)
        raise
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def _own_group():
    """Popen's arguments for a child whose whole tree _stop_tree can stop."""
    import subprocess
    return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}


def _stop_tree(proc):
    """Stop a child started with _own_group() and everything it started."""
    import subprocess
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=60)
    else:
        import signal
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            proc.kill()


def _task_profile_probe(url, tok, run=None, now_left=None, slate=None, free_gb=None, now=None):
    """Run research/profile_probe.py once (per _PROBE_KEY) when it cannot touch a production build: the
    week's main slate is listed, the whole probe's budget ends three hours before ANY NFL slate starts and
    outside the Saturday-night window, the disk has room, and the deep profile's memory estimate fits this
    PC. Posts the report through the PC's token door. `run` / `now_left` / `slate` / `free_gb` / `now` let a
    guard stand in for the subprocess, the lobby and the clock."""
    import shutil
    import subprocess
    sdir = os.environ.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache")
    spath = os.path.join(sdir, "profile_probe_state.json")
    try:
        with open(spath) as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        state = {}
    if state.get("done") == _PROBE_KEY:
        return "done"
    now = time.time() if now is None else now
    if state.get("tried_key") == _PROBE_KEY and now - float(state.get("tried_ts") or 0) < _PROBE_RETRY_S:
        return "waiting"
    try:
        if slate is None:
            import dk
            slate = dk.main_slate(dk.slates("nfl") or [], now=now)
        left = now_left() if now_left else _next_nfl_start_s()
    except Exception as e:
        print(f"[vigil-pc] deep probe: the DraftKings lobby could not be read ({type(e).__name__}); not risking a deadline")
        return "no lobby"
    if not slate or not slate.get("draft_group_id"):
        return "no main slate"
    import boardshare
    dg = int(slate["draft_group_id"])
    board = boardshare.get(f"cl_tourney_nfl_{dg}", None)[0] if run is None else None
    budget = _probe_budget_s(board)
    if left is not None and left < budget + _PROBE_CLEAR_S:
        print(f"[vigil-pc] deep probe: a slate starts in {left / 3600:.1f} h and the probe needs ~{budget / 3600:.1f} h"
              " plus three clear; not now")
        return "deadline"
    if _overlaps_window(now, now + budget):
        print("[vigil-pc] deep probe: it would run into the Saturday-night build window; not now")
        return "window"
    try:
        free = free_gb if free_gb is not None else shutil.disk_usage(sdir).free / 1024 ** 3
    except OSError:
        free = 0.0
    import pc_profiles
    ram = _ram_gb()
    need = pc_profiles.memory_gb(dict(pc_profiles.PROFILES["deep"], name="deep"), ram_gb=ram)
    why = None
    if free < _PROBE_MIN_FREE_GB:
        why = f"only {free:.0f} GB free on the cache disk ({_PROBE_MIN_FREE_GB:.0f} needed)"
    elif ram is None or need > pc_profiles.MEM_FRACTION * ram:
        why = f"the deep profile's estimate ~{need:.0f} GB does not fit this PC ({ram} GB)"
    rep, err = None, why
    if why is None:
        if run is None:
            _yield_point("deep profile probe")      # between builds: newer code waiting goes first
            if _press_waiting(url, tok):
                return "a Build is queued"
        _task_note(f"deep profile probe of slate {dg} (interrupted, resumed, fresh; ~{budget / 3600:.1f} h)")
        out = os.path.join(sdir, "profile_probe.json")
        try:
            if os.path.exists(out):
                os.remove(out)
            # capped at its own budget, so it always ends three hours before the next slate; on the cap the
            # WHOLE process tree goes (the probe's build child and its pool workers, not just the probe)
            r = (run or _run_tree)([sys.executable, os.path.join(_HERE, "research", "profile_probe.py"),
                                    "--dg", str(dg), "--out", out], cwd=_HERE, capture_output=True, text=True,
                                   timeout=min(_PROBE_TIMEOUT_S, budget))
            if r.returncode == 0 and os.path.exists(out):
                with open(out) as fh:
                    rep = json.load(fh)
            else:
                err = ((r.stderr or "") + (r.stdout or ""))[-1500:]
        except subprocess.TimeoutExpired:
            err = f"timed out after {min(_PROBE_TIMEOUT_S, budget):.0f} s (its budget); the process tree was stopped"
        except (OSError, ValueError) as e:
            err = f"{type(e).__name__}: {e}"[:300]
        finally:
            _task_note(None)
    payload = {"kind": "profile_probe", "key": _PROBE_KEY, "commit": _git_commit(), "ts": time.time(),
               "real_data": rep is not None, "results": [{"dg": dg, "report": rep, "error": err,
                                                          "budget_s": round(budget), "free_gb": round(free, 1),
                                                          "estimate_gb": round(need, 1), "ram_gb": ram}]}
    try:
        _api(url, tok, "/api/pc/bench", data=json.dumps(payload, default=str).encode(),
             headers={"Content-Type": "application/json"}, timeout=60)
    except Exception as e:
        print(f"[vigil-pc] deep probe report not delivered ({type(e).__name__}); next cycle retries")
        return "undelivered"
    state.update(tried_key=_PROBE_KEY, tried_ts=now)
    if rep is not None:
        state["done"] = _PROBE_KEY
    try:
        with open(spath, "w") as fh:
            json.dump(state, fh)
    except OSError as e:
        print(f"[vigil-pc] deep probe state not written ({type(e).__name__})")
    return "reported" if rep is not None else "refused"


# ---- the registered sample's captures, kept -------------------------------------------------------------------
# The registered eligibility and house-rules reads (research/data/dfs_eligibility/prereg.json,
# research/data/dfs_house_rules/prereg.json) take the first 12 showdowns locking after their registration whose LEAD
# capture replayed exact, scored off this PC's capture store. That store keeps 40 snapshots, oldest out, pruned at the
# end of every capture (sd_capture.prune inside sd_capture.capture; sd_capture.py is pinned by both registrations, so
# it is not edited). At ~18 captures an NFL week the 11-29 lead looks -- the sample's first slates, none scored yet --
# would have gone partway through Sunday 12-06 (found 2026-12-03). So every exact lead look locking inside the
# registrations' window is hard-linked (copied where a link fails) into pc-simcache/sd-captures-primary/ BEFORE a
# capture can prune, and kept there: a link costs no disk while the original lives, and an earliest-first cap
# (_PRIMARY_KEEP, twice the 12-slate sample) bounds what is left once the originals go. Close looks, inexact replays
# and refusals are never the primary snapshot, so they are not kept.
_PRIMARY_KEEP = 24
_PRIMARY_REGS = ("research/data/dfs_eligibility/prereg.json", "research/data/dfs_house_rules/prereg.json")


def _primary_root():
    import sd_capture
    return os.path.join(os.path.dirname(sd_capture.root()), "sd-captures-primary")


def _primary_window():
    """(from_ts, to_ts): a lock after the earlier registration and no later than the last read date."""
    lo, hi = None, None
    for rel in _PRIMARY_REGS:
        with open(os.path.join(_HERE, rel), encoding="utf-8") as fh:
            reg = json.load(fh)
        lo = reg["registered_ts"] if lo is None else min(lo, reg["registered_ts"])
        hi = reg["last_read_ts"] if hi is None else max(hi, reg["last_read_ts"])
    return lo, hi


def _link_tree(src, dst):
    """src's files into dst, hard links where the filesystem allows, built beside dst and renamed into place."""
    import shutil
    tmp = dst + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    for dp, _dn, fns in os.walk(src):
        rel = os.path.relpath(dp, src)
        os.makedirs(os.path.join(tmp, rel), exist_ok=True)
        for fn in fns:
            a, b = os.path.join(dp, fn), os.path.join(tmp, rel, fn)
            try:
                os.link(a, b)
            except OSError:
                shutil.copy2(a, b)
    os.replace(tmp, dst)


def _protect_captures(base=None, dest=None):
    """Keep every exact lead look in the registered window, earliest first, up to _PRIMARY_KEEP. Returns the kept."""
    import sd_capture
    base = base or sd_capture.root()
    dest = dest or _primary_root()
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []
    lo, hi = _primary_window()
    have = {d for d in (os.listdir(dest) if os.path.isdir(dest) else []) if not d.endswith(".part")}
    cands = []
    for d in names:
        try:
            with open(os.path.join(base, d, "manifest.json"), encoding="utf-8") as fh:
                man = json.load(fh)
        except (OSError, ValueError):
            continue                          # a capture still being written, or not a capture
        lock = int(man.get("lock_ts") or 0)
        if man.get("label") == "lead" and man.get("replay") == "exact" and man.get("status") == "captured" \
                and lo < lock <= hi:
            cands.append((lock, d))
    os.makedirs(dest, exist_ok=True)
    for _lock, d in sorted(cands):
        if d in have:
            continue
        if len(have) >= _PRIMARY_KEEP:
            break                             # the sample is the FIRST slates in lock order
        try:
            _link_tree(os.path.join(base, d), os.path.join(dest, d))
            have.add(d)
        except OSError as e:
            import errlog
            errlog.note("SDCAP-protect", e, path=d)
    return sorted(have)


def _protect_safe():
    try:
        return _protect_captures()
    except Exception as e:                    # a broken keep must never stop the captures themselves
        import errlog
        errlog.note("SDCAP-protect", e)
        return []


def _task_sd_capture(url, tok, now=None):
    """Every NFL showdown's pre-lock input snapshot (sd_capture; the owner, 2026-11-27): the captures owed now --
    each showdown once LEAD_S before lock and once CLOSE_S before it, never within MIN_LEAD_S of lock -- run here,
    in the cycle, between builds (never beside one), the richest slates first. Each capture is its own child
    process (recorded network, the deep files it read, one worker, seeded) and is replayed once with the network
    forbidden: the manifest says whether the board came back bit for bit. The store is bounded
    (sd_capture.MAX_KEEP, MAX_GB) under pc-simcache; a short summary goes to /api/pc/captures. "sd_capture": false
    in vigil-pc.cfg switches it off."""
    import dk
    import sd_capture
    if _cfg_value("sd_capture") is False:
        return []
    _protect_safe()                           # before any capture of this pass can prune one
    try:
        slates = dk.slates("nfl") or []
        contests = dk.contests("nfl") or []
    except Exception as e:
        print(f"[vigil-pc] showdown capture: DK lobby failed ({type(e).__name__}: {e})")
        return []
    pool = {}
    for c in contests:
        dg = c.get("draft_group_id")
        pool[dg] = max(pool.get(dg, 0.0), float(c.get("prize_pool") or 0))
    t = time.time() if now is None else now
    owed = sd_capture.due(slates, t, sd_capture.captured())
    owed.sort(key=lambda x: (-pool.get(x[0], 0.0), x[2]))
    rows = []
    for dg, label, lock in owed:
        if time.time() >= lock - sd_capture.MIN_LEAD_S:
            continue                          # its window closed while an earlier capture ran: never after lock
        ahead = _build_ahead(url, tok, slates)
        if ahead:
            print(f"[vigil-pc] showdown captures: waiting, {ahead}")
            break
        _yield_point(f"showdown capture {dg} ({label})")
        pcstamp.banner("capture", f"draft group {dg}: the {label} look, {int((lock - time.time()) / 60)} min before lock")
        row = sd_capture.capture(dg, label, lock)
        print(f"[vigil-pc] showdown capture {dg}: {row.get('status')}, replay {row.get('replay')}")
        rows.append(row)
        _protect_safe()                       # the new lead look, before the next capture's prune
    if rows:
        try:
            _api(url, tok, "/api/pc/captures", data=json.dumps({"captures": rows}, default=str).encode(),
                 headers={"Content-Type": "application/json"})
        except Exception as e:
            print(f"[vigil-pc] showdown capture summary not sent ({type(e).__name__}: {e})")
    return rows


def _cycle(url, tok):
    total = 0
    _fetch_params(url, tok)
    _yield_point("MLB game sims")
    try:
        _task_mlb_sims(url, tok)
        _job_result("MLB game sims")
    except Exception as e:
        _job_result("MLB game sims", e)
        print(f"[vigil-pc] task MLB sims failed ({type(e).__name__}: {e}) - "
              "moving on")
    # Ship the game sims NOW. The boards task can sit in its wait loop for
    # five minutes, and the whole point of these sims is beating the server's
    # own 200s-per-game rebuild to the punch -- a user who pressed Build two
    # minutes after this cycle started was watching the server re-simulate
    # games this machine had already finished.
    try:
        total += _sync_kind(url, tok, "gamesim")
    except Exception as e:
        print(f"[vigil-pc] sync gamesim failed ({type(e).__name__}: {e})")
    # The boards run on their own timer now (pc_loop's boards loop calls
    # boards_main every BOARDS_S), so a long tournament or deep build no longer
    # holds them back -- the server builds a board itself once the PC's copy
    # ages past boardshare.PC_GRACE_S, which is what the PC is here to prevent.
    # the showdown captures come first and again after the classic board: each is time-boxed to its windows
    # before lock, and a long build in between cannot be interrupted (sd_capture)
    for label, fn in (("showdown captures", lambda: _task_sd_capture(url, tok)),
                      ("showdown tourney", lambda: _task_showdown_tourney(url, tok)),
                      ("classic tourney", lambda: _task_classic_tourney(url, tok)),
                      ("showdown captures (2)", lambda: _task_sd_capture(url, tok)),
                      ("deep nightly", lambda: _task_deep(url, tok)),
                      ("standings", _task_standings),
                      # last: after every build the cycle owes (pc_worker._task_gpu_bench's rules)
                      ("GPU benchmark", lambda: _task_gpu_bench(url, tok))):
        _yield_point(label)
        try:
            fn()
            _job_result(label)
        except UpdateWaiting:
            raise                         # a between-builds check inside the task: neither a success nor a failure
        except Exception as e:
            _job_result(label, e)
            print(f"[vigil-pc] task {label} failed ({type(e).__name__}: {e}) - "
                  "moving on")
    for kind in ("gamesim", "boards", "deep"):
        try:
            total += _sync_kind(url, tok, kind)
        except Exception as e:
            print(f"[vigil-pc] sync {kind} failed ({type(e).__name__}: {e})")
    # Last of all, AFTER the syncs (it can take hours, and the server must not see the night's deep payloads
    # age into building them itself): the one deep-profile probe the owner approved (_task_profile_probe,
    # which checks for newer code itself before it starts: the cycle holds exactly its two yield points).
    try:
        _task_profile_probe(url, tok)
        _job_result("deep profile probe")
    except UpdateWaiting:
        raise
    except Exception as e:
        _job_result("deep profile probe", e)
        print(f"[vigil-pc] task deep profile probe failed ({type(e).__name__}: {e}) - moving on")
    print(f"[vigil-pc] cycle done - {total} artifact(s) shipped")


# A boards pass is a process that exits after its upload. Its builders run in
# daemon threads (boardshare.nonblocking, the NFL/CFB/futures boards); in the
# cycle, the ones still running when _task_boards' 300-s window closed finished
# in the background while the cycle went on, but at a pass's exit they die
# mid-build, their claims left on disk for CLAIM_TIMEOUT (Fable's review r3).
# Measured builds fit the window (the NFL board 124 s at most over 17 server
# runs); the slow cases are soccer's six-hourly refit (up to 1,200 s) and a PC
# busy with a tournament build. So the pass uploads what is done, waits for the
# builds it claimed until _BOARDS_JOIN_S from its start, and uploads again. At
# 20 minutes a board rebuilt every pass is replaced by the next one inside the
# server's 30-minute floor (boardshare.pc_grace); a TTL-1800 board that passes
# its TTL during such a wait can outlast TTL + PC_SLACK_S and be built on the
# server once -- the rare long pass. The last upload lands well inside
# pc_loop's 30-minute kill (BOARDS_TIMEOUT_S).
_BOARDS_JOIN_S = 1200


def _sync_boards(url, tok):
    try:
        _sync_kind(url, tok, "boards")
    except Exception as e:
        print(f"[vigil-pc] boards sync failed ({type(e).__name__}: {e}) - next pass retries")


# ---- the lineup evaluator's fast lane (2026-11-26, dfs_evaluate) ---------------
EVAL_POLL_S = 15


def _eval_one(url, tok, r, log=print):
    """Answer one evaluation request: the slate's newest evaluator artifact,
    its final worlds prepared once (simulated through the worlds cache, the
    field scored on them), then the owner's lineups and the board's own top
    ones scored on those worlds. The result, or the reason there is none, is
    posted back either way."""
    import boardshare
    import dfs_evaluate
    import errlog
    rid, dg, picked = r.get("id"), int(r.get("dg") or 0), bool(r.get("picked"))
    out = {"id": rid}
    try:
        got = dfs_evaluate.load_artifact(dg, picked)
        if not got:
            out["error"] = ("no evaluator artifact for this slate on the PC: its board was built before the "
                            "evaluator existed (2026-11-26) or on another machine -- rebuild the board, then evaluate")
        else:
            path, meta = got
            t0 = time.time()
            kind = "sd" if meta["kind"] == "showdown" else "cl"
            board, _a = boardshare.get(f"{kind}_tourney_nfl_{dg}{'_pick' if picked else ''}", None)
            # the final worlds: the profile's count when the slate's lock leaves room for them, else 40,000
            # (pc_profiles.final_worlds); simulated once a slate, so the first evaluation decides
            n_final, why_final = _eval_final_worlds(board)
            dfs_evaluate.prepare(path, meta, n=n_final, log=log)
            if board and board.get("eval_artifact") not in (None, meta["id"]):
                board = None            # the served board is a different build: its lineups are not this field's
            out["result"] = dfs_evaluate.evaluate(path, meta, r.get("lineups") or [], board=board)
            out["result"]["seconds"] = round(time.time() - t0, 1)
            # what computed the field's thresholds and how long it took (or that saved ones were reused)
            out["result"]["compute"] = dict(dfs_evaluate.LAST_COMPUTE)
            out["result"]["final_worlds_rule"] = why_final
    except Exception as e:
        errlog.note("EVAL-pc", e, path=str(dg))
        out["error"] = f"the PC could not evaluate: {type(e).__name__}: {e}"[:300]
    try:
        _api(url, tok, "/api/dfs/eval/result", data=json.dumps(out).encode(),
             headers={"Content-Type": "application/json"}, timeout=60)
    except Exception as e:
        errlog.note("EVAL-post", e, path=str(rid))
    _notify(lambda N: N.eval_ready(rid, dg, len(r.get("lineups") or []), out.get("error")))


def _eval_final_worlds(board):
    """(final worlds, why) for a slate's first evaluation: dfs_evaluate.FINAL_N
    under the standard profile, else the profile's count when it fits the
    time to the slate's lock and this PC's memory."""
    import dfs_evaluate
    import pc_profiles
    req, _notes = _profile()
    if req["final"] == dfs_evaluate.FINAL_N:
        return dfs_evaluate.FINAL_N, "the configured profile"
    starts = next((c.get("starts") for c in ((board or {}).get("contests") or []) if c.get("starts")), None)
    return pc_profiles.final_worlds(req, _dt_ts(starts) if starts else None, time.time(), board, ram_gb=_ram_gb())


# Worlds per GPU histogram call in the evaluator unless vigil-pc.cfg says otherwise: the owner's candidate
# (2026-11-26, bench at 20,000 x 300,000: 1.3 s of histograms at 250 against 9.0 s at 50, every cell equal),
# trialled on the real workload while the owner is away -- each result on the tab says what answered and how
# long the thresholds took, which is the timing the default waits on.
EVAL_GPU_HIST_BATCH = 250


# ---- the crypto book recorder (2026-11-28) -------------------------------------------------------------------
# Kalshi's best bid / ask for the five open 15-minute crypto markets, every ~5 s, from the PC's own IP (on the
# server it would share the app's Kalshi budget with every board), into a local SQLite under pc-simcache with
# the server's own caps, uploaded every three minutes through the token door into the server's cx_book, where
# the 5 / 15 / 30 / 60 s delay re-score reads it (research/crypto_regimes.py). One HTTP call a pass, doubled on
# each 429 up to 60 s; "crypto_book": false in vigil-pc.cfg switches it off.
def _book_paths():
    base = os.environ.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "crypto_book_pc.db"), os.path.join(base, "crypto_book_pc.json")


def book_once(state, now, url, tok, api=None):
    """One step of the lane: a paced read, and an upload when one is due. `state` carries the upload marker
    and the times; returns the seconds to sleep."""
    import crypto_terminal as CT
    api = api or _api
    try:
        CT.book_tick(now)
    except Exception as e:                       # a refused or failed read: the next pass tries again
        print(f"[vigil-pc] book read failed ({type(e).__name__}: {e})")
    if now - state.get("uploaded_at", 0) >= CT.BOOK_UPLOAD_S:
        rows = CT.book_export(state.get("after_ts", 0), CT.BOOK_UPLOAD_MAX_ROWS)
        if len(rows) == CT.BOOK_UPLOAD_MAX_ROWS and rows[0][1] != rows[-1][1]:
            # a full batch may cut one moment's markets in two: send only whole moments, so the marker
            # (the last moment sent) neither skips nor repeats a row
            rows = [r for r in rows if r[1] < rows[-1][1]]
        if rows:
            try:
                api(url, tok, "/api/crypto/book", data=json.dumps({"rows": rows}).encode(),
                    headers={"Content-Type": "application/json"}, timeout=30)
                state["after_ts"] = rows[-1][1]
            except Exception as e:
                print(f"[vigil-pc] book upload failed ({type(e).__name__}: {e}); kept for the next one")
        state["uploaded_at"] = now
    if now - state.get("pruned_at", 0) >= 6 * 3600:
        CT.prune(now)
        state["pruned_at"] = now
    return CT._book["every"]


def book_main():
    if _cfg_value("crypto_book") is False:
        print("[vigil-pc] crypto book recorder off (vigil-pc.cfg)")
        return 0
    url, tok = _config()
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass
    db, marker = _book_paths()
    os.environ["CRYPTO_DB"] = db
    import crypto_terminal as CT
    if not CT.ENABLED:
        return 0
    CT.init_db()
    state = {}
    if os.path.exists(marker):
        try:
            with open(marker) as fh:
                state = json.load(fh)
        except (OSError, ValueError):
            state = {}
    print("[vigil-pc] crypto book recorder: every ~5 s, uploads every 3 min")
    while True:
        wait = book_once(state, time.time(), url, tok)
        try:
            with open(marker, "w") as fh:
                json.dump({"after_ts": state.get("after_ts", 0)}, fh)
        except OSError as e:
            print(f"[vigil-pc] book marker not saved ({e})")
        time.sleep(wait)


def eval_main():
    """The evaluator's poller: every EVAL_POLL_S, the server's pending
    evaluation requests, answered one by one. pc_loop keeps one running beside
    the cycle and the boards pass and stops it for an update. Low priority: a
    slate's first request simulates its final worlds (once, then cached), and
    a tournament build must keep the cores."""
    url, tok = _config()
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass                                     # Windows: the loop's process priority stands
    # The GPU for the field's thresholds (dfs_evaluate.field_thresholds; each job's first chunk is checked
    # against the CPU cell by cell, and anything else answers on the CPU). "gpu": true / false in
    # vigil-pc.cfg decides; with no "gpu" key it is ON wherever CuPy is installed -- the owner, 2026-11-26,
    # leaving for Thanksgiving: "add the GPU stuff ... so we can do this while I'm not home" (the config is
    # on the PC and cannot be edited from away; vigil-pc.bat is frozen on purpose).
    g = _cfg_value("gpu")
    if g is None:
        import importlib.util
        g, why = importlib.util.find_spec("cupy") is not None, "automatic"
    else:
        g, why = bool(g), "vigil-pc.cfg"
    if g:
        os.environ["VIGIL_GPU"] = "1"
        hb = _cfg_value("gpu_hist_batch")
        os.environ["VIGIL_GPU_HIST_BATCH"] = str(hb if isinstance(hb, int) and hb > 0 else EVAL_GPU_HIST_BATCH)
    print(f"[vigil-pc] evaluator: {'GPU' if g else 'CPU'} ({why}"
          + (f"; {os.environ['VIGIL_GPU_HIST_BATCH']} worlds a histogram call; every job verified against the CPU)"
             if g else ")"))
    while True:
        try:
            reqs = _api(url, tok, "/api/dfs/eval/requests").get("requests") or []
        except Exception as e:
            print(f"[vigil-pc] eval poll failed ({type(e).__name__})")
            reqs = []
        for r in reqs:
            pcstamp.banner("eval", f"{len(r.get('lineups') or [])} lineup(s) on draft group {r.get('dg')}")
            import pc_activity
            with pc_activity.busy("eval", f"lineup evaluation, draft group {r.get('dg')}"):
                _eval_one(url, tok, r)
        time.sleep(EVAL_POLL_S)


# The watcher (2026-12-04; the owner: "is there a way to make the batch file automatically pull and refresh so I
# dont have to wait"). A standings export used to wait for the cycle, which runs after the tournament builds and
# the nightly deep jobs (minutes, or a couple of hours on a Saturday), and a DraftKings read the server was
# refused for the 5-minute boards pass. pc_loop keeps one `pc_worker.py --watch` beside them; every WATCH_POLL_S
# it asks the server what it was refused and looks at pc-standings. A file runs a standings pass once it has
# held still for one look (a download or a copy in progress keeps growing), and the summaries upload at once.
WATCH_POLL_S = 15
WATCH_QUIET_S = 600                         # a failing look is reported at most this often


def _standings_snapshot():
    """{relative name: (size, mtime)} of every export in both drop folders, for the watcher's change test."""
    import dk_standings
    import dk_standings_nba
    out = {}
    for d in (dk_standings.DROP_DIR, dk_standings_nba.DROP_DIR):
        for fn in dk_standings.export_names(d):
            try:
                st = os.stat(os.path.join(d, fn))
            except OSError:
                continue
            out[os.path.join(d, fn)] = (st.st_size, int(st.st_mtime))
    return out


def watch_step(state, snapshot=None, standings=None, relay=None, sync=None):
    """One look: the relay, then the standings folders. `state` carries "prev" (the last look) and "done" (the
    look the last pass ran on) between calls. A pass runs when the folders differ from the last pass's look AND
    match the look before this one (unchanged for a whole interval); so the watcher's first two looks run one
    pass (a file dropped while it was down), and a download still growing waits. Returns what ran."""
    ran = {"relay": 0, "standings": None}
    if relay is not None:
        ran["relay"] = relay()
    cur = (snapshot or _standings_snapshot)()
    if cur != state.get("done") and cur == state.get("prev"):
        import pc_activity                    # a new export (up to 832k entries) is heavy work: the AI stands aside
        with pc_activity.busy("heavy", "standings intake (a new export)"):
            wrote = (standings or _task_standings)()
        ran["standings"] = wrote
        # None: another pass held the folder and may have listed it before this file arrived -- look again on
        # the next look instead of marking it read (it would otherwise wait for the cycle, hours behind a build)
        if wrote is not None:
            state["done"] = cur
            if wrote and sync is not None:
                sync()
    state["prev"] = cur
    return ran


# Late swap on the owner's saved lineups, by itself (2026-12-23; the owner: "could you have it actually run the late swap
# then email me if there's a better lineup option?"). The site knows the lineups, the statuses and the projections and
# runs the swap (/api/pc/swaps); this PC keeps the time and sends the email. A thread of its own beside the watcher: a
# standings file can hold the watcher for minutes, and a look is worth nothing after the games start.
SWAP_POLL_S = 30
SWAP_TRIES = 3                              # a look the site could not make: again a minute later, then he is told
SWAP_RETRY_S = 60
SWAP_WAITS = 3                              # a look put off for a starting five the PC is still playing: this often at most
SWAP_HURRY_S = 8 * 60                       # a few points are not worth a scramble: a merely better lineup he would have
                                            # less than this to enter is left on his page. A man who is out is always told


def swap_step(state, api, now=None):
    """One pass: what looks are owed (the last list stands while the site restarts), each due one made and mailed when
    there is something to change. `api(body)` asks /api/pc/swaps (None: the list). `state` is kept between passes.
    Returns [(lineup id, what happened)]."""
    import notify
    now = time.time() if now is None else now
    try:
        got = api(None)
        state["looks"], state["ahead"] = got["looks"], float(got["now"]) - now      # by the site's clock, not this PC's
    except Exception as e:
        if now - state.get("said", 0) > WATCH_QUIET_S:
            state["said"] = now
            print(f"[vigil-pc] late swap: the site did not answer ({type(e).__name__}) - it keeps asking")
    t, did = now + state.get("ahead", 0.0), []
    tries = state["tries"] = {k: v for k, v in (state.get("tries") or {}).items() if k[1] > t}
    waits = state["waits"] = {k: v for k, v in (state.get("waits") or {}).items() if k[1] > t}
    held = state["held"] = {k: v for k, v in (state.get("held") or {}).items() if k[1] > t}
    for look in state.get("looks") or []:
        if not look["due_ts"] <= t < look["wave_ts"]:
            continue
        for ident in look["ids"]:
            key = (ident, look["wave_ts"], look["due_ts"])
            n, last = tries.get(key, (0, 0))
            if n >= SWAP_TRIES or now - last < SWAP_RETRY_S:
                continue
            n += 1
            tries[key] = (n, now)
            try:
                # wait_ok: the site may answer "again in a minute" (DraftKings has just marked a starting five and
                # this PC is still playing it). That is not a try, and after SWAP_WAITS of them it is not offered.
                v = api({"id": ident, "wait_ok": waits.get(key, 0) < SWAP_WAITS})
            except Exception as e:
                v = {"error": f"the site did not answer ({type(e).__name__})", "silent": True}
            v.setdefault("id", ident)
            if v.get("wait") is True and not v.get("act") and waits.get(key, 0) < SWAP_WAITS:
                waits[key] = waits.get(key, 0) + 1
                if isinstance(v.get("held"), dict):
                    # what the look found before it was put off, with what an email about it says (when he saved the
                    # lineup, the slate's next start) and when it was made
                    held[key] = dict(v["held"], held_ts=now,
                                     **{k: v[k] for k in ("saved_ts", "sport", "next_ts") if v.get(k) is not None})
                tries[key] = (n - 1, now)                    # asked again in a minute, with every try it had
                did.append((ident, "waiting"))
                print(f"[vigil-pc] late swap, {look['sport'].upper()}, games at {notify._mt_time(look['wave_ts'])}: "
                      "the starters were just marked, looking again in a minute")
                continue
            if v.get("silent") and n >= SWAP_TRIES and key in held:
                # the site put this look off and then stopped ANSWERING: the answer it had made is the look's, not
                # "run Late swap yourself" (the second review: two waits, three dropped calls, and a look that had
                # found nothing to change mailed him to look himself). Only silence: a look that ran again and could
                # not be made (no fresh injury read, no projections) is still told, whatever was held.
                h = held[key]
                age = f"this answer was made {max(1, round((now - h.get('held_ts', now)) / 60))} min ago; the site has not answered since"
                v = dict(h, id=ident, note="; ".join(x for x in (h.get("note"), age) if x))
            if v.get("gone"):
                got = "deleted"
            elif v.get("act") and not (v.get("out") or v.get("doubt")) and (v.get("by_ts") or look["wave_ts"]) - t < SWAP_HURRY_S:
                got = "better, but too late to act on"
            elif v.get("act"):
                pcstamp.banner("swap", f"{look['sport'].upper()}: something to change, emailing you")
                got = _notify(lambda N: N.swap_found(look, v))
            elif not v.get("error"):
                got = "nothing better"
            elif n < SWAP_TRIES:
                got = "again"
            elif any(x["sport"] == look["sport"] and x["wave_ts"] == look["wave_ts"] and ident in x["ids"]
                     and t < x["due_ts"] <= min(t + 1200, look["wave_ts"] - 600) for x in state["looks"]):
                got = "not made, the next look is soon"       # half an hour before, with another at fifteen minutes
            else:
                got = _notify(lambda N: N.swap_unrun(look, v))
            if got not in ("again", "failed"):               # an email Gmail refused is tried again too
                tries[key] = (SWAP_TRIES, now)
            did.append((ident, got))
            print(f"[vigil-pc] late swap, {look['sport'].upper()}, games at {notify._mt_time(look['wave_ts'])}: {got}"
                  + (f" ({v['error']})" if v.get("error") else ""))
    return did


def _swap_loop(url, tok):
    import errlog
    import notify

    def api(body):
        return _api(url, tok, "/api/pc/swaps", data=None if body is None else json.dumps(body).encode(), timeout=90,
                    headers={"Content-Type": "application/json", "X-PC-Email": notify.state()})
    state = {}
    while True:
        try:
            swap_step(state, api)
        except Exception as e:
            errlog.note("WATCH-swap", e)
        time.sleep(SWAP_POLL_S)


def watch_main():
    """The watcher's loop (pc_loop._watch_lane). `"watch": false` in vigil-pc.cfg exits at once (0)."""
    if _cfg_value("watch") is False:
        print("[vigil-pc] watcher off (vigil-pc.cfg)")
        return 0
    url, tok = _config()
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass                                     # Windows: the loop's process priority stands
    relay_on = _cfg_value("dk_relay") is not False
    print(f"[vigil-pc] watcher: pc-standings and the DraftKings relay every {WATCH_POLL_S} s"
          + ("" if relay_on else " (relay off in vigil-pc.cfg)"))
    state, said = {}, 0.0
    threading.Thread(target=_swap_loop, args=(url, tok), daemon=True).start()

    def _sync():
        try:
            n = _sync_kind(url, tok, "deep")
            print(f"[vigil-pc] watcher: {n} summary file(s) sent to the site")
        except Exception as e:
            print(f"[vigil-pc] watcher: upload failed ({type(e).__name__}: {e}) - the cycle's sync sends it later")

    while True:
        try:
            watch_step(state, relay=(lambda: _task_dk_relay(url, tok, quiet=True)) if relay_on else None,
                       sync=_sync)
        except Exception as e:
            import errlog
            errlog.note("WATCH-step", e)
            if time.time() - said > WATCH_QUIET_S:
                print(f"[vigil-pc] watcher: a look failed ({type(e).__name__}: {e}) - it keeps looking")
                said = time.time()
        time.sleep(WATCH_POLL_S)


# ---- the NBA lane (pc_worker.py --nba): the injury watch's recalculations, played here ---------------------------
# The server's injury watch (nba_dfs_live) reads ESPN and decides WHAT changed; since 2026-12-05 the PC alone plays
# the night again (the owner: "I'd rather have everything run on the computer and not render"; 50,000 worlds --
# measured 34 s and +122 MB a TWO-game night on one core -- do not fit the server). Every NBA_POLL_S the lane asks
# the token door for the requests it owes, plays each new one on nba_dfs_proj.pc_workers() processes (identical to
# one) and uploads the result, then its small summary (the server's watch applies the summary on its next pass).
NBA_POLL_S = 20


def _nba_recalc(date, req):
    import nba_dfs_live
    import nba_dfs_proj
    return nba_dfs_live.recalc(date, req["payload"], workers=nba_dfs_proj.pc_workers(), req=req)


def _upload_nba(url, tok, date):
    """The night's recalculation, then its summary (in that order: the summary is what the server's watch applies,
    and the card reads the result it points to). Raises on a failed upload, so the lane sends it again."""
    import gzip
    import artifacts
    import nba_dfs_live
    import boardshare
    for name in (nba_dfs_live.RECALC_FILE + date, nba_dfs_live.RES_PREFIX + date):
        fn = os.path.basename(boardshare._path(name, "pkl"))
        path = os.path.join(boardshare._DIR, fn)
        if name.startswith(nba_dfs_live.RECALC_FILE) and not name.startswith(nba_dfs_live.RES_PREFIX) \
                and not os.path.exists(path):
            continue                            # a failure's answer: no result was written, the summary says why
        with open(path, "rb") as fh:
            body = gzip.compress(fh.read())
        try:
            res = _api(url, tok, f"/api/art/upload?kind=boards&name={fn}&schema={artifacts.SCHEMA}", data=body,
                       headers={"Content-Encoding": "gzip", "Content-Type": "application/octet-stream"}, timeout=300)
        except urllib.error.HTTPError as e:
            if e.code == 400:
                # the server refuses it for good (its 64 MB cap on the inflated file): sending it every 20 s cannot
                # help -- said and ledgered. A refused RESULT turns its summary into a failure for these inputs, so
                # the card says why instead of "waiting for the PC" all night (Fable's re-review); the card keeps the
                # last projection it had
                import errlog
                errlog.note("PCNBA-size", e, path=fn, msg=f"{len(body) // 1024} KB gzipped refused by the server")
                print(f"[vigil-pc] NBA lane: {fn} refused by the server ({e}) - not sent again")
                if name == nba_dfs_live.RECALC_FILE + date:
                    summ, _age = boardshare.get(nba_dfs_live.RES_PREFIX + date, None)
                    if isinstance(summ, dict):
                        boardshare.put(nba_dfs_live.RES_PREFIX + date, dict(
                            summ, players=None, changes=[],
                            why="the recalculated night was too large for the server to accept (PCNBA-size)"))
                    continue
                return
            raise
        if not res.get("adopted"):
            raise RuntimeError(f"{fn} not adopted: {res}")


# The owner's second minutes model (nba_dfs_live.ALT; 2026-12-22, his words: the second simulation runs "after the
# default sim ... so pre-lock injury rebuilds don't get slowed down"). Played only when a look finds nothing else to
# do, in a child of its own, and the lane keeps asking the server while it runs: an injury recalculation owed, the
# switch turned off or the night's inputs moved stops it at once (it is asked again on the new inputs).
# Once, not for ever: with news every few minutes it was stopped each time and never landed, on the one set of numbers
# he builds on (Christmas 2026-12-25; the owner: "I'd rather have it working before the next games than miss out").
# Stopped once, a night's next try is played to its end, at most NBA_ALT_HOLD_S; the injury recalculation follows it.
NBA_ALT_LOOK_S = 5
NBA_ALT_HOLD_S = 420
NBA_ALT_MAX_S = 900


def _alt_spawn(r):
    """The child that plays one night on the second model (nba_dfs_live.alt_child), its request already written. Its
    stdin stays open: it ends when this process does. Its answer is a file; nothing reads what it prints."""
    import subprocess
    proc = subprocess.Popen(
        [sys.executable, "-c", "import os\ntry:\n    os.nice(10)\nexcept (AttributeError, OSError):\n    pass\n"
         "import nba_dfs_live; nba_dfs_live.alt_child()"],
        cwd=_HERE, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_own_group())
    proc.stdin.write(json.dumps(r).encode("utf-8") + b"\n")
    proc.stdin.flush()
    return proc


def _nba_owed(q, done):
    """True for an injury recalculation the server owes that this process has not played (nba_step's own test)."""
    return bool(q.get("date") and q.get("sig") and isinstance(q.get("payload"), dict)
                and done.get(q["date"]) != (q["sig"], q.get("req_ts")))


def _nba_alt(r, api, done, spawn=None, stop=None, sleep=time.sleep, clock=time.time, hold=False):
    """Play one request of the second minutes model: "played" (its answer is on disk, a failure's included), or why it
    was stopped -- "injury" (the watch owes a recalculation: that comes first) or "moved" (this request is no longer
    the one asked for). `hold`: this night's last try was stopped, so for NBA_ALT_HOLD_S neither stops this one while
    the night is still asked for. The child never outlives this call. `spawn` / `stop` / `sleep` / `clock` are for the
    guards."""
    import subprocess
    import nba_dfs_live
    d, me = r["date"], (r["date"], r["sig"], r.get("req_ts"))
    proc, why, t = (spawn or _alt_spawn)(r), None, clock()
    try:
        while why is None and proc.poll() is None:
            sleep(NBA_ALT_LOOK_S)
            if clock() - t > NBA_ALT_MAX_S:
                why = "late"
                break
            try:
                got = api("/api/pc/nba/recalc")
            except (OSError, ValueError):
                continue                         # the site is restarting: nobody can ask for anything meanwhile
            if hold and clock() - t <= NBA_ALT_HOLD_S and any(q.get("date") == d for q in got.get("alt") or []):
                continue
            if any(_nba_owed(q, done) for q in got.get("requests") or []):
                why = "injury"
            elif not any((q.get("date"), q.get("sig"), q.get("req_ts")) == me for q in got.get("alt") or []):
                why = "moved"
    finally:
        if proc.poll() is None:
            (stop or _stop_tree)(proc)
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                print(f"[vigil-pc] NBA lane: the second minutes model's process {proc.pid} did not stop in 30 s")
        elif why in ("injury", "moved") and proc.returncode == 0:
            why = None                           # it finished in the same look: its answer is whole
    if why == "late":
        nba_dfs_live._alt_answer(d, r, why=f"the simulation took over {NBA_ALT_MAX_S // 60} minutes")
        return "played"
    if why:
        return why
    if proc.returncode != 0:
        nba_dfs_live._alt_answer(d, r, why=f"the simulation stopped (exit {proc.returncode})")
    return "played"


def _upload_alt(url, tok, date):
    """The night on the second minutes model, then its small answer (that order: the answer says the night is there).
    A failure's answer goes alone. Raises on a failed upload, so the lane sends it again."""
    import gzip
    import artifacts
    import boardshare
    import nba_dfs_live as L
    res, _age = boardshare.get(L.ALT_RES + date, None)
    for name in ([] if (res or {}).get("why") else [L.ALT_FILE + date]) + [L.ALT_RES + date]:
        fn = os.path.basename(boardshare._path(name, "pkl"))
        with open(os.path.join(boardshare._DIR, fn), "rb") as fh:
            body = gzip.compress(fh.read())
        try:
            got = _api(url, tok, f"/api/art/upload?kind=boards&name={fn}&schema={artifacts.SCHEMA}", data=body,
                       headers={"Content-Encoding": "gzip", "Content-Type": "application/octet-stream"}, timeout=300)
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise
            import errlog
            errlog.note("PCNBA-size", e, path=fn, msg=f"{len(body) // 1024} KB gzipped refused by the server")
            if name == L.ALT_RES + date:
                return
            L._alt_answer(date, res or {}, why="the night was too large for the server to accept (PCNBA-size)")
            continue
        if not got.get("adopted"):
            raise RuntimeError(f"{fn} not adopted: {got}")


def _alt_look(url, tok, asked, api, done, alt, play=None, upload=None):
    """The second minutes model's turn in a look that found no injury recalculation: send an answer a failed upload
    left behind, then play the first request this process has not answered. `alt`: the lane's own memory {"done":
    {date: (sig, req_ts)}, "unsent": set of dates, "sending": the upload under way}. Returns "injury" when it was
    stopped for one (look again at once). A night is ~15 MB to send, so it goes on a thread of its own: the lane is
    back to asking for injury recalculations while it does."""
    import pcstamp
    upload = upload or _upload_alt

    def send(d):
        try:
            upload(url, tok, d)
            alt["unsent"].discard(d)
        except Exception as e:
            alt["unsent"].add(d)
            print(f"[vigil-pc] NBA lane: {d} second minutes model: upload failed ({type(e).__name__}: {e}) - "
                  "sending it again")

    def sending(d):
        alt["sending"] = threading.Thread(target=send, args=(d,), daemon=True)
        alt["sending"].start()
    if alt.get("sending") is not None and alt["sending"].is_alive():
        return None
    if alt["unsent"]:
        sending(sorted(alt["unsent"])[0])
        return None
    for r in asked:
        d, key = r.get("date"), (r.get("sig"), r.get("req_ts"))
        if not d or not r.get("sig") or not isinstance(r.get("payload"), dict) or alt["done"].get(d) == key:
            continue
        pcstamp.banner("nba", [f"{d}: the second minutes model (your switch is on) -- "
                               f"{len(r['payload'].get('pool') or [])} players, 50,000 worlds",
                               "it stops at once if the injury watch needs a recalculation"])
        t = time.time()
        import pc_activity
        stops = alt.setdefault("stops", {})
        with pc_activity.busy("nba", f"NBA second minutes model {d} (50,000 worlds)"):
            how = (play or _nba_alt)(r, api, done, hold=bool(stops.get(d)))
        stops[d] = 0 if how == "played" else stops.get(d, 0) + 1
        if how != "played":
            print(f"[vigil-pc] NBA lane: {d} second minutes model stopped after {time.time() - t:.0f} s: "
                  + ("an injury recalculation comes first" if how == "injury" else "the night's inputs moved"))
            return how
        alt["done"][d] = key
        print(f"[vigil-pc] NBA lane: {d} second minutes model answered in {time.time() - t:.0f} s")
        sending(d)
        return None                              # one a look: the injury watch is asked again first
    return None


def nba_step(url, tok, done, unsent, api=None, run=None, upload=None, alt=None):
    """One look of the NBA lane: send any answer a failed upload left behind, then play each request the server
    owes that this process has not answered (`done`: {date: (sig, req_ts)} -- the same inputs asked again, after a
    failure or to undo a superseded answer, are a new request). Returns the dates
    recalculated. `api` / `run` / `upload` are for the guards. `alt` (_alt_look's memory; None: never) lets a look
    that recalculated nothing and owes no upload play the owner's second minutes model; alt["again"] says it was
    stopped for an injury recalculation, which the lane looks for again at once."""
    import pcstamp
    api = api or (lambda path: _api(url, tok, path, timeout=60))
    run = run or _nba_recalc
    upload = upload or _upload_nba
    for d in list(unsent):
        try:
            upload(url, tok, d)
            unsent.discard(d)
        except Exception as e:
            print(f"[vigil-pc] NBA lane: {d} upload failed again ({type(e).__name__}: {e}) - retrying")
    got = api("/api/pc/nba/recalc")
    out = []
    for r in got.get("requests") or []:
        d, sig = r.get("date"), r.get("sig")
        key = (sig, r.get("req_ts"))
        if not _nba_owed(r, done):
            continue
        n_pool = len(r["payload"].get("pool") or [])
        pcstamp.banner("nba", [f"{d}: the injury watch saw a change -- {n_pool} players, 50,000 worlds"])
        t = time.time()
        try:
            import pc_activity
            with pc_activity.busy("nba", f"NBA recalculation {d} (50,000 worlds)"):
                res = run(d, r)
        except Exception as e:
            import errlog
            import nba_dfs_live
            errlog.note("PCNBA-recalc", e, path=d)
            res = nba_dfs_live._answer(d, r, {"players": None,
                                              "why": f"the PC's recalculation failed ({type(e).__name__})"})
        ok = isinstance(res, dict) and res.get("players") is not None
        print(f"[vigil-pc] NBA lane: {d} " + (f"recalculated in {time.time() - t:.0f} s" if ok else
                                               f"not recalculated: {(res or {}).get('why')}"))
        secs = time.time() - t
        done[d] = key
        try:
            upload(url, tok, d)
        except Exception as e:
            unsent.add(d)
            print(f"[vigil-pc] NBA lane: {d} upload failed ({type(e).__name__}: {e}) - sending it again")
        # after the upload: an SMTP stall must never hold a time-critical injury recalculation off the site
        _notify(lambda N: N.nba_recalc(d, n_pool, secs, ok, (res or {}).get("why")))
        out.append(d)
    if alt is not None:
        alt["again"] = False
        if not out and not unsent:
            alt["again"] = _alt_look(url, tok, got.get("alt") or [], api, done, alt) == "injury"
    return out


def nba_main():
    """The NBA lane's loop (pc_loop._nba_lane). `"nba_recalc": false` in vigil-pc.cfg exits at once (0)."""
    if _cfg_value("nba_recalc") is False:
        print("[vigil-pc] NBA lane off (vigil-pc.cfg)")
        return 0
    url, tok = _config()
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass                                     # Windows: the loop's process priority stands
    import nba_dfs_proj
    print(f"[vigil-pc] NBA lane: the injury watch's recalculations every {NBA_POLL_S} s, 50,000 worlds on "
          f"{nba_dfs_proj.pc_workers()} processes")
    done, unsent, said = {}, set(), 0.0
    alt = {"done": {}, "unsent": set(), "again": False}
    while True:
        try:
            nba_step(url, tok, done, unsent, alt=alt)
            if alt["again"]:
                continue                         # stopped for an injury recalculation: play that now, not in 20 s
        except Exception as e:
            import errlog
            errlog.note("PCNBA-step", e)
            if time.time() - said > WATCH_QUIET_S:
                print(f"[vigil-pc] NBA lane: a look failed ({type(e).__name__}: {e}) - it keeps looking")
                said = time.time()
        time.sleep(NBA_POLL_S)


# ---- Vigil AI's lane (pc_loop._ai_lane; research/reports/vigil_ai_plan.md AI-C, 2026-12-08) ------------------------
# The site queues the owner's questions (ai_queue); this lane claims one at a time through the token door, answers it
# with the local model (ai_provider.answer: Ollama at 127.0.0.1 only, tools = the site's own READ routes fetched here
# with the token, the answer grounded) and posts the result back. Ollama not running is an answer too ("the local
# model is not answering"), so a question never sits ten minutes for nothing while the PC is on.
AI_POLL_S = 5                       # a question waits at most this long for the PC to notice it
AI_QUIET_S = 600                    # a lane that keeps failing says so at most this often
AI_READ_CAP = 32 * 1024 * 1024      # a tool's body is cut past this (every tool's own cap is far smaller)


class _AINoRedirect(urllib.request.HTTPRedirectHandler):
    """The tools' token never follows a redirect: a 3xx is answered as the refusal it is (defence in depth -- the
    registry builds every path on this server, and the server redirects none of them)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_AI_OPENER = urllib.request.build_opener(_AINoRedirect)


def _ai_fetch(url, tok):
    """The tools' GET: (status, body bytes) for one of the server's own routes, the token in the header. Only a path
    under /api/ on this server: the registry builds every url, and anything else is refused here too."""
    def fetch(path, timeout):
        if not (isinstance(path, str) and path.startswith("/api/") and "//" not in path and "\\" not in path):
            raise ValueError("Vigil AI reads only this site's /api/ routes")
        req = urllib.request.Request(url + path, headers={
            "X-Sim-Token": tok, "User-Agent": "vigil-pc-ai", "X-PC-Commit": _git_commit()})
        try:
            with _AI_OPENER.open(req, timeout=timeout) as r:
                return r.status, r.read(AI_READ_CAP + 1)
        except urllib.error.HTTPError as e:
            try:
                body = e.read(65536)
            except Exception:                    # a refusal with no readable body is still a refusal
                body = b""
            return e.code, body
    return fetch


AI_PROGRESS_S = 15                  # the lane's heartbeat to the server while it holds a question or does idle work
AI_RES_EVERY_S = 15                 # free RAM / VRAM read at most this often (the CIM fallback starts PowerShell)
AI_IDLE_RETRY_S = 300               # idle work (a JSON check, a benchmark) that found no room waits this long
AI_BENCH_RETRY_S = 24 * 3600        # a benchmark that failed is tried again a day later, never in a loop
AI_BEAT_TIMEOUT_S = 15              # a heartbeat's own wait: well inside pc_activity.ROOM_WAIT_S (90 s)
AI_SNAP_HEAVY_S = 300               # while Vigil works, the lane reports its last view instead of reading Ollama
AI_RESULT_RETRY_S = 150             # a finished answer's post is retried this long (inside the lease's 180 s margin)
AI_CHECK_BACKOFF_S = (300, 3600, 86400)   # a JSON check the MACHINE failed waits 5 min, then 1 h, then a day
AI_RESULT_RETRY_EVERY_S = 10


def _ai_state_path():
    return os.path.join(os.environ.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache"), "ai",
                        "state.json")


def _ai_state_load(path=None):
    try:
        with open(path or _ai_state_path()) as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = {}
    st = st if isinstance(st, dict) else {}
    for k in ("checks", "bench", "bench_tried", "probe"):
        st[k] = st.get(k) if isinstance(st.get(k), dict) else {}
    st.pop("_mtime", None)
    try:
        st["_mtime"] = os.path.getmtime(path or _ai_state_path())
    except OSError:
        pass
    return st


def _ai_merge(mine, disk):
    """Two copies of the lane's record merged entry by entry: per model, the verdict reached LATER wins (its `at`); an
    entry only one side has is kept. The lane and a command-line probe or benchmark are separate processes that each
    hold a copy (Fable's review, 2026-12-09: the lane's save erased the probe's PASS, and the lane never saw it)."""
    out = {}
    for k in ("checks", "bench", "bench_tried", "probe"):
        a = mine.get(k) if isinstance(mine.get(k), dict) else {}
        b = disk.get(k) if isinstance(disk.get(k), dict) else {}
        merged = dict(b)
        for n, v in a.items():
            w = b.get(n)
            if isinstance(v, dict) and isinstance(w, dict) and float(w.get("at") or 0) > float(v.get("at") or 0):
                continue
            merged[n] = v
        out[k] = merged
    return out


def _ai_state_save(st, path=None):
    path = path or _ai_state_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        merged = _ai_merge(st, _ai_state_load(path))
        st.update(merged)                     # this process now holds what the other one recorded too
        with open(path + ".tmp", "w") as fh:
            json.dump(merged, fh)
        os.replace(path + ".tmp", path)
        st["_mtime"] = os.path.getmtime(path)
    except OSError as e:
        import errlog
        errlog.note("PCAI-state", e)


def _ai_state_refresh(st, path=None):
    """Take in what another process recorded since this one last read or wrote the file (by its mtime)."""
    path = path or _ai_state_path()
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return False
    if mt == st.get("_mtime"):
        return False
    st.update(_ai_merge(st, _ai_state_load(path)))
    st["_mtime"] = mt
    return True


class _AIStop(Exception):
    """The server said stop (409): the question was cancelled on the page, expired or its lease lapsed."""


def _ai_ctx(url, tok):
    """Everything the lane touches, in one place so the guards can stand in for the server, Ollama and the clock."""
    import types
    import ai_bench
    import ai_provider
    import ai_resources
    import pc_activity
    cfg = ai_resources.load_cfg()
    cache = {"at": 0.0, "val": None}
    state = _ai_state_load()

    def resources():
        if cache["val"] is None or time.time() - cache["at"] >= AI_RES_EVERY_S:
            cache["val"] = {"ram": ai_resources.ram(), "vram": ai_resources.vram()}
            cache["at"] = time.time()
        try:
            up = ai_resources.loaded()
        except Exception:                 # Ollama off: nothing loaded
            up = []
        return dict(cache["val"], loaded=up)

    def api(path, body, timeout=60):
        try:
            return _api(url, tok, path, data=json.dumps(body, default=str).encode("utf-8"),
                        headers={"Content-Type": "application/json"}, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code == 409:
                raise _AIStop(path) from None
            raise

    try:
        reserve = float(cfg.get("ai_ram_reserve_gb", ai_resources.RAM_RESERVE_GB))
    except (TypeError, ValueError):
        reserve = ai_resources.RAM_RESERVE_GB
    return types.SimpleNamespace(
        cfg=cfg, api=api, fetch=_ai_fetch(url, tok), resources=resources,
        snapshot=lambda checks: ai_resources.snapshot(cfg, checks=checks, probes=state.get("probe"),
                                                      ram_fn=lambda: resources()["ram"],
                                                      vram_fn=lambda: resources()["vram"]),
        heavy=pc_activity.heavy, others=lambda: pc_activity.active(kinds=("ai", "arena")),
        # another PROCESS's model use (the arena, a CLI benchmark or probe, the lane): _ai_work stands aside for it
        rivals=lambda: [a for a in pc_activity.active(kinds=("ai", "arena")) if a.get("pid") != os.getpid()],
        marker=lambda label: pc_activity.busy("ai", label, room=False, force=True),
        fits=lambda name, spec, row, res: ai_resources.fits(
            name, spec, {name: {"size_gb": row.get("size_gb") or 0.0}}, res.get("ram"), res.get("vram"),
            res.get("loaded"), ram_reserve=max(0.0, reserve)),
        loaded=lambda: ai_resources.loaded(), unload=ai_resources.unload,
        answer=ai_provider.answer, json_check=ai_provider.json_check, bench=ai_bench.run, Cancel=ai_provider.Cancel,
        approved=lambda: ai_resources.approved(cfg)[0], state=state, save_state=_ai_state_save,
        refresh_state=lambda: _ai_state_refresh(state),
        sleep=time.sleep, clock=time.time, log=print, idle_after=[0.0],
        worker=f"lane-{os.getpid()}-{int(time.time())}", snap_cache={"at": 0.0, "val": None})


def _ai_status(ctx, snap, state, detail=None):
    heavy = ctx.heavy()
    return {"state": state, "detail": (str(detail)[:300] if detail else None), "models": snap["models"],
            "default": snap["default"], "problems": snap["problems"], "ollama": snap["ollama"],
            "resources": snap["resources"], "activity": [{"kind": a["kind"], "label": a["label"],
                                                          "since": a.get("since")} for a in heavy[:6]]}


def _ai_beat(ctx, snap, state, detail=None, job=None, phase=None):
    """The heartbeat: with a held question, its progress (raises _AIStop on a 409); otherwise the status alone."""
    st = _ai_status(ctx, snap, state, detail)
    # a short call: while it waits the lane is not looking for Vigil's jobs (a Render swap answers slowly), and a
    # heavy job waits at most ROOM_WAIT_S for the lane to stand aside
    if job is not None:
        ctx.api("/api/pc/ai/progress", {"id": job["id"], "lease": job["lease"], "phase": phase,
                                        "detail": detail, "status": st}, timeout=AI_BEAT_TIMEOUT_S)
    else:
        ctx.api("/api/pc/ai/claim", {"status": st, "want": False}, timeout=AI_BEAT_TIMEOUT_S)


def _ai_watch(ctx, snap, th, cancel, job, state, what, name):
    """While a model use runs on `th`: look every second; a Vigil job appearing cancels it at once (th.preempted_by
    names the job); report progress every AI_PROGRESS_S (a 409 stops it); return when it ends."""
    last = ctx.clock()
    while th.is_alive():
        th.join(1.0)
        if not th.is_alive():
            break
        heavy = ctx.heavy()
        if heavy:                             # 3. a Vigil job started: stop now, give the memory back
            th.preempted_by = heavy[0]["label"]
            cancel.set()
            th.join(30)
            return
        if ctx.clock() - last >= AI_PROGRESS_S:
            last = ctx.clock()
            try:
                _ai_beat(ctx, snap, state, f"{what} on {name}", job=job, phase="answering")
            except _AIStop:
                cancel.set()
                th.join(30)
                raise
            except Exception as e:            # the server slow or away: keep answering, keep watching
                import errlog
                errlog.note("PCAI-beat", e)
            heavy = ctx.heavy()               # and look again at once: the beat may have taken seconds
            if heavy:
                th.preempted_by = heavy[0]["label"]
                cancel.set()
                th.join(30)
                return


def _ai_work(ctx, snap, name, spec, row, fn, job=None, what="a question", state="answering"):
    """The one path every model use takes (an answer, a JSON check, a benchmark run): wait for room, take the "ai"
    marker, look again for Vigil's jobs (the race: whichever marker came second sees the first), unload any other
    approved model (one model at a time), then run fn(cancel) on a thread while looking every second -- a Vigil job
    appearing cancels the request at once (ai_provider.Cancel) and unloads the model. Returns (outcome, value):
    ("done", result), ("preempted", what ran), ("no_room", why: idle work never waits), or raises _AIStop."""
    last = -1e9
    rivals = getattr(ctx, "rivals", None) or (lambda: [])
    while True:                                   # 1. room: no Vigil job, no other model use, and the model fits now
        heavy = ctx.heavy()
        rival = rivals()
        if heavy:
            if job is None:
                return "preempted", heavy[0]["label"]
            why = "a Vigil job comes first: " + heavy[0]["label"]
        elif rival:                               # another process holds a model (Fable's S3: never two at once)
            if job is None:
                return "busy", rival[0].get("label")
            why = "another model use is running: " + str(rival[0].get("label"))
        else:
            ok, why, _figs = ctx.fits(name, spec, row, ctx.resources())
            if ok:
                break
            if job is None:
                return "no_room", why
        if ctx.clock() - last >= AI_PROGRESS_S:
            try:
                _ai_beat(ctx, snap, "waiting_resources", why, job=job, phase="waiting_resources")
            except _AIStop:
                raise
            except Exception as e:                # the site slow or mid-deploy: keep waiting, the next beat says so
                import errlog                     # (Fable's review: one failed call dropped a waiting question)
                errlog.note("PCAI-beat", e)
            last = ctx.clock()
        ctx.sleep(AI_POLL_S)
    retry = False
    with ctx.marker(f"{what} on {name}"):        # 2. the marker first, then the second look
        heavy = ctx.heavy()
        if heavy:
            return "preempted", heavy[0]["label"]
        rival = rivals()
        if rival:                                 # another process's model use took its marker meanwhile: stand down
            if job is None:
                return "busy", rival[0].get("label")
            retry = True                          # ...and wait for it with OUR marker released (Fable's review 3,
        else:                                     # N1: recursing inside the `with` held it, and an arena run that
            return _ai_run(ctx, snap, name, fn, job, what, state)    # began then waited on us as we on it)
    if retry:
        return _ai_work(ctx, snap, name, spec, row, fn, job=job, what=what, state=state)


def _ai_run(ctx, snap, name, fn, job, what, state):
    """_ai_work's part under the marker, once the second look found the PC free: unload any other approved model, beat,
    look once more, then run fn(cancel) on a thread while _ai_watch looks every second."""
    mine = set(ctx.approved())
    try:
        for m in ctx.loaded():
            if m["name"] != name and m["name"] in mine:
                ctx.unload(m["name"])
    except Exception as e:                    # Ollama not answering: the model call below says so honestly
        import errlog
        errlog.note("PCAI-unload", e, path=name)
    try:
        _ai_beat(ctx, snap, state, f"{what} on {name}", job=job, phase="answering")
    except _AIStop:
        raise
    except Exception as e:                    # the site slow or mid-deploy: answer anyway; a later beat reports it,
        import errlog                         # and a site gone for good lets the lease lapse honestly
        errlog.note("PCAI-beat", e)
    heavy = ctx.heavy()                       # the beat may have taken seconds: look again before loading
    if heavy:
        return "preempted", heavy[0]["label"]
    cancel = ctx.Cancel()
    box = {}

    def run():
        try:
            box["res"] = fn(cancel)
        except Exception as e:                # the work's own failure becomes its honest result
            import errlog
            errlog.note("PCAI-work", e, path=name)
            box["err"] = f"{type(e).__name__}"
    th = threading.Thread(target=run, daemon=True)
    th.start()
    try:
        _ai_watch(ctx, snap, th, cancel, job, state, what, name)
    except KeyboardInterrupt:                 # the owner stopped it (Ctrl+C): the request is cancelled, never left
        cancel.set()                          # generating with no marker held (Fable's S4)
        th.join(10)
        try:
            ctx.unload(name)
        except Exception as e:
            import errlog
            errlog.note("PCAI-unload", e, path=name)
        raise
    pre = getattr(th, "preempted_by", None)
    if pre:
        try:
            ctx.unload(name)
        except Exception as e:
            import errlog
            errlog.note("PCAI-unload", e, path=name)
        return "preempted", pre
    if "res" not in box:
        return "done", {"text": "Vigil AI hit an internal error and could not answer.", "removed": [],
                        "audit": [], "turns": 0, "error": f"internal: {box.get('err')}"}
    return "done", box["res"]


def _ai_row(snap, name):
    return next((r for r in snap["models"] if r["name"] == name), None)


def _ai_job(ctx, snap, job):
    """Answer one claimed question with exactly the model it names (the PC's default when it names none). A model not
    offered is refused in words -- no other model is ever used in its place."""
    name = job.get("model") or snap["default"]
    row, spec = _ai_row(snap, name), ctx.approved().get(name)
    if not row or not spec or not row["eligible"]:
        why = (row or {}).get("why") or "it is not on vigil-pc.cfg's approved list"
        ctx.api("/api/pc/ai/result", {"id": job["id"], "lease": job["lease"], "result": {
            "text": f"Vigil AI could not use {name}: {why}. No other model was used in its place.",
            "removed": [], "audit": [], "turns": 0, "model": name, "error": "model unavailable"}})
        return "refused"
    timeout = int(job.get("timeout_s") or spec["timeout_s"])
    pcstamp.banner("ai", [f"question {job['id']}: {' '.join(str(job.get('question') or '').split())[:60]}",
                          f"model {name}, up to {timeout // 60} min"])

    import ai_reasoning

    def fn(cancel):                   # every turn streamed and watched under the model's own controls (ai_reasoning)
        return ctx.answer(job.get("question"), ctx.fetch, model=name, context=job.get("context"),
                          deadline_s=timeout, think=spec["think"], num_ctx=spec["num_ctx"], cancel=cancel,
                          controls=ai_reasoning.controls(spec))
    try:
        outcome, val = _ai_work(ctx, snap, name, spec, row, fn, job=job, what=f"question {job['id']}")
    except _AIStop:
        ctx.log("[vigil-pc] Vigil AI: the question was cancelled on the page or expired; stopped")
        return "stopped"
    if outcome == "preempted":
        try:
            ctx.api("/api/pc/ai/requeue", {"id": job["id"], "lease": job["lease"],
                                           "why": f"paused: {val} needed the PC; it is answered after that"})
        except _AIStop:
            pass
        ctx.log(f"[vigil-pc] Vigil AI: paused for {val}; the question waits")
        return "preempted"
    res = dict(val or {}, model=name)
    t_post = ctx.clock()
    while True:                       # a finished answer is worth waiting for: a Render swap after a push takes 1-3 min
        try:
            ctx.api("/api/pc/ai/result", {"id": job["id"], "lease": job["lease"], "result": res})
            break
        except _AIStop:
            ctx.log("[vigil-pc] Vigil AI: the site did not take the answer (cancelled or expired)")
            return "stopped"
        except Exception as e:        # Fable's review: one failed post lost the answer; the lease keeps LEASE_MARGIN_S
            import errlog
            errlog.note("PCAI-result", e)
            if ctx.clock() - t_post >= AI_RESULT_RETRY_S:
                ctx.log("[vigil-pc] Vigil AI: the site would not take the answer; it was not delivered")
                return "undelivered"
            ctx.sleep(AI_RESULT_RETRY_EVERY_S)
    ctx.log(f"[vigil-pc] Vigil AI: answered in {(res.get('ms') or 0) / 1000:.1f} s on {name}, {res.get('turns')} "
            f"turns, {len(res.get('audit') or [])} tool reads, {len(res.get('removed') or [])} sentences removed"
            + (f" -- {res['error']}" if res.get("error") else ""))
    return "answered"


AI_EVIDENCE_RETRY_S = 3600


def _needs_evidence(prev, row, sig):
    """A FAILED verdict for this digest and settings recorded before the check kept each turn's request (2026-12-10:
    Qwen's read only "asked to answer now, it asked for a tool"): run once more to record what it sent."""
    import ai_provider
    return (isinstance(prev, dict) and prev.get("ok") is False and prev.get("digest") == row.get("digest")
            and prev.get("sig") == sig and int(prev.get("evidence") or 0) < ai_provider.EVIDENCE_VERSION)


def _ai_check(ctx, snap, row, evidence=False):
    """The strict JSON check for a model installed but not yet judged at this digest (idle work: it never waits).
    `evidence`: a failed verdict recorded without its turns is run once more ONLY to record them -- the verdict stays
    failed whatever this run does (a pass on a re-run is shown beside it, for the owner to judge: never a retry until it
    passes)."""
    name, spec = row["name"], ctx.approved()[row["name"]]
    if evidence:
        import ai_provider
        prev = dict(ctx.state["checks"].get(name) or {})
        prev["evidence_tried"] = ctx.clock()
        ctx.state["checks"][name] = prev
        ctx.save_state(ctx.state)
    _ai_beat(ctx, snap, "checking", f"the strict JSON check on {name}" + (" (re-run to record its turns)"
                                                                          if evidence else ""))
    import ai_reasoning
    # the check runs exactly as answers will: the model's own context and options, streamed, the budget told (it ran
    # every model at 8,192 tokens, so a model that thinks long failed it and reloaded before every answer)
    # each turn on the model's own time limit (a turn it cannot finish in that is its failure); the machine failing
    # (Ollama down, a stream cut) leaves it unjudged, tried again later (Fable's review: it had failed the digest)
    outcome, res = _ai_work(ctx, snap, name, spec, row,
                            lambda c: ctx.json_check(name, think=spec["think"], num_ctx=spec["num_ctx"], cancel=c,
                                                     controls=ai_reasoning.controls(spec),
                                                     turn_timeout=spec["timeout_s"],
                                                     timeout=5 * spec["timeout_s"] + 60),
                            what="JSON check", state="checking")
    if evidence:
        if outcome == "done" and isinstance(res, dict) and res.get("ok") in (True, False):
            import ai_resources
            prev = dict(ctx.state["checks"].get(name) or {})
            if res["ok"] is False:            # failed again: this run's verdict, now with what each turn sent
                new = dict(res, digest=row.get("digest"), sig=ai_resources.settings_sig(spec), at=ctx.clock(),
                           evidence_tried=prev.get("evidence_tried"), first_failures=prev.get("failures"))
            else:                             # passed when run again: the failure STANDS, both kept for the owner
                new = dict(prev, evidence=ai_provider.EVIDENCE_VERSION,
                           rerun={"ok": True, "passed": res.get("passed"), "n": res.get("n"),
                                  "steps": res.get("steps"), "at": ctx.clock()})
            ctx.state["checks"][name] = new
            ctx.save_state(ctx.state)
            ctx.log(f"[vigil-pc] Vigil AI: {name}'s failed JSON check run again to record its turns: "
                    + ("failed again" if res["ok"] is False else "PASSED this time -- kept failed until the owner "
                                                                 "decides"))
            return "checked"
        ctx.idle_after[0] = ctx.clock() + AI_IDLE_RETRY_S
        return outcome
    if outcome == "done" and isinstance(res, dict) and res.get("ok") is None and res.get("infra"):
        # the MACHINE failed the check (Ollama down, a 5xx, a stream cut): not judged -- kept with its reason, so the
        # page says why, and tried again after 5 min, then 1 h, then daily (Fable's S6: every 5 min, for good)
        import ai_resources
        prev = ctx.state["checks"].get(name) or {}
        n = int(prev.get("infra_n") or 0) + 1 if prev.get("ok") is None else 1
        ctx.state["checks"][name] = {"ok": None, "infra": res.get("infra"), "infra_n": n, "digest": row.get("digest"),
                                     "sig": ai_resources.settings_sig(spec), "at": ctx.clock()}
        ctx.save_state(ctx.state)
        ctx.idle_after[0] = ctx.clock() + AI_IDLE_RETRY_S
        return "unjudged"
    if outcome != "done" or not isinstance(res, dict) or res.get("ok") is None:
        ctx.idle_after[0] = ctx.clock() + AI_IDLE_RETRY_S
        return outcome
    import ai_resources
    ctx.state["checks"][name] = dict(res, digest=row.get("digest"), sig=ai_resources.settings_sig(spec),
                                     at=ctx.clock())
    ctx.save_state(ctx.state)
    ctx.log(f"[vigil-pc] Vigil AI: {name} {'PASSED' if res['ok'] else 'FAILED'} the strict JSON check "
            f"({res['passed']}/{res['n']})")
    return "checked"


def _ai_bench(ctx, snap, row, force=False):
    """The frozen benchmark for a model that passed its check, once per digest (idle work; `force` from the CLI)."""
    name, spec = row["name"], ctx.approved()[row["name"]]
    tried = ctx.state["bench_tried"].get(name) or {}
    if not force and tried.get("digest") == row.get("digest") and ctx.clock() - float(tried.get("at") or 0) < \
            AI_BENCH_RETRY_S:
        return "idle"
    _ai_beat(ctx, snap, "benchmarking", f"the benchmark on {name}")
    import ai_reasoning
    outcome, res = _ai_work(ctx, snap, name, spec, row,
                            lambda c: ctx.bench(name, think=spec["think"], timeout_s=spec["timeout_s"],
                                                num_ctx=spec["num_ctx"], cancel=c, controls=ai_reasoning.controls(spec)),
                            what="benchmark", state="benchmarking")
    if outcome != "done" or not isinstance(res, dict) or res.get("ok") is None:
        ctx.idle_after[0] = ctx.clock() + AI_IDLE_RETRY_S
        return outcome
    ctx.state["bench_tried"][name] = {"digest": row.get("digest"), "at": ctx.clock()}
    ctx.last_bench = res
    if res.get("ok"):
        res = dict(res, digest=row.get("digest"), size_gb=row.get("size_gb"), think=spec["think"])
        try:
            ctx.api("/api/pc/ai/bench", res)
            ctx.state["bench"][name] = row.get("digest")
        except Exception as e:            # not sent: tried again on a later look
            import errlog
            errlog.note("PCAI-bench-send", e, path=name)
            ctx.state["bench_tried"].pop(name, None)
    ctx.save_state(ctx.state)
    return "bench"


def ai_tick(ctx):
    """One look of the lane: report, and do at most one thing -- stand aside for Vigil's jobs, answer the oldest
    question, run a model's JSON check, or its benchmark. Returns what it did."""
    refresh = getattr(ctx, "refresh_state", None)
    if refresh is not None:
        refresh()                                 # a verdict the command-line probe wrote is seen at once
    heavy = ctx.heavy()
    cache = getattr(ctx, "snap_cache", None)
    if heavy and cache is not None and cache["val"] is not None and ctx.clock() - cache["at"] < AI_SNAP_HEAVY_S:
        snap = cache["val"]                       # Vigil is working: report the last view, read nothing new
    else:
        snap = ctx.snapshot(ctx.state["checks"])
        if cache is not None:
            cache.update(at=ctx.clock(), val=snap)
    if heavy:
        ctx.api("/api/pc/ai/claim", {"status": _ai_status(ctx, snap, "simulations", heavy[0]["label"]),
                                     "want": False}, timeout=AI_BEAT_TIMEOUT_S)
        return "simulations"
    others = ctx.others()
    if others:                                    # another process of ours holds a model (the CLI benchmark, an arena run)
        arena = next((o for o in others if o.get("kind") == "arena"), None)
        ctx.api("/api/pc/ai/claim", {"status": _ai_status(
            ctx, snap, "benchmarking", ("the arena run from the command line (" + str(arena.get("label")) + ")")
            if arena else "a benchmark run from the command line"), "want": False})
        return "busy"
    got = ctx.api("/api/pc/ai/claim", {"status": _ai_status(ctx, snap, "idle"), "want": True,
                                       "worker": getattr(ctx, "worker", "pc")}) or {}
    job = got.get("job") if isinstance(got, dict) else None
    if isinstance(job, dict) and job.get("id") and job.get("lease"):
        return _ai_job(ctx, snap, job)
    if ctx.clock() < ctx.idle_after[0]:
        return "idle"
    for row in snap["models"]:
        # an experimental model is loaded only by the owner's own probe (which runs this check too), never by idle work
        if row["installed"] and row["json_ok"] is None and not row.get("experimental"):
            prev = ctx.state["checks"].get(row["name"]) or {}
            if prev.get("ok") is None and prev.get("infra") and ctx.clock() < float(prev.get("at") or 0) + \
                    AI_CHECK_BACKOFF_S[min(len(AI_CHECK_BACKOFF_S), int(prev.get("infra_n") or 1)) - 1]:
                continue                          # the machine failed it lately: wait out its backoff
            return _ai_check(ctx, snap, row)
    import ai_resources
    for row in snap["models"]:
        # a failed verdict recorded before the check kept each turn's request: run once more, to record it
        if row["installed"] and row["json_ok"] is False and not row.get("experimental"):
            prev = ctx.state["checks"].get(row["name"]) or {}
            spec = ctx.approved().get(row["name"])
            if spec and _needs_evidence(prev, row, ai_resources.settings_sig(spec)) and \
                    ctx.clock() - float(prev.get("evidence_tried") or 0) >= AI_EVIDENCE_RETRY_S:
                return _ai_check(ctx, snap, row, evidence=True)
    for row in snap["models"]:
        if row["eligible"] and ctx.state["bench"].get(row["name"]) != row.get("digest"):
            did = _ai_bench(ctx, snap, row)
            if did != "idle":
                return did
    return "idle"


def ai_main():
    """Vigil AI's lane loop. `"ai": false` in vigil-pc.cfg exits at once (0); the models are vigil-pc.cfg's
    "ai_models" (ai_resources.approved), the default "ai_model"."""
    if _cfg_value("ai") is False:
        print("[vigil-pc] Vigil AI lane off (vigil-pc.cfg)")
        return 0
    import ai_provider
    import errlog
    url, tok = _config()
    ctx = _ai_ctx(url, tok)
    ver = ai_provider.version()
    print(f"[vigil-pc] Vigil AI: the site's questions every {AI_POLL_S} s; approved models "
          f"{', '.join(ctx.approved()) or 'none'}; "
          + (f"Ollama {ver}" if ver else "Ollama NOT RUNNING (questions are answered 'not answering' until it is)"))
    said = 0.0
    while True:
        did = "error"
        try:
            did = ai_tick(ctx)
        except Exception as e:
            errlog.note("PCAI-step", e)
            if time.time() - said > AI_QUIET_S:
                print(f"[vigil-pc] Vigil AI: a look failed ({type(e).__name__}: {e}) - it keeps looking")
                said = time.time()
        time.sleep(0.5 if did in ("answered", "checked", "bench", "preempted", "refused") else AI_POLL_S)


def ai_bench_main(names=None):
    """`python pc_worker.py --ai-bench [model ...]`: run the frozen benchmark now on the named models (else every one
    offered), under the same rules -- it waits for room and stands aside for Vigil's jobs -- and print the table."""
    url, tok = _config()
    ctx = _ai_ctx(url, tok)
    snap = ctx.snapshot(ctx.state["checks"])
    rows = [r for r in snap["models"] if (not names or r["name"] in names)]
    for row in rows:
        if not row["eligible"]:
            print(f"  {row['name']}: not run -- {row['why']}")
            continue
        ctx.last_bench = None
        did = _ai_bench(ctx, snap, row, force=True)
        m = (getattr(ctx, "last_bench", None) or {}).get("metrics") or {}
        print(f"  {row['name']}: {did}" + (
            f" -- workflow {m.get('workflow_selection')}, verdicts {m.get('verdict_correct')}, completeness "
            f"{m.get('research_completeness')}, removed {m.get('unsupported_removed')}, median "
            f"{m.get('response_median_s')} s, peak RAM {m.get('peak_ram_gb')} GB, peak VRAM {m.get('peak_vram_gb')} GB"
            if m else ""))
    return 0


def _ai_probe(ctx, snap, row):
    """The compatibility, resource and reasoning probe (ai_probe) for one installed model: idle work under the same
    rules as the benchmark. Its verdict is kept against the model's DIGEST (an experimental model is offered only
    with a pass for the digest installed now), the full report with every answer on the PC, the rest on the site."""
    import ai_probe
    name, spec = row["name"], ctx.approved()[row["name"]]
    _ai_beat(ctx, snap, "probing", f"the compatibility probe on {name}")
    outcome, rep = _ai_work(ctx, snap, name, spec, row, lambda c: ai_probe.run(name, spec, cancel=c),
                            what="probe", state="probing")
    ctx.last_probe = rep if isinstance(rep, dict) else None
    if outcome != "done" or not isinstance(rep, dict) or rep.get("ok") is None:
        return outcome
    import ai_resources
    sig = ai_resources.settings_sig(spec)
    ctx.state["probe"][name] = {"digest": row.get("digest"), "ok": rep["ok"], "failures": rep.get("failures"),
                                "at": ctx.clock(), "version": ai_probe.PROBE_VERSION, "sig": sig}
    chk = (rep.get("steps") or {}).get("json_check")
    if isinstance(chk, dict) and chk.get("ok") in (True, False):     # the probe ran the very check, at these settings
        ctx.state["checks"][name] = dict(chk, digest=row.get("digest"), sig=sig, at=ctx.clock())
    ctx.save_state(ctx.state)
    try:
        rep["saved"] = ai_probe.save_local(rep)
    except OSError as e:
        import errlog
        errlog.note("PCAI-probe-save", e, path=name)
    try:
        ctx.api("/api/pc/ai/bench", dict(ai_probe.for_server(rep), digest=row.get("digest")))
    except Exception as e:                # not sent: the PC keeps it, the page shows the last one it got
        import errlog
        errlog.note("PCAI-probe-send", e, path=name)
    return "probe"


def arena_main(args):
    """`python pc_worker.py --arena <suite> <command> ...` (ai_arena.USAGE): the arena's frozen suites run here, one
    attempt at a time, through the same path every model use takes (_ai_work: room first, the "ai" marker, a Vigil job
    cancels it at once). The run holds an "arena" marker so the site's AI lane stands aside (no Vigil job waits on it);
    each attempt and the manifest go to the site through the token door (/api/pc/ai/arena), the PC keeping everything."""
    import ai_arena
    return ai_arena.main(args, _arena_executor)


ARENA_POLL_S = 20                   # the remote arena lane asks the site for an authorized job this often
ARENA_SWEEP_S = 600                 # the lane sends what earlier runs could not this often, between jobs (uploads only)


def arena_lane_main(once=False):
    """`python pc_worker.py --arena-lane` (a pc_loop lane): runs the arena jobs the owner authorizes on the site
    (ai_arena_remote) -- doctor, smoke, a stage, a resume -- one at a time with the command line's own code and executor
    (_arena_executor: room first, Vigil's jobs cancel an attempt, the "arena" marker). It never claims while another
    arena run (the command line) is alive on this PC, and takes back its own job after a restart (no arena marker
    alive) so the run resumes. `"arena_remote": false` in vigil-pc.cfg stops it. Nothing here runs a shell, downloads
    a model or reads anything from the site but a validated job."""
    if _cfg_value("arena_remote") is False:
        print("[vigil-pc] remote arena lane: off (\"arena_remote\": false in vigil-pc.cfg)")
        return 0
    import ai_arena_remote as R
    import pc_activity
    url, tok = _config()
    lane = f"arena-{os.getpid()}-{int(time.time())}"

    def api(path, body):
        return _api(url, tok, path, data=json.dumps(body, default=str).encode("utf-8"),
                    headers={"Content-Type": "application/json"}, timeout=30)

    def other_run():
        me = os.getpid()
        runs = [a for a in pc_activity.active(kinds=("arena",)) if a.get("pid") != me]
        return ("an arena run from the command line: " + str(runs[0].get("label"))) if runs else None
    import ai_arena
    import types
    sweeper = types.SimpleNamespace(upload=_arena_upload(url, tok))
    swept_at = 0.0
    while True:
        ended = None
        try:
            ended = R.lane_once(api, _arena_executor, lane, commit=_git_commit(), busy=other_run,
                                takeover_ok=lambda: other_run() is None, redact=(tok,),
                                hold=lambda: pc_activity.busy("arena", "remote arena job", room=False, force=True))
        except KeyboardInterrupt:
            return 0
        except Exception as e:          # the site away or mid-deploy: look again next time
            import errlog
            errlog.note("ARENA-remote-lane", e)
        # between jobs, with no arena run alive on this PC: whatever earlier runs could not send goes now (uploads only;
        # the first remote smoke run's five attempts were refused for a scrubbed run name and wait on the PC)
        if not ended and time.time() - swept_at >= ARENA_SWEEP_S and other_run() is None:
            swept_at = time.time()
            try:
                ai_arena.sweep_unsent(sweeper, log=print)
            except Exception as e:
                import errlog
                errlog.note("ARENA-sweep", e)
        if once:
            return 0
        time.sleep(2 if ended else ARENA_POLL_S)


def _arena_upload(url, tok):
    """The arena's upload door: one manifest or attempt to /api/pc/ai/arena, scrubbed with the identifiers kept
    (ai_arena.scrub_upload) and the PC's token redacted wherever it might appear. True when the site took it."""
    import ai_arena

    def upload(kind, payload):
        run = payload.get("run")
        payload = ai_arena.scrub_upload(payload, redact=(tok,))
        try:
            _api(url, tok, "/api/pc/ai/arena", data=json.dumps({"run": run, "kind": kind, "data": payload},
                                                              default=str).encode("utf-8"),
                 headers={"Content-Type": "application/json"}, timeout=60)
            return True
        except Exception as e:        # the site away: the PC's copy is whole; the record says it was not sent
            import errlog
            errlog.note("PCAI-arena-send", e)
            return False
    return upload


def _arena_executor(suite):
    """The arena's executor (ai_arena.run_stage's `ex`): Ollama's inventory (raising OllamaDown when it does not
    answer), each attempt through _ai_work with the suite's own settings, uploads through the token door (scrubbed, the
    token redacted), the "arena" run marker, the doctor's readers."""
    import ai_arena
    import types
    import ai_provider
    import ai_resources
    import pc_activity
    url, tok = _config()
    ctx = _ai_ctx(url, tok)
    specs = {}
    for name, ms in suite["models"].items():
        ctx_n = int(ms["num_ctx"])
        specs[name] = {"label": name[:40], "timeout_s": int(suite.get("cap_s", ai_arena.CAP_S)),
                       "think": ms.get("think"), "num_ctx": ctx_n,
                       "kv_gb": float(ms.get("kv_gb") or ai_resources.KV_GB_16K * ctx_n / 16384)}
    approved = ctx.approved
    ctx.approved = lambda: dict(approved(), **specs)        # one model at a time across both lists
    snap_box = {}

    def snap():
        if "v" not in snap_box:
            snap_box["v"] = ctx.snapshot(ctx.state["checks"])
        return snap_box["v"]

    def installed():
        try:
            return ai_resources.installed()
        except Exception as e:        # Ollama off: the run STOPS -- never "not installed" (Fable's B2)
            raise ai_arena.OllamaDown(type(e).__name__) from None

    def work(model, fn):
        inv = installed()
        row = {"name": model, "size_gb": (inv.get(model) or {}).get("size_gb") or 0.0}
        began = []

        def fn_began(cancel):
            began.append(1)
            return fn(cancel)
        out = _ai_work(ctx, snap(), model, specs[model], row, fn_began, what="arena attempt", state="benchmarking")
        if out[0] == "preempted" and not began:
            # a Vigil job appeared between the run's look and _ai_work's: the attempt never began, so it is waited
            # for, never recorded "interrupted" (Fable's review 3, N3) -- run_stage waits on "busy" and begins again
            return "busy", out[1]
        return out

    upload = _arena_upload(url, tok)

    def others():
        me = os.getpid()
        return [a for a in pc_activity.active(kinds=("ai", "arena")) if a.get("pid") != me]

    def arena_others():               # another arena run alive on this PC (a stage refuses to start beside one)
        me = os.getpid()
        return [a for a in pc_activity.active(kinds=("arena",)) if a.get("pid") != me]

    def ping():
        # the door the uploads use (Fable's review 3, N6: the read route proved nothing about the POST door or the
        # token): an empty upload is refused 400 by a door that took the token, 403 by one that did not
        import urllib.error
        try:
            _api(url, tok, "/api/pc/ai/arena", data=b"{}", headers={"Content-Type": "application/json"}, timeout=20)
            return True, None
        except urllib.error.HTTPError as e:
            if e.code == 400:
                return True, None
            return False, "the site refused the PC's token" if e.code in (401, 403) else f"HTTP {e.code}"
        except Exception as e:        # the site away or mid-deploy: the run still records everything on the PC
            return False, type(e).__name__
    io = types.SimpleNamespace(answer=ai_provider.answer, stream_post=ai_provider._post_stream, clock=time.time,
                               ram=ai_resources.ram, vram=ai_resources.vram, gpu=ai_arena.gpu_now,
                               ps=ai_resources.loaded, gpu_procs=ai_resources.gpu_procs)
    doctor_io = types.SimpleNamespace(
        version=ai_provider.version, installed=installed,
        show=lambda m: ai_provider.local_post("/api/show", {"model": m}, timeout=30.0),
        gpu=ai_arena.gpu_now, root=ai_arena.runs_root(), ram=ai_resources.ram, vram=ai_resources.vram,
        loaded=ai_resources.loaded, heavy=pc_activity.heavy, commit=_git_commit, ping=ping)
    return types.SimpleNamespace(
        installed=installed, work=work, unload=ai_resources.unload, heavy=pc_activity.heavy, others=others,
        arena_others=arena_others,
        sleep=time.sleep, clock=time.time, upload=upload, io=io, doctor_io=doctor_io,
        run_marker=lambda label: pc_activity.busy("arena", label, room=False, force=True))



def ai_probe_main(names=None):
    """`python pc_worker.py --ai-probe <model> [...]`: the compatibility probe now, on approved models (an experimental
    one is added to vigil-pc.cfg's "ai_models" with "experimental": true first -- nothing here downloads or enables a
    model). It stands aside for Vigil's jobs like every model use; prints the verdict, the warnings and where the full
    report (every answer, for grading) was saved."""
    url, tok = _config()
    ctx = _ai_ctx(url, tok)
    snap = ctx.snapshot(ctx.state["checks"])
    rows = [r for r in snap["models"] if (not names or r["name"] in names)]
    if names and not rows:
        print(f"  {', '.join(names)}: not on vigil-pc.cfg's approved list (\"ai_models\"); add it there first, with "
              f"\"experimental\": true for a model on trial")
        return 1
    for row in rows:
        if not row["installed"]:
            print(f"  {row['name']}: not run -- not installed")
            continue
        did = _ai_probe(ctx, snap, row)
        rep = getattr(ctx, "last_probe", None) or {}
        print(f"  {row['name']}: {did}" + (f" -- {'COMPATIBLE' if rep.get('ok') else 'NOT COMPATIBLE'}" if rep else ""))
        for f in rep.get("failures") or []:
            print(f"     failure: {f}")
        for w in rep.get("warnings") or []:
            print(f"     warning: {w}")
        for b, t in ((rep.get("metrics") or {}).get("transition") or {}).items():
            print(f"     budget {b}: {t['self_finished']} finished alone, {t['forced_answered']} forced and answered, "
                  f"{t['no_answer']} NO ANSWER of {t['attempts']}; thinking median {t['thinking_median']}, "
                  f"{t['seconds_median']} s median, {t['seconds_worst']} s worst")
        if rep.get("saved"):
            print(f"     full report: {rep['saved']}")
    return 0


# A wanted url the PC could not fetch or send (DraftKings refused the PC too, a contest closed since, a body over
# dk_relay.MAX_BODY) waits this long before it is tried again from this process. The watcher asks every 15 s, and
# without it a url failing here was fetched from the owner's home address four times a minute for up to two days
# (dk_relay.WANT_TTL_S) -- Fable's review, 2026-12-04. The boards pass's own five minutes stays the floor.
RELAY_FAIL_BACKOFF_S = 300
_RELAY_FAILED = {}                  # {url: when it last failed}, this process only


def _task_dk_relay(url, tok, fetch=None, post=None, quiet=False, now=None):
    """DraftKings refuses the server's address on api.draftkings.com (2026-11-28, dk_relay): fetch, from
    this PC, each read the server was refused in the last two days (dk_relay.WANT_TTL_S) and post it gzipped through the token
    door. Only urls dk_relay allows are fetched, whatever the server's list says; a copy the server already
    holds younger than its refresh age is skipped. `"dk_relay": false` in vigil-pc.cfg stops it. Never
    raises (a boards pass stands). `fetch`/`post` are for tests. Returns how many copies were posted."""
    if _cfg_value("dk_relay") is False:
        return 0
    import gzip
    import dk_relay
    import racing
    fetch = fetch or (lambda u: racing._get_json(u, timeout=30))
    post = post or (lambda u, body: _api(url, tok, "/api/dk/relay", data=body,
                                         headers={"Content-Type": "application/octet-stream", "X-Relay-Url": u}))
    try:
        got = _api(url, tok, "/api/dk/relay/wanted", timeout=30)
    except Exception as e:
        if not quiet:                       # the watcher asks every 15 s: it says so itself, at most every 10 min
            print(f"[vigil-pc] DraftKings relay: the server's list could not be read ({type(e).__name__})")
        return 0
    refresh = float(got.get("refresh_s") or dk_relay.REFRESH_S)
    sent, sent_urls = 0, []
    t = time.time() if now is None else now
    for w in (got.get("wanted") or [])[:dk_relay.MAX_WANTED]:
        u = (w or {}).get("url")
        if not dk_relay.allowed(u):
            continue                                    # never a url outside the patterns
        a = w.get("relay_age")
        if a is not None and a < refresh:
            continue
        if t - _RELAY_FAILED.get(u, float("-inf")) < RELAY_FAIL_BACKOFF_S:
            continue                                    # it failed here a moment ago: not four times a minute
        try:
            body = gzip.compress(json.dumps(fetch(u), separators=(",", ":")).encode("utf-8"))
            if len(body) > dk_relay.MAX_BODY:
                _RELAY_FAILED[u] = t
                print(f"[vigil-pc] DraftKings relay: {u[-50:]} is {len(body)} bytes gzipped; not sent "
                      f"(tried again in {RELAY_FAIL_BACKOFF_S // 60} min)")
                continue
            post(u, body)
            _RELAY_FAILED.pop(u, None)
            sent += 1
            sent_urls.append(u)
        except Exception as e:
            _RELAY_FAILED[u] = t
            print(f"[vigil-pc] DraftKings relay: {u[-50:]} failed ({type(e).__name__}: {e}); "
                  f"tried again in {RELAY_FAIL_BACKOFF_S // 60} min")
    if sent:
        pcstamp.banner("relay", [f"{sent} DraftKings page(s) the server was refused, fetched here and sent to it: "
                                 + ", ".join(_relay_what(u) for u in sent_urls)])
    return sent


def _relay_what(u):
    """A relayed url as the banner names it: "contest 198136696" / "draft group 157215"."""
    import re
    m = re.search(r"/contests/(\d+)", u or "")
    if m:
        return f"contest {m.group(1)}"
    m = re.search(r"/draftgroups/(\d+)", u or "")
    return f"draft group {m.group(1)}" if m else (u or "")[-40:]


def _task_nba_gpp_capture(url, tok):
    """The NBA tournament test's nightly record (nba_gpp_capture.tick): in the 25-to-4-minute window before the main
    classic slate locks, the mean optimizer's two lineups and nba_gpp's two, frozen with the pool and the projection;
    after the games, their grade. BEFORE the boards build, whose join can hold the pass 20 minutes past the window.
    `"nba_gpp_capture": false` in vigil-pc.cfg stops it."""
    if _cfg_value("nba_gpp_capture") is False:        # absent = on (_cfg_flag reads absent as False)
        return
    try:
        import nba_gpp_capture
        out = nba_gpp_capture.tick(url, tok)
        cap = (out or {}).get("capture")
        if cap:
            pcstamp.banner("nightly", f"NBA tournament record: {cap.get('date')} draft group {cap.get('dg')}"
                                      + (f" -- refused: {cap['refused']}" if cap.get("refused") else ""))
    except Exception as e:
        import errlog
        errlog.note("NBAGPP-task", e)
        print(f"[vigil-pc] NBA tournament record failed ({type(e).__name__}: {e})")


def boards_main():
    """One boards pass alone: every board builder the server serves, then the
    boards upload (pc_loop runs it every BOARDS_S in its own process, beside the
    main cycle); the builds still running are waited for up to _BOARDS_JOIN_S
    and uploaded too. Returns 0; a failure is printed and the next pass retries."""
    import boardshare
    pcstamp.banner("refresh", "every board the site serves, uploaded as each finishes; the next pass in 5 min")
    url, tok = _config()
    t0 = time.time()
    _fetch_params(url, tok)                 # the server's calibration, before anything builds
    _task_dk_relay(url, tok)                # DraftKings' reads the server was refused (dk_relay), first: seconds
    _task_nba_gpp_capture(url, tok)         # the NBA tournament test's pre-lock record: seconds, ~3 min once a night
    try:
        _task_boards()
    finally:
        _sync_boards(url, tok)
    _mail_nba_stores()                      # after the upload (a store still building is mailed after the next sync)
    if not boardshare.held_claims():
        return 0
    while boardshare.held_claims() and time.time() - t0 < _BOARDS_JOIN_S:
        time.sleep(2)
    left = sorted(boardshare.held_claims())
    for name in left:
        boardshare.release(name)        # dies at this exit: the next pass may claim it at once
    if left:
        print(f"[vigil-pc] boards still building after {_BOARDS_JOIN_S // 60} min, "
              f"left to the next pass: {', '.join(left)}")
    _sync_boards(url, tok)
    _mail_nba_stores()
    return 0


if __name__ == "__main__":
    pcstamp.install()                 # the local date and time on every console line (the owner, 2026-11-28)
    # This process and every child it starts (deep_cache.run_child passes the
    # environment on) is the PC: a builder that plays more games here than the
    # server can afford reads it (nfl_game_sim.deep_n). Set where the worker
    # RUNS, never at import: the guard suite imports this module.
    os.environ["VIGIL_PC_WORKER"] = "1"
    if "--email-test" in sys.argv[1:]:
        sys.exit(email_test())
    if "--stocks-doctor" in sys.argv[1:]:
        # Vigil Stocks' read-only check of the "alpaca" block (research/reports/stocks_plan.md): paper keys, the paper
        # account, Alpaca's clock, IEX data, the SIP entitlement, optional Ollama. It places nothing.
        import stocks_broker
        sys.exit(0 if stocks_broker.print_doctor(stocks_broker.doctor()) else 1)
    _lane = any(a in sys.argv[1:] for a in ("--boards", "--eval", "--book", "--watch", "--nba", "--ai",
                                            "--ai-bench", "--ai-probe", "--arena", "--arena-lane"))
    for _note in _apply_limits():
        if not _lane:                 # once a cycle, not with every 5-minute boards pass and every lane
            print(f"[vigil-pc] vigil-pc.cfg: {_note}")
    if "--boards" in sys.argv[1:]:
        sys.exit(boards_main() or 0)
    if "--eval" in sys.argv[1:]:
        sys.exit(eval_main() or 0)
    if "--book" in sys.argv[1:]:
        sys.exit(book_main() or 0)
    if "--watch" in sys.argv[1:]:
        sys.exit(watch_main() or 0)
    if "--nba" in sys.argv[1:]:
        sys.exit(nba_main() or 0)
    if "--ai-bench" in sys.argv[1:]:
        sys.exit(ai_bench_main([a for a in sys.argv[1:] if not a.startswith("--")]) or 0)
    if "--ai-probe" in sys.argv[1:]:
        sys.exit(ai_probe_main([a for a in sys.argv[1:] if not a.startswith("--")]) or 0)
    if "--arena-lane" in sys.argv[1:]:
        sys.exit(arena_lane_main() or 0)
    if "--arena" in sys.argv[1:]:
        sys.exit(arena_main(sys.argv[sys.argv.index("--arena") + 1:]) or 0)
    if "--ai" in sys.argv[1:]:
        sys.exit(ai_main() or 0)
    sys.exit(main() or 0)
