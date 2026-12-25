"""The NBA second-minutes-model child on the owner's own system: Windows (2026-12-25; .github/workflows/windows.yml).

The lane starts nba_dfs_live.alt_child with its request on a pipe it keeps open; the child watches that pipe to end with
the lane, and starts worker processes for the games. On Windows the workers were handed the same pipe and stopped at their
first look at it, so no night was ever simulated there while every Linux check passed. This runs the real child, started by
the lane's own pc_worker._alt_spawn, with a small job for the pool in place of the simulation, and checks that it answers,
and that it still ends when the lane goes away. On Linux (guard MS9) the hang cannot happen, so there it also checks the
cause: the child's standard input is the null device by the time it starts workers.

    python tests/win_nba_child.py        # exits 1 when the child does not answer in LIMIT_S
"""
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("VIGIL_NO_BG", "1")
LIMIT_S = 60
# what the child runs in place of the simulation: the simulation's own pool (nba_dfs_proj._pool_run), then the answer
JOB = ("import os, nba_dfs_live as L, nba_dfs_proj as X\n"
       "def job(d, p, workers=1, req=None):\n"
       "    got = X._pool_run(abs, [-1, -2, -3], 2)\n"
       "    null = os.name == 'nt' or os.fstat(0).st_rdev == os.stat(os.devnull).st_rdev\n"
       "    open(p['out'], 'w').write(str((got, null)))\n"
       "    if p.get('wait'):\n"
       "        __import__('time').sleep(120)\n"
       "    return {'why': None}\n"
       "L.recalc_alt = job\nL.alt_child()")


def child(payload):
    """The real child as pc_worker._alt_spawn starts it, its `-c` code led by JOB."""
    import pc_worker as W
    real = subprocess.Popen

    def popen(cmd, **kw):
        return real([cmd[0], "-c", JOB], **kw)
    subprocess.Popen = popen
    try:
        return W._alt_spawn({"date": "2026-12-25", "sig": "s", "req_ts": 1, "payload": payload})
    finally:
        subprocess.Popen = real


def _until(done, limit):
    t = time.time()
    while not done() and time.time() - t < limit:
        time.sleep(0.1)
    return round(time.time() - t, 1)


def main(limit=LIMIT_S):
    """{"answered", "secs", "rc", "ends_with_lane"}: the child's answer, and its end when the pipe closes mid-job."""
    tmp = tempfile.mkdtemp(prefix="vigil-win-child-")
    out = {}
    for name, wait in (("answers", False), ("ends", True)):
        path = os.path.join(tmp, name)
        p = child({"out": path, "wait": wait})
        try:
            if wait:
                _until(lambda: os.path.exists(path), limit)
                p.stdin.close()                      # the lane is gone
                out["end_secs"] = _until(lambda: p.poll() is not None, 20)
                out["end_rc"] = p.poll()
            else:
                out["secs"] = _until(lambda: p.poll() is not None, limit)
                out["rc"] = p.poll()
                out["said"] = open(path).read() if os.path.exists(path) else None
        finally:
            if p.poll() is None:
                import pc_worker as W
                W._stop_tree(p)
        if out.get("rc") != 0:
            break                                    # it never answered: the second half would only wait again
    out["ok"] = out.get("rc") == 0 and out.get("said") == "([1, 2, 3], True)" and out.get("end_rc") == 3
    return out


if __name__ == "__main__":
    got = main()
    print(json.dumps(dict(got, platform=sys.platform, python=sys.version.split()[0])))
    sys.exit(0 if got["ok"] else 1)
