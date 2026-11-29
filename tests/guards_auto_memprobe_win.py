"""Guards for memprobe on Windows (2026-11-28). The Sunday main slate's PC build died before its first world:
"ArgumentError: argument 1: TypeError: expected LP__MS instance instead of pointer to _Mem". memprobe had
declared GlobalMemoryStatusEx's argument type on ctypes.windll.kernel32 -- ONE function object for the whole
process -- with its own structure, and pc_worker._ram_gb then called the same pointer with its own structure.
The suite runs on Linux, where neither path runs; these checks play both on a stand-in that refuses a
mismatched pointer exactly as ctypes does (MW1 anchors that refusal to real ctypes here). DK1 is the same
morning's other report: the tab's slate picker said no NFL slate was posted while DraftKings listed it.

    python3 tests/guards_auto_memprobe_win.py      # exits 1 on any failed check
"""
import ctypes
import os
import sys
import threading
import time
import types

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_G = 1024 ** 3


class _StrictFn:
    """A foreign function as ctypes checks one: once argtypes is set, a byref argument must point at an instance
    of the declared POINTER's own class, else ctypes.ArgumentError, worded as ctypes words it."""

    def __init__(self, body):
        self.body, self.argtypes, self.restype = body, None, None

    def __call__(self, *a):
        if self.argtypes is not None:
            for i, (x, t) in enumerate(zip(a, self.argtypes)):
                if isinstance(t, type) and issubclass(t, ctypes._Pointer):
                    obj = getattr(x, "_obj", None)
                    if not isinstance(obj, t._type_):
                        raise ctypes.ArgumentError(f"argument {i + 1}: TypeError: expected {t.__name__} instance "
                                                   f"instead of pointer to {type(obj).__name__}")
        return self.body(*a)


def _gmse(ref):
    ref._obj.ullTotalPhys, ref._obj.ullAvailPhys = 32 * _G, 20 * _G
    return 1


def _gpi(ref, cb):
    ref._obj.PhysicalTotal, ref._obj.PhysicalAvailable, ref._obj.PageSize = 32 * _G // 4096, 20 * _G // 4096, 4096
    return 1


def _gpmi(h, ref, cb):
    ref._obj.WorkingSetSize = 123456789
    return 1


class _Lib:
    """A DLL as ctypes holds one: each INSTANCE has its own function objects (ctypes.CDLL.__getattr__ caches per
    instance), so a type declared on one instance's function is not seen through another instance."""
    BODIES = {"GlobalMemoryStatusEx": _gmse, "GetPerformanceInfo": _gpi,
              "GetProcessMemoryInfo": _gpmi, "GetCurrentProcess": lambda: 0xFFFFFFFFFFFFFFFF}

    def __getattr__(self, name):
        if name.startswith("_") or name not in self.BODIES:
            raise AttributeError(name)
        fn = _StrictFn(self.BODIES[name])
        setattr(self, name, fn)
        return fn


def run(ck):
    import memprobe as M
    import pc_worker as W

    # MW1: the stand-in refuses what real ctypes refuses, in its words (strlen is never called: ctypes checks first)
    class A(ctypes.Structure):
        _fields_ = [("x", ctypes.c_ulong)]

    class B(ctypes.Structure):
        _fields_ = [("x", ctypes.c_ulong)]
    real_fn = ctypes.CDLL(None).strlen
    real_fn.argtypes = [ctypes.POINTER(A)]
    fake_fn = _StrictFn(lambda ref: 1)
    fake_fn.argtypes = [ctypes.POINTER(A)]
    msgs = []
    for f in (real_fn, fake_fn):
        try:
            f(ctypes.byref(B()))
            msgs.append(None)
        except ctypes.ArgumentError as e:
            msgs.append(str(e))
    ck("MW1 the stand-in refuses a pointer to another structure exactly as ctypes does, in its words (real ctypes "
       "here, on Linux), and two instances of one library hold separate function objects",
       msgs[0] is not None and msgs[0] == msgs[1] and "expected LP_A instance instead of pointer to B" in msgs[0]
       and ctypes.CDLL(None).strlen is not ctypes.CDLL(None).strlen, str(msgs))

    # Hermetic: a Watch another guard left running reads THIS machine's memory, and one reading taken before the
    # stand-ins go in and judged after _reset() sets the first total to this machine's -- every stand-in reading is
    # then refused as a changed total (the 2026-11-29 suite: 463 unreadable samples). Stop them first; the picker
    # guard holds the build paths to leaving none.
    for t in threading.enumerate():
        o = getattr(getattr(t, "_target", None), "__self__", None)
        if isinstance(o, M.Watch):
            o.stop()
    shared = types.SimpleNamespace(kernel32=_Lib(), psapi=_Lib())         # ctypes.windll: one per process
    had_windll, had_windll_v = hasattr(ctypes, "windll"), getattr(ctypes, "windll", None)
    had_wdll, had_wdll_v = hasattr(ctypes, "WinDLL"), getattr(ctypes, "WinDLL", None)
    saved = (M._nt, W._cfg_value, dict(M._WIN), threading.excepthook)
    thread_errs = []
    try:
        ctypes.windll = shared
        ctypes.WinDLL = lambda name, **kw: _Lib()
        M._nt = lambda: True
        W._cfg_value = lambda k, *a, **kw: None
        M._WIN.clear()
        M._reset()
        threading.excepthook = lambda args: thread_errs.append(repr(args.exc_value))

        # MW2: the PC's failure, replayed. The old pattern -- one caller declares its structure on the SHARED
        # pointer, another passes its own -- raises the PC's error on the stand-in.
        class _MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong)]

        class _Mem(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong)]
        shared.kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(_MS)]
        try:
            shared.kernel32.GlobalMemoryStatusEx(ctypes.byref(_Mem()))
            old_err = None
        except ctypes.ArgumentError as e:
            old_err = str(e)
        ck("MW2 the stand-in reproduces the PC's failure from the old pattern (a type declared on the SHARED "
           "kernel32 by one caller, another caller's structure passed)",
           old_err == "argument 1: TypeError: expected LP__MS instance instead of pointer to _Mem", str(old_err))

        # MW3: now with the fix. Another caller in the process keeps ITS declaration on the shared pointer the
        # whole time; memprobe's Watch samples on its thread while the build thread asks _ram_gb, process_rss and
        # system_used over and over -- no error anywhere, every figure right, the shared pointer untouched.
        class _Other(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile",
                                                  "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual",
                                                  "ullAvailExtendedVirtual")]
        other_decl = [ctypes.POINTER(_Other)]
        shared.kernel32.GlobalMemoryStatusEx.argtypes = other_decl
        errs, rams, rss, used = [], set(), set(), set()
        w = M.Watch(every=0.002)

        def hammer():
            for _ in range(150):
                try:
                    rams.add(W._ram_gb())
                    rss.add(M.process_rss())
                    used.add(M.system_used())
                    shared.kernel32.GlobalMemoryStatusEx(ctypes.byref(_Other()))   # the other caller still works
                except Exception as e:                                             # noqa: BLE001 -- the check counts them
                    errs.append(repr(e))
        ths = [threading.Thread(target=hammer) for _ in range(3)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        time.sleep(0.02)
        res = w.stop()
        ck("MW3 with the fix the build's RAM check, the Watch thread and another caller of the shared kernel32 run "
           "together without an error: memprobe calls only its OWN library instances (the shared pointer keeps the "
           "other caller's declaration), its structures are made once, and every figure reads 32 GB total, 12 in use",
           not errs and not thread_errs and rams == {32.0} and rss == {123456789}
           and used == {(12 * _G, 32 * _G)} and res["system_total_gb"] == 32.0
           and res["system_unreadable_samples"] == 0 and res["process_peak_gb"] is not None
           and shared.kernel32.GlobalMemoryStatusEx.argtypes is other_decl
           and M._libs()[0] is not shared.kernel32 and M._structs()["MS"] is M._structs()["MS"],
           f"errs={errs[:2]} thread={thread_errs[:2]} rams={rams} rss={rss} used={used} res={res}")

        # MW4: an ArgumentError (or any reading error) is a failed reading, never an exception out of a build.
        M._WIN["k32"] = shared.kernel32                                   # what the old code did
        M._WIN["psapi"] = shared.psapi
        shared.kernel32.GlobalMemoryStatusEx.argtypes = other_decl
        boom = _StrictFn(lambda ref: 1)
        boom.argtypes = [ctypes.POINTER(_Mem)]
        shared.kernel32.GlobalMemoryStatusEx = boom                       # declared, and the class never matches
        M._structs()
        orig = M._win_global_status

        def refused():
            raise ctypes.ArgumentError("argument 1: TypeError: expected LP__MS instance instead of pointer to _Mem")
        M._win_global_status = refused
        try:
            tg, rg, su = M.total_gb(), W._ram_gb(), M.system_used([refused])
        except Exception as e:                                            # noqa: BLE001 -- the check counts it
            tg = rg = su = repr(e)
        finally:
            M._win_global_status = orig
        ck("MW4 a refused reading never raises out of memprobe or pc_worker._ram_gb: total_gb and _ram_gb answer "
           "None (a profile above standard is then refused, the standard build runs) and the sample is counted "
           "unreadable",
           tg is None and rg is None and su == (None, None), f"{tg} {rg} {su}")
    finally:
        M._nt, W._cfg_value = saved[0], saved[1]
        M._WIN.clear()
        M._WIN.update(saved[2])
        threading.excepthook = saved[3]
        M._reset()
        if had_windll:
            ctypes.windll = had_windll_v
        elif hasattr(ctypes, "windll"):
            del ctypes.windll
        if had_wdll:
            ctypes.WinDLL = had_wdll_v
        elif hasattr(ctypes, "WinDLL"):
            del ctypes.WinDLL

    src = open(os.path.join(_ROOT, "pc_worker.py")).read() + open(os.path.join(_ROOT, "memprobe.py")).read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("#") and "windll" in ln
                     and '"""' not in ln)
    ck("MW5 no runtime line in pc_worker or memprobe calls ctypes.windll (the shared libraries): memprobe's private "
       "WinDLL instances are the one door, and pc_worker reads the machine's total through memprobe.total_gb",
       "ctypes.windll." not in code.replace("ctypes.windll.kernel32 is ONE", "")
       and "memprobe.total_gb()" in src and "ctypes.WinDLL(\"kernel32\")" in src, code[:300])
    _dk_checks(ck)


def _dk_checks(ck):
    """DK1: the same morning, the tab's slate picker read "no DraftKings slate posted for NFL" while DraftKings
    listed the Sunday slate. racing._cached kept a failed (None) lobby read for the full 10-15 minute TTL, the
    contest list cached an EMPTY answer as a success (the picker lists only slates with contests), and a
    refused fetch left no ledger row."""
    import importlib.util
    import errlog
    import racing
    # A fresh copy of dk.py: earlier guards in combo_audit_guards' process replace dk.contests with stubs and
    # leave them (its 9963, 18864, 23883), so the shared module object is not the code under test here.
    spec = importlib.util.spec_from_file_location("_dk_fresh_mw", os.path.join(_ROOT, "dk.py"))
    dk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dk)
    lobby = {"DraftGroups": [{"DraftGroupId": 157066, "Sport": "NFL", "ContestTypeId": 21, "GameCount": 9,
                              "StartDateEst": "2026-11-29T13:00:00.0000000"}],
             "Contests": [{"n": "NFL $3M Millionaire", "dg": 157066, "a": 20, "m": 100, "nt": 5, "po": 3e6}]}
    answers, notes = [], []
    saved = (dk._get, errlog.note)
    keys = [("dk_slates", "nfl"), ("dk_contests", "nfl")]
    old = {k: racing._form_cache.pop(k, None) for k in keys}

    def fake_get(url, *a, **kw):
        x = answers.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    def age(key, s):
        hit = racing._form_cache[key]
        racing._form_cache[key] = (hit[0] - s,) + tuple(hit[1:])
    try:
        dk._get = fake_get
        errlog.note = lambda code, *a, **kw: notes.append(code)
        answers[:] = [OSError("403 from the lobby"), {"DraftGroups": lobby["DraftGroups"], "Contests": []}]
        s1, c1 = dk.slates("nfl"), dk.contests("nfl")
        ttl_fail = (racing._form_cache[keys[0]][2], racing._form_cache[keys[1]][2])
        n_before = len(answers)
        s2, c2 = dk.slates("nfl"), dk.contests("nfl")              # inside 60 s: the failure is still held
        held = len(answers) == n_before
        age(keys[0], 61)
        age(keys[1], 61)
        answers[:] = [lobby, lobby]
        s3, c3 = dk.slates("nfl"), dk.contests("nfl")
        ttl_ok = (racing._form_cache[keys[0]][2], racing._form_cache[keys[1]][2])
    finally:
        dk._get, errlog.note = saved
        for k, v in old.items():
            if v is None:
                racing._form_cache.pop(k, None)
            else:
                racing._form_cache[k] = v
    ck("DK1 a failed or empty DraftKings lobby read is held 60 s, never the full 10-15 minute TTL, and is "
       "ledgered (DK-lobby-fetch, DK-contests-empty); an empty contest list is a failed read, not a slate with "
       "no contests; the next read after 60 s lists the slate and its contests and keeps the full TTL",
       s1 == [] and c1 == [] and s2 == [] and c2 == [] and held and ttl_fail == (60, 60)
       and [x["draft_group_id"] for x in s3] == [157066] and [x["draft_group_id"] for x in c3] == [157066]
       and ttl_ok == (900, 600) and "DK-lobby-fetch" in notes and "DK-contests-empty" in notes,
       f"s1={s1} c1={c1} held={held} ttl_fail={ttl_fail} s3={s3} c3={c3} ttl_ok={ttl_ok} notes={notes}")


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
