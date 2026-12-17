"""Guards for the PC's two heartbeat diagnostics (handoff 10.3, 2026-12-17; section PD).

The handoff's diagnostics list asked for "retry count" and "available storage". Each worker path kept its own backoff
TIME, never a count, and nothing reported the PC's free disk -- the worlds cache (up to 12 GB), checkpoints (8 GB) and
captures (8 GB) all live on it. Now the cycle records each labelled job's run of failures (pc_worker._job_result,
pc-simcache/pc_jobs.json), pc_loop's 60-second ping sends the free/total disk and the failing jobs (label and count
only: the version answer is pulled to a public branch and a failure's text can carry anything), the server parses
them (boardshare.pc_diag; text from the PC is never stored as is) and the light's tooltip shows them.

PD1  _job_result: a failure adds one to the run, a success ends it (0) and keeps when it last failed; the reason stays
     in the PC's file. The cycle records every labelled job, MLB sims and the probe; an update stop is neither.
PD2  pc_loop._diag_headers: disk as "free/total" GB, the failing jobs worst first as "label=n", never the reason, a
     label's ";" and "=" removed; no file yet = "" (nothing failing); a broken file sends no fails header.
PD3  boardshare.pc_diag reads only what was sent and parses: a malformed or impossible disk (free > total) or a
     malformed fails header is left out, so the server keeps what it had.
PD4  the ping door end to end: the status and /api/version/full carry disk and failing; a worker upload (no headers)
     and a malformed header keep the last reading; "" clears the failing list.
PD5  the light's tooltip: the LOW disk warning under PC_DISK_LOW_GB, each failing job with its count in a row.

    python3 tests/guards_auto_pc_diag.py      # exits 1 on any failed check
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def _src(name):
    with open(os.path.join(_ROOT, name)) as fh:
        return fh.read()


def _tooltip(cases):
    """pcDiagText from static/app.js, run in node on each case; None when node is absent."""
    node = shutil.which("node")
    if not node:
        return None
    s = _src(os.path.join("static", "app.js"))
    i, j = s.index("// The PC's free disk and its cycle jobs"), s.index("function renderDfsTourney(d)")
    d = tempfile.mkdtemp(prefix="pd_js_")
    h = os.path.join(d, "h.js")
    with open(h, "w") as fh:
        fh.write("const f = new Function(" + json.dumps(s[i:j] + "; return pcDiagText;") + ")();\n"
                 "console.log(JSON.stringify(" + json.dumps(cases) + ".map(f)));\n")
    r = subprocess.run([node, h], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return json.loads(r.stdout)


def run(ck):
    import boardshare
    import pc_loop
    import pc_worker

    tmp = tempfile.mkdtemp(prefix="pd_cache_")
    old_dir = os.environ.get("VIGIL_SIM_CACHE_DIR")
    os.environ["VIGIL_SIM_CACHE_DIR"] = tmp
    try:
        # ================= PD1: the run of failures =================
        pc_worker._job_result("deep nightly", now=100.0)
        for t in (200.0, 300.0, 400.0):
            pc_worker._job_result("deep nightly", RuntimeError("profiles stale"), now=t)
        pc_worker._job_result("standings", ValueError("bad zip"), now=410.0)
        with open(os.path.join(tmp, "pc_jobs.json")) as fh:
            mid = json.load(fh)
        pc_worker._job_result("deep nightly", now=500.0)
        long_lab = "a nightly job with a label well past the sixty characters the record keeps of it"
        pc_worker._job_result(long_lab, OSError("x"), now=510.0)
        pc_worker._job_result(long_lab, OSError("x"), now=520.0)
        with open(os.path.join(tmp, "pc_jobs.json")) as fh:
            after = json.load(fh)
        deep_src = _src("pc_worker.py")
        deep_loop = deep_src[deep_src.index("    for key, fn in jobs:"):deep_src.index("_SD_MIN_POOL = ")]
        cyc = _src("pc_worker.py")
        body = cyc[cyc.index("def _cycle(url, tok):"):cyc.index("# A boards pass is a process that exits")]
        loop = body[body.index("for label, fn in"):body.index('for kind in ("gamesim", "boards", "deep"):')]
        ck("PD1 a failure adds one to the run (3 in a row, the reason kept on the PC), a success ends it and keeps "
           "when it last failed, a long label still counts; the cycle records every labelled job, MLB sims, the "
           "probe and EACH nightly job (failed or refused by its gate), and an update stop is neither",
           mid["deep nightly"]["fails"] == 3 and mid["deep nightly"]["last_ok"] == 100.0
           and mid["deep nightly"]["why"] == "RuntimeError: profiles stale" and mid["standings"]["fails"] == 1
           and after["deep nightly"] == {"fails": 0, "last_ok": 500.0, "last_fail": 400.0}
           and after["standings"]["fails"] == 1 and after[long_lab[:60]]["fails"] == 2
           and '_job_result(f"deep {key}", None if got else RuntimeError("refused by its quality gate"))' in deep_loop
           and '_job_result(f"deep {key}", e)' in deep_loop
           and "fn()\n            _job_result(label)" in loop and "_job_result(label, e)" in loop
           and re.search(r"except UpdateWaiting:\n\s+raise", loop) is not None
           and loop.count("_job_result") == 2
           and '_job_result("MLB game sims")' in body and '_job_result("MLB game sims", e)' in body
           and '_job_result("deep profile probe")' in body and '_job_result("deep profile probe", e)' in body,
           json.dumps([mid, after])[:400])

        # ================= PD2: the heartbeat's headers =================
        pc_worker._job_result("odd;label=x", KeyError("k"), now=600.0)
        pc_worker._job_result("odd;label=x", KeyError("k"), now=601.0)
        h = pc_loop._diag_headers()
        os.remove(os.path.join(tmp, "pc_jobs.json"))
        h_none = pc_loop._diag_headers()
        with open(os.path.join(tmp, "pc_jobs.json"), "w") as fh:
            fh.write("{not json")
        h_bad = pc_loop._diag_headers()
        with open(os.path.join(tmp, "pc_jobs.json"), "w") as fh:
            json.dump({f"job number {i:02d} with a long name": {"fails": 10 + i} for i in range(20)}, fh)
        h_many = pc_loop._diag_headers()
        many = (h_many.get("X-PC-Fails") or "").split(";")
        ck("PD2 the ping sends disk as free/total GB and only the failing jobs, worst first, label and count -- never "
           "the reason, ';' and '=' out of a label, cut at 300 characters by WHOLE entries; no file = nothing "
           "failing; a broken file sends no fails header",
           re.fullmatch(r"\d+\.\d/\d+\.\d", h.get("X-PC-Disk") or "") is not None
           and h.get("X-PC-Fails") == f"{long_lab[:40]}=2;oddlabelx=2;standings=1"
           and "bad zip" not in json.dumps(h) and "profiles" not in json.dumps(h)
           and h_none.get("X-PC-Fails") == "" and "X-PC-Fails" not in h_bad and "X-PC-Disk" in h_bad
           and len(h_many["X-PC-Fails"]) <= 300 and len(many) >= 5 and many[0] == "job number 19 with a long name=29"
           and all(re.fullmatch(r"job number \d\d with a long name=\d\d", m) for m in many)
           and boardshare.pc_diag(None, h_many["X-PC-Fails"]).get("fails", [None])[0] == {
               "job": "job number 19 with a long name", "fails": 29}
           and "**_diag_headers()" in _src("pc_loop.py"),
           json.dumps([h, h_none, h_bad, h_many]))

        # ================= PD3: the server's parser =================
        p = boardshare.pc_diag
        ck("PD3 the server parses only what was sent: disk 'free/total', fails 'label=n;...' ('' = none failing); a "
           "malformed, impossible or non-ASCII disk or fails header is left out without raising (the old reading stands)",
           p("412.3/931.5", "deep nightly=3;standings=1") == {
               "disk": {"free_gb": 412.3, "total_gb": 931.5},
               "fails": [{"job": "deep nightly", "fails": 3}, {"job": "standings", "fails": 1}]}
           and p(None, None) == {} and p(None, "") == {"fails": []}
           and p("x/9", None) == {} and p("9/3", None) == {} and p("1/2/3", None) == {} and p("-1/3", None) == {}
           and p(None, "a=b") == {} and p(None, "noequals") == {} and p(None, "=3") == {}
           and p("\u00b2/5", None) == {} and p("4/\u0665", None) == {} and p(None, "a=\u00b2") == {},
           json.dumps([p("x/9", "a=b"), p("9/3", None)]))
    finally:
        if old_dir is None:
            os.environ.pop("VIGIL_SIM_CACHE_DIR", None)
        else:
            os.environ["VIGIL_SIM_CACHE_DIR"] = old_dir

    # ================= PD4: the ping door end to end =================
    import app as A
    saved = (A._PC_STATUS_PATH, A._SIM_TOKEN, A._pc_seen_last[0])
    A._PC_STATUS_PATH = os.path.join(tempfile.mkdtemp(prefix="pd_pc_"), "pc-status.json")
    A._SIM_TOKEN = "pdguardtok"
    try:
        c = A.app.test_client()
        base = {"X-Sim-Token": "pdguardtok", "X-PC-Commit": "abc123", "X-PC-Task": "", "X-PC-Pull": ""}
        r1 = c.get("/api/pc/ping", headers={**base, "X-PC-Disk": "88.4/931.5", "X-PC-Fails": "deep nightly=2"})
        s1 = A._pc_status()
        A._pc_seen_last[0] = 0.0
        c.get("/api/art/have?kind=deep", headers={"X-Sim-Token": "pdguardtok", "X-PC-Commit": "abc123"})
        s2 = A._pc_status()
        c.get("/api/pc/ping", headers={**base, "X-PC-Disk": "garbage", "X-PC-Fails": "bad"})
        s3 = A._pc_status()
        vf = c.get("/api/version/full").get_json() or {}
        c.get("/api/pc/ping", headers={**base, "X-PC-Disk": "87.0/931.5", "X-PC-Fails": ""})
        s4 = A._pc_status()
        want_disk = {"free_gb": 88.4, "total_gb": 931.5}
        ck("PD4 the ping stores disk and failing jobs; a worker upload (no headers) and a malformed header keep the "
           "last reading; '' clears the failing list; /api/version/full carries them (the workflow's proof)",
           r1.status_code == 200 and s1.get("disk") == want_disk
           and s1.get("failing") == [{"job": "deep nightly", "fails": 2}] and s1.get("diag_s") is not None
           and s2.get("disk") == want_disk and s2.get("failing") == s1["failing"]
           and s3.get("disk") == want_disk and s3.get("failing") == s1["failing"]
           and (vf.get("pc") or {}).get("disk") == want_disk
           and (vf.get("pc") or {}).get("failing") == s1["failing"]
           and s4.get("failing") == [] and s4.get("disk") == {"free_gb": 87.0, "total_gb": 931.5},
           json.dumps([s1, s2, s3, s4, vf.get("pc")])[:600])
    finally:
        A._PC_STATUS_PATH, A._SIM_TOKEN = saved[0], saved[1]
        A._pc_seen_last[0] = saved[2]

    # ================= PD5: the light's tooltip =================
    js = _src(os.path.join("static", "app.js"))
    try:
        out = _tooltip([{"disk": {"free_gb": 12.3, "total_gb": 931.5},
                         "failing": [{"job": "deep nightly", "fails": 3}], "diag_s": 61},
                        {"disk": {"free_gb": 412.0, "total_gb": 931.5}, "failing": []}, {}])
    except Exception as e:                       # the guard reports the failure rather than hiding it
        out = repr(e)
    ok_js = out is None or (isinstance(out, list) and "LOW" in out[0] and "deep nightly (3 in a row)" in out[0]
                            and "as of 1m ago" in out[0] and "LOW" not in out[1]
                            and "nothing failing (nightly jobs and the cycle's tasks)" in out[1] and out[2] == "")
    ck("PD5 the light's tooltip says the disk (LOW under PC_DISK_LOW_GB) and each failing job with its count in a "
       "row, and the dot's title carries it",
       ok_js and "dot.title += pcDiagText(d.pc);" in js and "const PC_DISK_LOW_GB = 25;" in js,
       str(out)[:400])


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {str(detail)[:600]}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
