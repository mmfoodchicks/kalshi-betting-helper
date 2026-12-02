"""What a build really holds in memory, measured while it runs (2026-11-27).

The build profiles size themselves from a model (pc_profiles.memory_gb) fitted on a synthetic slate here
(research/hp_memory.py). The owner: "verify both on your PC". A `Watch` samples, once a second on a daemon
thread, this process's resident memory and the machine's memory in use, and keeps the peaks; the PC worker
wraps every tournament build in one and stamps the result on the board beside the estimate
(pc_worker._mem_report). Standard library only (ctypes on Windows, /proc on Linux): no psutil on the PC.

The machine's figure is the headline: it counts the scoring pool's worker processes and the shared-memory
copies they map, which a per-process figure would count once per worker or not at all, and everything else
the PC is doing (the owner leaves it unattended, so mostly the build). The process figure is THIS process
only -- the build's pools are child processes and are not in it.

Two Windows readings were wrong on the PC's deep probe (2026-11-27) and are fixed here:
  process_rss read None on every sample: GetCurrentProcess returns a pseudo-handle (-1, a 64-bit HANDLE),
      and without restype ctypes took it as a 32-bit int and passed it on truncated, so
      GetProcessMemoryInfo failed. Both functions now declare their types (_win_process_rss).
  system_used read a total of 347.76 GB and 0.0 in use for two hours of one run (31.78 GB, correctly, in
      the other two, the same code): every reading is now checked -- in use above 0 and at most the total,
      and the total within 2% of this process's first good reading -- against a second reader
      (GetPerformanceInfo) when the first fails, and when both fail the sample is None and counted
      (ANOMALIES), so a report says "unreadable" instead of a wrong figure.

A third broke the build itself (2026-11-28, the Sunday main slate's PC build: "ArgumentError: argument 1:
TypeError: expected LP__MS instance instead of pointer to _Mem"). ctypes.windll.kernel32 is ONE object per
process and so is each of its function pointers: declaring GlobalMemoryStatusEx's argtypes there with this
module's structure made every other caller's own structure an error -- pc_worker._ram_gb, whose profile check
runs after the Watch has started, raised and the build died before its first world. Each reading also
redefined its structure on every call, so the Watch thread and the build thread could swap the declared type
under each other. Now this module calls only its OWN WinDLL instances (_libs: ctypes keeps one function object
per library instance, so nothing set here is seen by any other caller), every structure is made once
(_structs), pc_worker reads the machine's total through total_gb, and an ArgumentError is a failed reading
(counted), never an exception out of a build.

A fourth left every report without a machine figure (found 2026-12-02 in the PC's own reports: every
build_memory report since the sanity check shipped read system_* null and one unreadable sample a second,
2,453 of a 2,486 s build). The evidence is the deep probe of 2026-11-27: the same code on the same PC read
31.78 GB total and 14-20 GB in use for four hours, then -- from one run to the next, and in every process
since -- GlobalMemoryStatusEx answered TRUE with ullTotalPhys == ullAvailPhys == ~347.7 GB (347.76, 347.73,
and 341.0 to pc_worker's own old call fourteen hours later: an answer that moves, on a 32 GB machine). So it
is not this module's structure, dwLength or argtypes: the call succeeds and the ANSWER is not this machine's
physical memory. Three things were wrong here all the same, and are fixed:
  the evidence was thrown away: a refused reading was counted and its numbers dropped, a failed call returned
      (None, None) without GetLastError, an exception was swallowed -- five days of reports could not say
      which. Every reader's last raw answer and why it was refused now ride the report (`system_readers`,
      LAST_RAW), with the fields that tell a job limit, a compatibility layer or a broken counter apart
      (dwMemoryLoad, the commit figures, the page size).
  total_gb() returned GlobalMemoryStatusEx's total UNCHECKED: pc_worker._ram_gb was sizing the build
      profiles and the make-it budget off "341 GB". Every total is now held to the firmware's figure
      (GetPhysicallyInstalledSystemMemory, SMBIOS: the memory the operating system may use is never more
      than what is installed) and, where that cannot be read, to the two readers agreeing; when neither
      reader is believable the installed figure itself is the answer (LAST_TOTAL says which).
  the build's footprint did not need the machine's counters at all: `tree_memory` sums this process and
      every descendant (the build's pool workers) from the process list -- Toolhelp32 + GetProcessMemoryInfo
      on Windows, /proc on Linux -- and the Watch keeps its peak (`tree_peak_gb`, working sets summed: memory
      several workers map is counted once per worker, an UPPER bound; `tree_private_peak_gb`, private memory
      only, a LOWER bound). That figure is the basis a profile estimate may be judged on.
Win32 references: MEMORYSTATUSEX / GlobalMemoryStatusEx and GetPhysicallyInstalledSystemMemory
(sysinfoapi.h), PERFORMANCE_INFORMATION / GetPerformanceInfo and PROCESS_MEMORY_COUNTERS_EX /
GetProcessMemoryInfo (psapi.h), CreateToolhelp32Snapshot / PROCESSENTRY32W (tlhelp32.h), OpenProcess with
PROCESS_QUERY_LIMITED_INFORMATION and GetProcessTimes (processthreadsapi.h) on learn.microsoft.com.
"""
import ctypes
import os
import threading
import time

_GB = 1024.0 ** 3
TOTAL_TOL = 0.02                         # the machine's total may not move more than this between readings
ANOMALIES = {"n": 0, "last": None}       # samples no reader could give sanely, this process
_FIRST_TOTAL = [None]
INSTALLED_LOW = 0.5                      # the OS may use at least this share of the installed memory...
INSTALLED_HIGH = 1.001                   # ...and never more than all of it (0.1%: the firmware's KB rounding)
LAST_RAW = {}                            # reader -> its last raw answer and why it was refused (the report)
LAST_TOTAL = {}                          # what total_gb last answered with, and from which source
_INSTALLED = {}                          # the firmware's installed memory in bytes, read once ("b": bytes or None)


_WIN = {}                                # the private libraries and structures (_libs, _structs), made once
_WIN_LOCK = threading.Lock()
# A reading that fails: the OS calls' own errors, a garbled answer, and ctypes refusing an argument's type
# (ArgumentError is not a TypeError -- the build died on one).
_READ_ERRORS = (OSError, ValueError, KeyError, AttributeError, IndexError, TypeError, ctypes.ArgumentError)


def _nt():
    return os.name == "nt"


def _structs():
    """The Win32 structures (MEMORYSTATUSEX, PERFORMANCE_INFORMATION, PROCESS_MEMORY_COUNTERS[_EX],
    PROCESSENTRY32W), each class made ONCE: a class per call let two threads declare different
    classes on one function between each other's declaration and call."""
    with _WIN_LOCK:
        if "PMC" not in _WIN:
            # Fixed-width fields, never wintypes' or c_ulong: those are 8 bytes on a 64-bit Linux, so a guard
            # there could not hold these layouts to Windows' sizes (64, 104, 72, 80 and 568 bytes; guard MW6).
            U32 = ctypes.c_uint32

            class _PMC(ctypes.Structure):
                _fields_ = [("cb", U32), ("PageFaultCount", U32),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

            class _MS(ctypes.Structure):
                _fields_ = [("dwLength", U32), ("dwMemoryLoad", U32),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            class _PI(ctypes.Structure):
                _fields_ = [("cb", U32), ("CommitTotal", ctypes.c_size_t),
                            ("CommitLimit", ctypes.c_size_t), ("CommitPeak", ctypes.c_size_t),
                            ("PhysicalTotal", ctypes.c_size_t), ("PhysicalAvailable", ctypes.c_size_t),
                            ("SystemCache", ctypes.c_size_t), ("KernelTotal", ctypes.c_size_t),
                            ("KernelPaged", ctypes.c_size_t), ("KernelNonpaged", ctypes.c_size_t),
                            ("PageSize", ctypes.c_size_t), ("HandleCount", U32),
                            ("ProcessCount", U32), ("ThreadCount", U32)]

            class _PMCX(ctypes.Structure):       # PROCESS_MEMORY_COUNTERS_EX: _PMC and the private bytes
                _fields_ = _PMC._fields_ + [("PrivateUsage", ctypes.c_size_t)]

            class _PE(ctypes.Structure):         # PROCESSENTRY32W (568 bytes on 64-bit Windows)
                _fields_ = [("dwSize", U32), ("cntUsage", U32),
                            ("th32ProcessID", U32), ("th32DefaultHeapID", ctypes.c_size_t),
                            ("th32ModuleID", U32), ("cntThreads", U32),
                            ("th32ParentProcessID", U32), ("pcPriClassBase", ctypes.c_int32),
                            ("dwFlags", U32), ("szExeFile", ctypes.c_uint16 * 260)]
            _WIN.update(PMC=_PMC, MS=_MS, PI=_PI, PMCX=_PMCX, PE=_PE)
        return _WIN


def _libs():
    """(kernel32, psapi): this module's OWN ctypes.WinDLL instances, made once, never ctypes.windll's shared
    ones -- a type declared on a shared function pointer is every caller's in the process (the docstring)."""
    with _WIN_LOCK:
        if "k32" not in _WIN:
            # use_last_error: a failed call's GetLastError is kept per thread for ctypes.get_last_error()
            _WIN["k32"] = ctypes.WinDLL("kernel32", use_last_error=True)
            _WIN["psapi"] = ctypes.WinDLL("psapi", use_last_error=True)
        return _WIN["k32"], _WIN["psapi"]


def _win_process_rss(k32, psapi):
    """WorkingSetSize of this process through the Win32 API objects given (this module's private ones, or a
    guard's stand-ins), with every type declared: the pseudo-handle is a 64-bit HANDLE, never a 32-bit int."""
    from ctypes import wintypes
    PMC = _structs()["PMCX"]              # the EX structure: the one declaration _win_tree makes too
    k32.GetCurrentProcess.argtypes = []
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    h = k32.GetCurrentProcess()
    if psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
        return int(pmc.WorkingSetSize)
    return None


def process_rss():
    """This process's resident memory in bytes, or None (the build's pool workers are not in it)."""
    try:
        if _nt():
            return _win_process_rss(*_libs())
        with open("/proc/self/statm") as fh:
            return int(fh.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except _READ_ERRORS:
        return None


def _raw(name, fields):
    """Keep a reader's raw fields in LAST_RAW beside what system_used last judged of it (used, total, refused)."""
    row = LAST_RAW.setdefault(name, {})
    row.pop("error", None)
    row.update(fields)


def _last_error():
    try:
        return int(ctypes.get_last_error())
    except _READ_ERRORS:
        return None


def _win_global_status():
    """(in use, total) bytes from GlobalMemoryStatusEx (this module's private kernel32). A failed call raises
    with GetLastError (it used to answer (None, None): the reason was lost); every field that tells a wrong
    answer's kind apart is kept in LAST_RAW."""
    from ctypes import wintypes
    MS = _structs()["MS"]
    k32 = _libs()[0]
    k32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MS)]
    k32.GlobalMemoryStatusEx.restype = wintypes.BOOL
    ms = MS()
    ms.dwLength = ctypes.sizeof(MS)
    if not k32.GlobalMemoryStatusEx(ctypes.byref(ms)):
        raise OSError(f"GlobalMemoryStatusEx returned FALSE (GetLastError {_last_error()}, dwLength {ms.dwLength})")
    _raw("GlobalMemoryStatusEx", {
        "dwLength": int(ms.dwLength), "dwMemoryLoad": int(ms.dwMemoryLoad), "ullTotalPhys": int(ms.ullTotalPhys),
        "ullAvailPhys": int(ms.ullAvailPhys), "ullTotalPageFile": int(ms.ullTotalPageFile),
        "ullAvailPageFile": int(ms.ullAvailPageFile)})
    return int(ms.ullTotalPhys - ms.ullAvailPhys), int(ms.ullTotalPhys)


def _win_performance_info():
    """(in use, total) bytes from psapi's GetPerformanceInfo (pages x PageSize): the second reader."""
    from ctypes import wintypes
    PI = _structs()["PI"]
    psapi = _libs()[1]
    psapi.GetPerformanceInfo.argtypes = [ctypes.POINTER(PI), wintypes.DWORD]
    psapi.GetPerformanceInfo.restype = wintypes.BOOL
    pi = PI()
    pi.cb = ctypes.sizeof(PI)
    if not psapi.GetPerformanceInfo(ctypes.byref(pi), pi.cb):
        raise OSError(f"GetPerformanceInfo returned FALSE (GetLastError {_last_error()}, cb {pi.cb})")
    page = int(pi.PageSize)
    _raw("GetPerformanceInfo", {
        "cb": int(pi.cb), "PageSize": page, "PhysicalTotal": int(pi.PhysicalTotal),
        "PhysicalAvailable": int(pi.PhysicalAvailable), "CommitTotal": int(pi.CommitTotal),
        "CommitLimit": int(pi.CommitLimit)})
    return int(pi.PhysicalTotal - pi.PhysicalAvailable) * page, int(pi.PhysicalTotal) * page


def _win_installed():
    """Bytes of memory physically installed, from the firmware's SMBIOS tables
    (GetPhysicallyInstalledSystemMemory answers in kilobytes): what GlobalMemoryStatusEx's total may never
    exceed. Raises when the call fails (ERROR_INVALID_DATA on malformed tables)."""
    from ctypes import wintypes
    k32 = _libs()[0]
    k32.GetPhysicallyInstalledSystemMemory.argtypes = [ctypes.POINTER(ctypes.c_ulonglong)]
    k32.GetPhysicallyInstalledSystemMemory.restype = wintypes.BOOL
    kb = ctypes.c_ulonglong(0)
    if not k32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kb)):
        raise OSError(f"GetPhysicallyInstalledSystemMemory returned FALSE (GetLastError {_last_error()})")
    return int(kb.value) * 1024


def installed_bytes():
    """The installed memory in bytes (Windows only; read once a process), or None. Never raises."""
    if "b" not in _INSTALLED:
        b = None
        if _nt():
            try:
                b = _win_installed()
                b = b if b > 0 else None
            except _READ_ERRORS as e:
                LAST_RAW["GetPhysicallyInstalledSystemMemory"] = {"error": f"{type(e).__name__}: {e}"[:200]}
        _INSTALLED["b"] = b
    return _INSTALLED["b"]


def total_plausible(total, installed=None):
    """Whether a total can be this machine's: with the installed memory known, at most all of it and at least
    INSTALLED_LOW of it (hardware reservations take a few percent, never half). Unknown installed: True."""
    if not installed:
        return True
    try:
        return INSTALLED_LOW * installed <= float(total) <= INSTALLED_HIGH * installed
    except (TypeError, ValueError):
        return False


def total_gb():
    """This machine's physical memory in GB, or None when it cannot be established. Never raises.

    Windows: each reader's total (GlobalMemoryStatusEx, GetPerformanceInfo) is believed only when it can be
    this machine's -- within the installed memory's bounds (total_plausible) when the firmware's figure reads,
    else only when the two readers agree within TOTAL_TOL (one alone is believed as it always was). With the
    installed figure known and no reader believable, the installed figure is the answer: on 2026-11-28 the
    first reader said 341 GB on the 32 GB PC and this function passed it on to the profile check. LAST_TOTAL
    says which source answered."""
    LAST_TOTAL.clear()
    try:
        if not _nt():
            total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
            LAST_TOTAL.update(source="sysconf", bytes=int(total))
            return total / _GB if total and total > 0 else None
        inst = installed_bytes()
        got = {}
        for rd in _readers():
            try:
                t = rd()[1]
                if t and t > 0:
                    got[_name(rd)] = int(t)
            except _READ_ERRORS as e:
                LAST_RAW[_name(rd)] = {"error": f"{type(e).__name__}: {e}"[:200]}
        total, src = None, None
        if inst:
            for nm, t in got.items():
                if total_plausible(t, inst):
                    total, src = t, nm
                    break
            if total is None:
                total, src = inst, "GetPhysicallyInstalledSystemMemory (no reader's total was plausible)"
        elif len(got) >= 2:
            a, b = list(got.values())[:2]
            if abs(a - b) <= TOTAL_TOL * min(a, b):
                total, src = a, "both readers agree"
        elif got:
            (nm, total), = got.items()
            src = nm + " (the only reader; installed memory unreadable)"
        LAST_TOTAL.update(source=src, bytes=total, installed_bytes=inst, readers=got)
        return total / _GB if total else None
    except _READ_ERRORS as e:
        LAST_TOTAL.update(source=None, error=f"{type(e).__name__}: {e}"[:200])
        return None


_READER_NAMES = {"_win_global_status": "GlobalMemoryStatusEx", "_win_performance_info": "GetPerformanceInfo",
                 "_proc_meminfo": "/proc/meminfo"}


def _name(rd):
    nm = getattr(rd, "__name__", "reader")
    return _READER_NAMES.get(nm, nm)


def _proc_meminfo():
    info = {}
    with open("/proc/meminfo") as fh:
        for line in fh:
            k, v = line.split(":", 1)
            info[k] = int(v.split()[0]) * 1024
    return info["MemTotal"] - info["MemAvailable"], info["MemTotal"]


def _readers():
    return (_win_global_status, _win_performance_info) if _nt() else (_proc_meminfo,)


def why_not(used, total, first=None, installed=None):
    """Why a reading cannot be believed, in words, or None when it can: in use above 0 and at most the total,
    the total within TOTAL_TOL of the first good reading (`first`, this process's) and possible for the
    installed memory (`installed`, total_plausible)."""
    try:
        used, total = float(used), float(total)
    except (TypeError, ValueError):
        return "no figures"
    if not total > 0:
        return "total not above 0"
    if not used > 0:
        return "in use not above 0 (available equals or exceeds the total)"
    if used > total:
        return "in use above the total"
    if first is not None and abs(total - first) > TOTAL_TOL * first:
        return f"total moved more than {TOTAL_TOL:.0%} from this process's first good reading"
    if not total_plausible(total, installed):
        return "total is not possible for the installed memory"
    return None


def sane(used, total, first=None, installed=None):
    """Whether a reading can be believed (why_not is None)."""
    return why_not(used, total, first, installed) is None


def system_used(readers=None):
    """(bytes of physical memory in use machine-wide, total bytes), or (None, None) when no reader gives
    a sane reading (`sane`; each such sample counted in ANOMALIES, each reader's raw answer and the reason
    kept in LAST_RAW). `readers`: (in use, total) callables, tried in order -- the platform's own when None."""
    inst = installed_bytes()
    for rd in (readers or _readers()):
        nm = _name(rd)
        try:
            used, total = rd()
        except _READ_ERRORS as e:
            LAST_RAW[nm] = {"error": f"{type(e).__name__}: {e}"[:200]}
            continue
        why = why_not(used, total, _FIRST_TOTAL[0], inst)
        raw = LAST_RAW.setdefault(nm, {})
        raw.pop("error", None)
        raw.update(used=used, total=total, refused=why)
        if why is None:
            if _FIRST_TOTAL[0] is None:
                _FIRST_TOTAL[0] = float(total)
            return int(used), int(total)
    ANOMALIES["n"] += 1
    ANOMALIES["last"] = time.time()
    return None, None


def readers_report():
    """LAST_RAW for a report: every reader's last raw answer (bytes as the call gave them, GB beside the two
    figures judged) and why it was refused -- what five days of "unreadable" could not say."""
    out = {}
    for nm, raw in list(LAST_RAW.items()):
        row = dict(raw)
        for k in ("used", "total"):
            if isinstance(row.get(k), (int, float)):
                row[k + "_gb"] = round(row.pop(k) / _GB, 3)
        out[nm] = row
    inst = _INSTALLED.get("b")
    if inst:
        out["installed_gb"] = round(inst / _GB, 3)
    return out


# ---- the build's own footprint: this process and every descendant -------------------------------------
_TH32CS_SNAPPROCESS = 0x00000002
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _win_tree(k32, psapi, root):
    """{pid: (working set, private bytes)} of `root` and its descendants, through the Win32 objects given.

    The process list is one Toolhelp32 snapshot (pid, parent pid); a child is kept only when it was created
    no earlier than its parent (GetProcessTimes): Windows reuses process ids, and a dead parent's id on an
    unrelated process must not adopt that process's whole tree. Each process is opened with
    PROCESS_QUERY_LIMITED_INFORMATION (enough for GetProcessMemoryInfo since Vista) and closed."""
    from ctypes import wintypes
    st = _structs()
    PE, PMCX = st["PE"], st["PMCX"]
    H, D, FT = wintypes.HANDLE, wintypes.DWORD, wintypes.FILETIME
    k32.CreateToolhelp32Snapshot.argtypes, k32.CreateToolhelp32Snapshot.restype = [D, D], H
    k32.Process32FirstW.argtypes, k32.Process32FirstW.restype = [H, ctypes.POINTER(PE)], wintypes.BOOL
    k32.Process32NextW.argtypes, k32.Process32NextW.restype = [H, ctypes.POINTER(PE)], wintypes.BOOL
    k32.OpenProcess.argtypes, k32.OpenProcess.restype = [D, wintypes.BOOL, D], H
    k32.CloseHandle.argtypes, k32.CloseHandle.restype = [H], wintypes.BOOL
    k32.GetProcessTimes.argtypes = [H] + [ctypes.POINTER(FT)] * 4
    k32.GetProcessTimes.restype = wintypes.BOOL
    # the one declaration process_rss makes too (the EX structure for both): the Watch thread and the build
    # thread call this function object together, and two declarations on it was the 2026-11-28 failure
    psapi.GetProcessMemoryInfo.argtypes = [H, ctypes.POINTER(PMCX), D]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    invalid = ctypes.c_void_p(-1).value
    snap = k32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if snap in (None, 0, invalid):
        raise OSError(f"CreateToolhelp32Snapshot failed (GetLastError {_last_error()})")
    parent = {}
    try:
        pe = PE()
        pe.dwSize = ctypes.sizeof(PE)
        ok = k32.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            parent[int(pe.th32ProcessID)] = int(pe.th32ParentProcessID)
            ok = k32.Process32NextW(snap, ctypes.byref(pe))
    finally:
        k32.CloseHandle(snap)

    def read(pid):
        """(created, working set, private) or None when the process cannot be opened or read."""
        h = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return None
        try:
            c, e, kt, ut = FT(), FT(), FT(), FT()
            made = None
            if k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                made = (int(c.dwHighDateTime) << 32) | int(c.dwLowDateTime)
            pmc = PMCX()
            pmc.cb = ctypes.sizeof(PMCX)
            if not psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
                return None
            return made, int(pmc.WorkingSetSize), int(pmc.PrivateUsage)
        finally:
            k32.CloseHandle(h)
    return _walk(root, parent, read)


def _proc_tree(root):
    """The same on Linux, from /proc: resident pages, and resident less shared (file and shmem) as private."""
    page = os.sysconf("SC_PAGE_SIZE")
    parent = {}
    for nm in os.listdir("/proc"):
        if nm.isdigit():
            try:
                with open(f"/proc/{nm}/stat") as fh:
                    rest = fh.read().rsplit(")", 1)[1].split()
                parent[int(nm)] = int(rest[1])
            except (OSError, ValueError, IndexError):
                continue                       # gone between the listing and the read

    def read(pid):
        try:
            with open(f"/proc/{pid}/stat") as fh:
                made = int(fh.read().rsplit(")", 1)[1].split()[19])
            with open(f"/proc/{pid}/statm") as fh:
                f = fh.read().split()
            return made, int(f[1]) * page, max(0, int(f[1]) - int(f[2])) * page
        except (OSError, ValueError, IndexError):
            return None
    return _walk(root, parent, read)


def _walk(root, parent, read):
    """{pid: (working set, private)} for root and each descendant in `parent` ({pid: parent pid}) that `read`
    can read and that is not older than its parent."""
    kids = {}
    for pid, pp in parent.items():
        if pid != pp:
            kids.setdefault(pp, []).append(pid)
    got = read(root)
    if got is None:
        raise OSError(f"this process ({root}) could not be read")
    out, made, todo = {root: got[1:]}, {root: got[0]}, [root]
    while todo:
        p = todo.pop()
        for c in kids.get(p, ()):
            if c in out:
                continue
            got = read(c)
            if got is None:
                continue                       # exited, or not ours to open: nothing of the build's is lost
            if got[0] is not None and made[p] is not None and got[0] < made[p]:
                continue                       # older than its "parent": a reused process id, not a child
            out[c], made[c] = got[1:], got[0]
            todo.append(c)
    return out


def tree_memory(root=None):
    """(sum of working sets, sum of private memory, processes) in bytes for this process (or `root`) and
    every descendant alive now, or None when the process list cannot be read. Never raises. Working sets
    count a page once per process that maps it (the scoring pool's shared matrix: once per worker), so the
    first figure is an upper bound on what the tree holds and the second -- no shared memory at all -- a
    lower one."""
    try:
        root = os.getpid() if root is None else int(root)
        procs = _win_tree(*_libs(), root) if _nt() else _proc_tree(root)
        return (sum(v[0] for v in procs.values()), sum(v[1] for v in procs.values()), len(procs))
    except _READ_ERRORS as e:
        LAST_RAW["process tree"] = {"error": f"{type(e).__name__}: {e}"[:200]}
        return None


def _reset():
    """A guard's fresh process: no first total, no anomalies."""
    _FIRST_TOTAL[0] = None
    ANOMALIES.update(n=0, last=None)
    LAST_RAW.clear()
    LAST_TOTAL.clear()
    _INSTALLED.clear()


class Watch:
    """Samples from construction until stop(); `result()` is the peaks in GB (None where unreadable)."""

    def __init__(self, every=1.0):
        self.every = float(every)
        self.t0 = time.time()
        self.anom0 = ANOMALIES["n"]
        self.base_sys, self.total = system_used()
        self.base_proc = process_rss()
        self.peak_sys, self.peak_proc = self.base_sys, self.base_proc
        self.peak_tree = self.peak_private = self.tree_n = None
        self.tree_bad = 0
        self._tree()
        self._stop = threading.Event()
        self._th = threading.Thread(target=self._run, daemon=True)
        self._th.start()

    def _tree(self):
        got = tree_memory()
        if got is None:
            self.tree_bad += 1
            return
        if self.peak_tree is None or got[0] > self.peak_tree:
            self.peak_tree, self.tree_n = got[0], got[2]
        self.peak_private = got[1] if self.peak_private is None else max(self.peak_private, got[1])

    def _sample(self):
        self._tree()
        s, t = system_used()
        p = process_rss()
        if s is not None:
            self.peak_sys = s if self.peak_sys is None else max(self.peak_sys, s)
            self.total = self.total or t
        if p is not None:
            self.peak_proc = p if self.peak_proc is None else max(self.peak_proc, p)

    def _run(self):
        while not self._stop.wait(self.every):
            self._sample()

    def stop(self):
        if not self._stop.is_set():
            self._sample()
            self._stop.set()
            self._th.join(timeout=5)
        return self.result()

    def result(self):
        g = lambda b: round(b / _GB, 2) if b is not None else None
        return {"process_peak_gb": g(self.peak_proc), "process_start_gb": g(self.base_proc),
                "system_peak_used_gb": g(self.peak_sys), "system_start_used_gb": g(self.base_sys),
                "build_added_gb": g(self.peak_sys - self.base_sys) if None not in (self.peak_sys, self.base_sys) else None,
                "system_total_gb": g(self.total), "seconds": round(time.time() - self.t0, 1),
                "sample_s": self.every, "system_unreadable_samples": ANOMALIES["n"] - self.anom0,
                "process_scope": "this process only; the build's pool workers are child processes",
                "tree_peak_gb": g(self.peak_tree), "tree_private_peak_gb": g(self.peak_private),
                "tree_peak_processes": self.tree_n, "tree_unreadable_samples": self.tree_bad,
                "tree_scope": ("this process and every descendant alive at a sample (the build's pool workers), "
                               "from the process list, not the machine's counters. tree_peak_gb sums working "
                               "sets: memory several workers map (the shared score matrix) is counted once per "
                               "worker -- an upper bound. tree_private_peak_gb counts private memory only, no "
                               "shared mapping -- a lower bound"),
                "system_readers": readers_report()}
