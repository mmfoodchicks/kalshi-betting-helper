"""Vigil's heavy work, visible across the PC's processes (2026-12-08; the owner: "Expand resource coordination to cover
ALL intensive Vigil jobs ... Ensure loaded AI models are explicitly unloaded when necessary before resource-intensive
Vigil jobs begin. Prevent race conditions between AI jobs and scheduled computations").

Every intensive job holds a MARKER while it runs: two small files in pc-simcache/activity, one of which its process
keeps LOCKED (msvcrt on Windows, flock elsewhere -- the standings lock's pattern). A marker whose process died is no
marker: the operating system dropped the lock with the process, and the next look deletes the files. The markers held:
  - "cycle": the cycle's real work -- a classic, showdown or picked board, a nightly sim, the deep profile probe, the
    GPU benchmark, a showdown capture (pc_worker._task_note, by HEAVY_LABEL; the cycle's outer checks such as "classic
    tourney" are not work and hold nothing, or every ten-minute cycle would stop an answer for nothing);
  - "nba": an NBA 50,000-world recalculation; "eval": a lineup evaluation (their lanes);
  - "heavy" / "child": deep_cache.HEAVY_BUILD and deep_cache.run_child on the PC (the boards pass's heavy builds:
    Matchups, soccer's refit, the viewer, the deep slate children);
  - "ai": Vigil AI's lane, while it loads a model and answers.

The order closes the race. A heavy job takes its marker FIRST, then makes room: it asks Ollama to unload every approved
model and waits until no "ai" marker is held and none of them is loaded. The AI lane takes its "ai" marker first, then
looks for heavy markers, and while it answers it looks again every second, cancelling the model's request the moment one
appears (ai_provider.Cancel). Whichever starts second sees the first, and the AI always yields. The wait is bounded
(ROOM_WAIT_S): past it the heavy job runs anyway and the ledger says so (AI-room-slow) -- Vigil's own jobs are never
held for the chatbot.

Nothing here runs on the server or in a test unless asked: `enabled()` is the PC worker (VIGIL_PC_WORKER) outside a
test run, and the guards pass their own directory and stand-ins for Ollama.
"""
import json
import os
import re
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOM_WAIT_S = 90.0          # the most a heavy job waits for the AI to unload (it cancels within ~1 s; a model unloads in a few)
STALE_GRACE_S = 5.0         # a lockable marker younger than this is being created, not abandoned: left alone
HEAVY_KINDS = ("cycle", "nba", "eval", "heavy", "child")

# The cycle's task notes that are WORK (pc_worker._task_note): a board, a nightly sim ("deep <key>", never the outer
# "deep nightly" check), the probe, the GPU benchmark's own run ("GPU benchmark on ..." / "GPU benchmark (cfg)", never
# the bare outer "GPU benchmark" check) and a capture of one slate ("showdown capture <dg>", never "showdown captures").
HEAVY_LABEL = re.compile(r"^(?:classic board |showdown board |deep (?!nightly$)|GPU benchmark |showdown capture \d)")

_LOCK = threading.Lock()
_HELD = {}                  # token -> (lock handle, lock path, info path)
_NAMED = {}                 # name -> token, for holds that follow a state (the cycle's task note)
_SEQ = [0]


def enabled():
    """Whether markers are kept here: the PC worker, never a test run, never the server."""
    return os.environ.get("VIGIL_PC_WORKER") == "1" and not os.environ.get("VIGIL_NO_BG")


def _dir(base=None):
    d = base or os.environ.get("VIGIL_ACTIVITY_DIR") or os.path.join(
        os.environ.get("VIGIL_SIM_CACHE_DIR") or os.path.join(_HERE, "pc-simcache"), "activity")
    os.makedirs(d, exist_ok=True)
    return d


def _try_lock(fh):
    """Lock the handle's first byte without waiting: True when this handle now holds it."""
    if os.name == "nt":
        import msvcrt
        try:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    import fcntl
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(fh):
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass                                  # closing the handle releases it anyway


def begin(kind, label, base=None):
    """Hold a marker of `kind` (the label says what runs) until end(token). Returns the token (None when the marker
    could not be written -- the job runs regardless; the ledger says why)."""
    with _LOCK:
        _SEQ[0] += 1
        name = f"{kind}-{os.getpid()}-{_SEQ[0]}"
    try:
        d = _dir(base)
        lpath, ipath = os.path.join(d, name + ".lock"), os.path.join(d, name + ".json")
        fh = open(lpath, "a+")
        for _ in range(20):                   # a fresh name: only another process's look (active()) can hold it,
            if _try_lock(fh):                 # and only for an instant -- try again rather than run unmarked
                break
            time.sleep(0.01)
        else:
            fh.close()
            raise OSError("the marker could not be locked")
        with open(ipath + ".tmp", "w") as out:
            json.dump({"kind": kind, "label": str(label)[:160], "pid": os.getpid(), "since": time.time()}, out)
        os.replace(ipath + ".tmp", ipath)
    except OSError as e:
        import errlog
        errlog.note("ACT-begin", e, path=kind)
        return None
    with _LOCK:
        _HELD[name] = (fh, lpath, ipath)
    return name


def end(token):
    with _LOCK:
        got = _HELD.pop(token, None) if token else None
    if not got:
        return
    fh, lpath, ipath = got
    for p in (ipath, lpath):                  # the info first: a look between the two never reads a dead label
        try:
            os.remove(p)
        except OSError:
            pass                              # Windows: the lock file goes once the handle closes (next look)
    _unlock(fh)
    fh.close()
    try:
        os.remove(lpath)
    except OSError:
        pass


def active(kinds=None, exclude=(), base=None, now=None):
    """The markers held right now, by any process: [{kind, label, pid, since}], oldest first. A marker nobody holds
    any more is deleted on the way (its process ended without end())."""
    now = time.time() if now is None else now
    try:
        d = _dir(base)
        names = sorted(f[:-5] for f in os.listdir(d) if f.endswith(".lock"))
    except OSError:
        return []
    with _LOCK:
        mine = set(_HELD)
    out = []
    for name in names:
        kind = name.split("-", 1)[0]
        if (kinds is not None and kind not in kinds) or kind in exclude:
            continue
        lpath, ipath = os.path.join(d, name + ".lock"), os.path.join(d, name + ".json")
        live = name in mine
        if not live:
            try:
                fh = open(lpath, "a+")
            except OSError:
                continue
            try:
                if _try_lock(fh):             # nobody holds it: abandoned, unless it is being created this moment
                    _unlock(fh)
                    fh.close()
                    try:
                        young = now - os.path.getmtime(lpath) < STALE_GRACE_S
                    except OSError:
                        young = False
                    if not young:
                        for p in (ipath, lpath):
                            try:
                                os.remove(p)
                            except OSError:
                                pass
                    continue
                live = True
            finally:
                if not fh.closed:
                    fh.close()
        info = {}
        try:
            with open(ipath) as fh:
                info = json.load(fh)
        except (OSError, ValueError):
            pass
        out.append({"kind": kind, "label": str(info.get("label") or kind), "pid": info.get("pid"),
                    "since": info.get("since")})
    out.sort(key=lambda a: a.get("since") or 0)
    return out


def heavy(base=None):
    """The heavy jobs running now (every kind but "ai")."""
    return active(kinds=HEAVY_KINDS, base=base)


def make_room(models=None, wait_s=ROOM_WAIT_S, base=None, loaded=None, unload=None, sleep=time.sleep, clock=time.time):
    """Before heavy work: unload every approved model Ollama holds and wait until no "ai" marker is held -- at most
    `wait_s`, then go on regardless (ledgered). `models`: the approved names (None reads vigil-pc.cfg through
    ai_resources); `loaded` / `unload` stand in for Ollama in the guards. Returns what it saw."""
    import ai_resources
    names = set(models) if models is not None else set(ai_resources.approved(ai_resources.load_cfg())[0])
    loaded = loaded or ai_resources.loaded
    unload = unload or ai_resources.unload
    t0 = clock()
    asked = set()
    while True:
        ai = active(kinds=("ai",), base=base)
        try:
            up = [m["name"] for m in loaded() if m.get("name") in names]
        except Exception:                     # Ollama not running: nothing of ours is loaded
            up = []
        if not ai and not up:
            return {"ok": True, "waited_s": round(clock() - t0, 1), "unloaded": sorted(asked)}
        for n in up:
            try:
                unload(n)
                asked.add(n)
            except Exception as e:
                import errlog
                errlog.note("AI-unload", e, path=n)
        if clock() - t0 >= wait_s:
            import errlog
            errlog.note("AI-room-slow", RuntimeError(
                f"after {wait_s:.0f} s: ai markers {[a['label'] for a in ai]}, still loaded {up}"))
            return {"ok": False, "waited_s": round(clock() - t0, 1), "ai": ai, "loaded": up}
        sleep(1.0)


class busy:
    """`with busy(kind, label):` -- the job's marker for its duration, room made first. A no-op off the PC (enabled())
    unless `force` (the guards)."""

    def __init__(self, kind, label, base=None, room=True, force=False, **room_kw):
        self.kind, self.label, self.base, self.room = kind, label, base, room
        self.on = force or enabled()
        self.room_kw = room_kw
        self.token = None
        self.saw = None

    def __enter__(self):
        if self.on:
            self.token = begin(self.kind, self.label, self.base)
            if self.room and self.kind != "ai":
                try:
                    self.saw = make_room(base=self.base, **self.room_kw)
                except Exception as e:        # never let the chatbot's housekeeping stop a Vigil job
                    import errlog
                    errlog.note("AI-room", e, path=self.kind)
        return self

    def __exit__(self, *exc):
        end(self.token)
        return False


def hold(name, kind, label, base=None, **room_kw):
    """A named hold that follows a state (the cycle's task note): taken once, kept while it is called again, released
    by release(name). Room is made only when it is first taken."""
    if not enabled() and base is None:
        return
    with _LOCK:
        have = _NAMED.get(name)
    if have:
        return
    b = busy(kind, label, base=base, force=True, **room_kw)
    b.__enter__()
    with _LOCK:
        _NAMED[name] = b


def release(name):
    with _LOCK:
        b = _NAMED.pop(name, None)
    if b:
        b.__exit__(None, None, None)
