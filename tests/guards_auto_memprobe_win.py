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


class _FakeWin:
    """kernel32 and psapi as the PC's reports describe them (2026-11-27 on): GlobalMemoryStatusEx answers TRUE
    with whatever `gmse` says (total, available), GetPerformanceInfo with `gpi`, the firmware with
    `installed_kb`, and the process list is `procs` {pid: (parent pid, created, working set, private, openable)}.
    Every call checks what the real one checks (the structure's size member, the access right asked for) and
    every handle opened must be closed."""

    def __init__(self, procs, gmse, gpi, installed_kb, me):
        self.procs, self.gmse, self.gpi, self.kb, self.me = procs, gmse, gpi, installed_kb, me
        self.open, self.bad, self.it = set(), [], {}
        self.lock = threading.Lock()
        k, p = types.SimpleNamespace(), types.SimpleNamespace()
        for nm in ("GlobalMemoryStatusEx", "GetPhysicallyInstalledSystemMemory", "GetCurrentProcess",
                   "CreateToolhelp32Snapshot", "Process32FirstW", "Process32NextW", "OpenProcess", "CloseHandle",
                   "GetProcessTimes"):
            setattr(k, nm, _StrictFn(getattr(self, nm)))
        for nm in ("GetPerformanceInfo", "GetProcessMemoryInfo"):
            setattr(p, nm, _StrictFn(getattr(self, nm)))
        self.k32, self.psapi = k, p

    def GlobalMemoryStatusEx(self, ref):
        o = ref._obj
        if self.gmse is None or o.dwLength != 64 or ctypes.sizeof(o) != 64:
            return 0
        o.ullTotalPhys, o.ullAvailPhys = self.gmse
        o.dwMemoryLoad = 86
        return 1

    def GetPerformanceInfo(self, ref, cb):
        o = ref._obj
        if self.gpi is None or cb != 104 or o.cb != 104:
            return 0
        o.PageSize, o.PhysicalTotal, o.PhysicalAvailable = 4096, self.gpi[0] // 4096, self.gpi[1] // 4096
        return 1

    def GetPhysicallyInstalledSystemMemory(self, ref):
        if self.kb is None:
            return 0
        ref._obj.value = self.kb
        return 1

    def GetCurrentProcess(self):
        return 0xFFFFFFFFFFFFFFFF

    def CreateToolhelp32Snapshot(self, flags, pid):
        if flags != 2:
            self.bad.append(f"snapshot flags {flags}")
        with self.lock:                                   # a snapshot per caller: the Watch and the build thread
            h = 70000 + len(self.it) + 1
            while h in self.it:
                h += 1
            self.it[h] = None
            self.open.add(h)
        return h

    def _entry(self, h, ref):
        if ref._obj.dwSize != 568:
            self.bad.append(f"PROCESSENTRY32W dwSize {ref._obj.dwSize}")
            return 0
        if not self.it.get(h):
            return 0
        pid = self.it[h].pop(0)
        ref._obj.th32ProcessID, ref._obj.th32ParentProcessID = pid, self.procs[pid][0]
        return 1

    def Process32FirstW(self, h, ref):
        self.it[h] = sorted(self.procs)
        return self._entry(h, ref)

    def Process32NextW(self, h, ref):
        return self._entry(h, ref)

    def OpenProcess(self, access, inherit, pid):
        if access != 0x1000:
            self.bad.append(f"OpenProcess access {access:#x}")
        if pid not in self.procs or not self.procs[pid][4]:
            return None
        with self.lock:
            h = (1000 + pid, threading.get_ident())
            self.open.add(h)
        return _Handle(h)

    def CloseHandle(self, h):
        key = h.key if isinstance(h, _Handle) else h
        with self.lock:
            if key not in self.open:
                self.bad.append(f"closed {key} twice or never opened")
            self.open.discard(key)
            self.it.pop(key, None)
        return 1

    def _pid(self, h):
        return self.me if h in (0xFFFFFFFFFFFFFFFF, -1) else h.key[0] - 1000

    def GetProcessTimes(self, h, c, e, k, u):
        made = self.procs[self._pid(h)][1]
        c._obj.dwLowDateTime, c._obj.dwHighDateTime = made & 0xFFFFFFFF, made >> 32
        return 1

    def GetProcessMemoryInfo(self, h, ref, cb):
        o = ref._obj
        if cb != ctypes.sizeof(o) or o.cb != cb:
            return 0
        o.WorkingSetSize = self.procs[self._pid(h)][2]
        if hasattr(o, "PrivateUsage"):
            o.PrivateUsage = self.procs[self._pid(h)][3]
        return 1


class _Handle:
    """A process handle: truthy, and its own object per OpenProcess (two threads reading one process hold two)."""

    def __init__(self, key):
        self.key = key


def _readings_checks(ck):
    """MW6-MW10 (2026-12-02): every build_memory report since the sanity check read system_* null, one
    unreadable sample a second. The PC's own probe reports are the evidence these stand-ins replay: the same
    code read 31.78 GB / 14-20 in use for four hours, then GlobalMemoryStatusEx answered TRUE with total ==
    available == 347.76 GB (and 341.0 to pc_worker's own old call)."""
    import memprobe as M
    import pc_worker as W
    for t in threading.enumerate():
        o = getattr(getattr(t, "_target", None), "__self__", None)
        if isinstance(o, M.Watch):
            o.stop()
    me = os.getpid()
    M_ = 1024 ** 2
    lie = (int(347.76 * _G), int(347.76 * _G))                   # the PC's recorded answer: total == available
    honest = (32 * _G - 240 * M_, 20 * _G)                       # 31.77 GB usable of 32 installed, 20 available
    procs = {me: (1, 5000, 2700 * M_, 2500 * M_, True),          # the build's main process (the PC: 2.73 GB)
             me + 1: (me, 5100, 900 * M_, 300 * M_, True),       # three pool workers...
             me + 2: (me, 5100, 900 * M_, 300 * M_, True),
             me + 3: (me, 5100, 900 * M_, 300 * M_, True),
             me + 4: (me + 1, 5200, 50 * M_, 40 * M_, True),     # ...and a worker's own child
             me + 5: (me, 4000, 8000 * M_, 8000 * M_, True),     # OLDER than its "parent": a reused process id
             me + 6: (me + 5, 4100, 4000 * M_, 4000 * M_, True),  # and that stranger's child
             me + 7: (me, 5300, 700 * M_, 700 * M_, False),      # a child that cannot be opened: skipped
             4: (0, 1, 9000 * M_, 9000 * M_, True), 1: (0, 2, 100 * M_, 100 * M_, True)}
    tree_ws, tree_priv = (2700 + 3 * 900 + 50) * M_, (2500 + 3 * 300 + 40) * M_
    had = {n: (hasattr(ctypes, n), getattr(ctypes, n, None)) for n in ("windll", "WinDLL", "get_last_error")}
    saved = (M._nt, W._cfg_value, dict(M._WIN), threading.excepthook)
    thread_errs = []

    def install(fake):
        M._WIN.clear()
        M._reset()
        M._structs()
        M._WIN["k32"], M._WIN["psapi"] = fake.k32, fake.psapi
    try:
        M._nt = lambda: True
        W._cfg_value = lambda k, *a, **kw: None
        ctypes.get_last_error = lambda: 87
        threading.excepthook = lambda args: thread_errs.append(repr(args.exc_value))
        st = M._structs()
        ck("MW6 memprobe's Win32 structures are Windows' own sizes on a 64-bit build, held here on Linux because "
           "their fields are fixed-width (MEMORYSTATUSEX 64, PERFORMANCE_INFORMATION 104, PROCESS_MEMORY_COUNTERS "
           "72 and _EX 80, PROCESSENTRY32W 568): a wrong dwLength or cb is a failed call, not a wrong figure",
           [ctypes.sizeof(st[k]) for k in ("MS", "PI", "PMC", "PMCX", "PE") if k in st] == [64, 104, 72, 80, 568],
           str({k: ctypes.sizeof(v) for k, v in st.items() if isinstance(v, type)}))

        # MW7: the PC's failure, replayed. Both readers answer what the reports recorded; the old code passed
        # 347.76 GB to the profile check as this PC's memory and reported nothing but a count.
        fake = _FakeWin(procs, lie, lie, 32 * 1024 * 1024, me)
        install(fake)
        tg, rg = M.total_gb(), W._ram_gb()
        src = dict(getattr(M, "LAST_TOTAL", {}))
        w = M.Watch(every=0.002)
        time.sleep(0.03)
        res = w.stop()
        rd = res.get("system_readers") or {}
        g = rd.get("GlobalMemoryStatusEx") or {}
        ck("MW7 the PC's recorded answer (GlobalMemoryStatusEx TRUE, total == available == 347.76 GB, on 32 GB "
           "installed) is never this PC's memory: total_gb and pc_worker._ram_gb answer the installed 32 GB and "
           "say so, the machine figures stay unreadable AND the report carries each reader's raw answer and why "
           "it was refused -- the evidence five days of reports did not have",
           tg == 32.0 and rg == 32.0 and "GetPhysicallyInstalledSystemMemory" in str(src.get("source"))
           and res["system_peak_used_gb"] is None and res["system_unreadable_samples"] >= 2
           and g.get("ullTotalPhys") == lie[0] and g.get("ullAvailPhys") == lie[0] and g.get("dwMemoryLoad") == 86
           and "in use not above 0" in str(g.get("refused")) and g.get("total_gb") == 347.76
           and "refused" in (rd.get("GetPerformanceInfo") or {}) and rd.get("installed_gb") == 32.0,
           f"total_gb={tg} _ram_gb={rg} src={src} res={ {k: v for k, v in res.items() if k != 'tree_scope'} }")

        # one reader lying, the other honest: the honest one answers, and a lie that LOOKS sane (in use above 0)
        # cannot become the process's first total and refuse every honest reading after it
        install(_FakeWin(procs, (int(347.76 * _G), int(342.0 * _G)), honest, 32 * 1024 * 1024, me))
        u1, tg1 = M.system_used(), M.total_gb()
        why1 = (getattr(M, "LAST_RAW", {}).get("GlobalMemoryStatusEx") or {}).get("refused")
        install(_FakeWin(procs, None, honest, None, me))          # a FAILED call and no firmware figure
        u2, tg2 = M.system_used(), M.total_gb()
        err2 = (getattr(M, "LAST_RAW", {}).get("GlobalMemoryStatusEx") or {}).get("error")
        install(_FakeWin(procs, lie, honest, None, me))           # no firmware figure and the readers disagree
        tg3 = M.total_gb()
        ck("MW8 one reader wrong, the other right: the right one is the reading (12 GB in use of 31.77) and the "
           "total; a wrong total that looks sane is refused by the installed memory instead of becoming the "
           "process's first total; a FAILED call is recorded with GetLastError, never a bare None; and with no "
           "firmware figure two readers that disagree give no total at all (a profile above standard is refused)",
           u1 == (honest[0] - honest[1], honest[0]) and tg1 is not None and abs(tg1 - honest[0] / _G) < 1e-9
           and why1 == "total is not possible for the installed memory"
           and u2 == u1 and tg2 is not None and abs(tg2 - honest[0] / _G) < 1e-9
           and "GetLastError 87" in str(err2) and tg3 is None,
           f"u1={u1} tg1={tg1} why1={why1} u2={u2} tg2={tg2} err2={err2} tg3={tg3}")

        # MW9: the build's own footprint from the process list, with the machine's counters still lying
        fake = _FakeWin(procs, lie, lie, 32 * 1024 * 1024, me)
        install(fake)
        tm = M.tree_memory() if hasattr(M, "tree_memory") else None
        errs, rss = [], set()
        w = M.Watch(every=0.002)

        def hammer():
            for _ in range(150):
                try:
                    rss.add(M.process_rss())
                    M.tree_memory()
                except Exception as e:                                             # noqa: BLE001 -- the check counts them
                    errs.append(repr(e))
        ths = [threading.Thread(target=hammer) for _ in range(3)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        res = w.stop()
        ck("MW9 the report carries the process TREE's peak with no machine counter behind it: this process and "
           "its pool workers and their children summed (5.32 GB of working sets against the 2.64 GB this process "
           "alone reads; 3.36 GB private), a reused process id's older \"child\" and its subtree left out, an "
           "unopenable child skipped, every handle closed, PROCESS_QUERY_LIMITED_INFORMATION asked for, and "
           "process_rss beside it on the build thread without one refused argument",
           tm == (tree_ws, tree_priv, 5) and res.get("tree_peak_gb") == round(tree_ws / _G, 2)
           and res.get("tree_private_peak_gb") == round(tree_priv / _G, 2) and res.get("tree_peak_processes") == 5
           and res.get("tree_unreadable_samples") == 0 and res["process_peak_gb"] == round(2700 * M_ / _G, 2)
           and rss == {2700 * M_} and not errs and not thread_errs and not fake.bad and not fake.open
           and "upper bound" in res["tree_scope"] and "lower bound" in res["tree_scope"],
           f"tm={tm} want={(tree_ws, tree_priv, 5)} errs={errs[:2]} thread={thread_errs[:2]} bad={fake.bad[:3]} "
           f"open={fake.open} res={ {k: v for k, v in res.items() if k.startswith(('tree_p', 'tree_u', 'proc'))} }")
    finally:
        M._nt, W._cfg_value = saved[0], saved[1]
        M._WIN.clear()
        M._WIN.update(saved[2])
        threading.excepthook = saved[3]
        M._reset()
        for n, (was, v) in had.items():
            if was:
                setattr(ctypes, n, v)
            elif hasattr(ctypes, n):
                delattr(ctypes, n)

    # the real thing, here: this process and a child that holds 60 MB
    import subprocess
    kid = subprocess.Popen([sys.executable, "-c", "import time; x = bytes(60 * 1024 * 1024).replace(b'\\0', b'1'); "
                                                  "print('up', flush=True); time.sleep(20)"], stdout=subprocess.PIPE)
    try:
        kid.stdout.readline()
        own = M.process_rss()
        tree = M.tree_memory() if hasattr(M, "tree_memory") else None
    finally:
        kid.kill()
        kid.wait()
        kid.stdout.close()
    ck("MW10 on this machine, for real: the tree figure holds this process and a child's 60 MB that the process "
       "figure cannot see",
       tree is not None and own and tree[2] >= 2 and tree[0] >= own + 55 * M_ and tree[1] >= 55 * M_,
       f"own={own} tree={tree}")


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
        orig_pi = M._win_performance_info
        M._win_global_status = M._win_performance_info = refused     # BOTH readers: one alone falls to the other
        try:
            tg, rg, su = M.total_gb(), W._ram_gb(), M.system_used([refused])
        except Exception as e:                                            # noqa: BLE001 -- the check counts it
            tg = rg = su = repr(e)
        finally:
            M._win_global_status, M._win_performance_info = orig, orig_pi
        ck("MW4 a refused reading never raises out of memprobe or pc_worker._ram_gb: total_gb and _ram_gb answer "
           "None when no reader answers and the firmware's figure cannot be read (a profile above standard is then "
           "refused, the standard build runs) and the sample is counted unreadable",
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
       and "memprobe.total_gb()" in src and "ctypes.WinDLL(\"kernel32\"" in src, code[:300])
    _readings_checks(ck)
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
