"""Guards for the shared calibration refit's timing record (2026-12-02).

MXR-params, 2026-11-27 17:59 UTC: "TimeoutExpired ... timed out after 1800 seconds" -- and nothing in the row or
the file said how long a refit normally takes or where the child was. Measured off the server's own files (83
fits on sim-history): a refit is seconds, so that child had hung. The limit stays; the file now carries each
stage's seconds (`took_s`) and a child stopped at the limit names the last stage it finished.

    python3 tests/guards_auto_params_timing.py      # exits 1 on any failed check
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)


def run(ck):
    import calibrate
    import deep_cache
    import errlog
    import mx_record as R

    tmp = tempfile.mkdtemp()
    saved_env = {k: os.environ.get(k) for k in ("CALIB_PARAMS", "MX_RECORD_DB")}
    saved_models, saved_fit, saved_blend = dict(calibrate._MODELS), calibrate._fit, calibrate._blend_fit
    saved = (R.harvest_all, R.grade_due, calibrate.params_due, deep_cache.run_child, errlog.note)
    notes = []
    try:
        os.environ["CALIB_PARAMS"] = os.path.join(tmp, "calib_params.json")
        os.environ["MX_RECORD_DB"] = os.path.join(tmp, "mx_record.db")
        calibrate._MODELS.clear()
        calibrate._MODELS["zz_timing"] = (lambda: [], 1)
        calibrate._fit = lambda pairs, floor, days=None: (1.0, 0.5, 0.0, 0)
        calibrate._blend_fit = lambda b: None
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out = calibrate.compute_params()
        took = out.get("took_s") or {}
        lines = [ln for ln in err.getvalue().splitlines() if ln.startswith("[calib-params]")]
        ck("PT1 the shared calibration file records how long each stage of its fit took (models, blend, the "
           "Matchups tuning, trust) -- the one timeout in the ledger could only be judged by inference",
           list(took) == ["models", "blend", "mx", "trust"]
           and all(isinstance(v, float) and 0 <= v < 60 for v in took.values())
           and out["schema"] == calibrate.PARAMS_SCHEMA and "zz_timing" in out["models"], str(took))
        ck("PT2 each stage says so on stderr as it ends (the child's stdout is its pickle alone), in order",
           [ln.split()[1] for ln in lines] == ["models", "blend", "mx", "trust"], str(lines))
        calibrate.install_params(out)
        calibrate._file_memo["mt"] = None
        back = calibrate.file_params() or {}
        ck("PT3 the timing rides in the file every process and the error-log workflow read; readers of the "
           "calibrations are unmoved by the extra key",
           back.get("took_s") == took and calibrate._params("zz_timing") == (1.0, 0.5, 0.0, 0), str(back.get("took_s")))

        # a child stopped at the limit: the row names the last stage it finished
        def hung(module, func, *a, timeout=None, **kw):
            raise subprocess.TimeoutExpired(["python3", "-c", "..."], timeout,
                                            stderr=b"noise\n[calib-params] models done in 0.9 s\n"
                                                   b"[calib-params] blend done in 0.2 s\n")

        def note(code, exc=None, msg="", path=None, detail=None):
            notes.append((code, msg, exc))
        R.harvest_all = lambda now=None: 0
        R.grade_due = lambda now=None: 0
        calibrate.params_due = lambda: True
        deep_cache.run_child = hung
        errlog.note = note
        free = deep_cache.HEAVY_BUILD._value
        R.tick()
        row = next((m for c, m, _e in notes if c == "MXR-params"), "")
        ck("PT4 a refit child stopped at its limit is ledgered with the limit and the LAST stage it finished (here "
           "it hung in the Matchups tuning, after 'blend'), and the heavy-build gate is released",
           "1800 s" in row and "last stage: [calib-params] blend done in 0.2 s" in row
           and deep_cache.HEAVY_BUILD._value == free, f"{row} {notes}")
        del notes[:]

        def hung_silent(module, func, *a, timeout=None, **kw):
            raise subprocess.TimeoutExpired(["python3"], timeout)
        deep_cache.run_child = hung_silent
        R.tick()
        row2 = next((m for c, m, _e in notes if c == "MXR-params"), "")
        del notes[:]

        def broke(module, func, *a, timeout=None, **kw):
            raise RuntimeError("calibrate.write_params: child rc=1: boom")
        deep_cache.run_child = broke
        R.tick()
        row3 = [(c, e) for c, _m, e in notes if c == "MXR-params"]
        ck("PT5 a child that printed nothing says 'no stage finished'; any other failure is ledgered as before, with "
           "its exception",
           "last stage: no stage finished" in row2 and len(row3) == 1 and isinstance(row3[0][1], RuntimeError),
           f"{row2} {row3}")
        ck("PT6 the limit is the measured one, unchanged: a refit is seconds and the one timeout was a hang "
           "(calibrate.compute_params' note), so a longer limit would only hold the heavy-build gate longer",
           R.PARAMS_TIMEOUT_S == 1800
           and "timeout=PARAMS_TIMEOUT_S" in open(os.path.join(_ROOT, "mx_record.py")).read())
    finally:
        R.harvest_all, R.grade_due, calibrate.params_due, deep_cache.run_child, errlog.note = saved
        calibrate._MODELS.clear()
        calibrate._MODELS.update(saved_models)
        calibrate._fit, calibrate._blend_fit = saved_fit, saved_blend
        calibrate._cache.clear()
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        calibrate._file_memo["mt"] = None
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
