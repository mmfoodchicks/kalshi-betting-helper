"""Vigil AI on the owner's PC: which models it may run, and whether one fits RIGHT NOW (2026-12-08; the owner: "dynamic
resource checks for available system RAM and VRAM before loading a model. Queue requests when resources are
insufficient rather than risking an out-of-memory failure", and "a model selector populated exclusively from an approved
list in vigil-pc.cfg, verified against locally installed Ollama models").

The approved list is vigil-pc.cfg's "ai_models" ({name: {label, timeout_s, think, num_ctx, kv_gb}}); with none, the one
default model. A model is OFFERED only when it is approved, installed (Ollama's /api/tags), and has passed the strict
JSON check (ai_provider.json_check) for the digest installed now. Nothing here substitutes one model for another.

Measured on the owner's PC (2026-12-08): an RTX 4070 SUPER with 12 GB of VRAM, 31.78 GB of usable RAM of which 15.78 GB
was free with his everyday applications open; a classic board on the deep profile holds ~14 GB by itself. A model that
spills past the card lives in RAM, so RAM is the figure that decides.

The fit is an ESTIMATE on purpose conservative: the model's file size x LOAD_FACTOR, plus its context cache (kv_gb,
scaled to num_ctx), placed on the card up to its free VRAM less VRAM_RESERVE_GB, the rest in RAM, which must leave
ai_ram_reserve_gb (default RAM_RESERVE_GB) free afterwards. RAM unreadable: NO load (the reason says so) -- failing open
would be exactly the out-of-memory risk the owner ruled out. VRAM unreadable: every byte is counted against RAM.

Free memory: memprobe's two readers, each believed only when sane (memprobe.why_not) -- on this PC the first one has
answered 341 GB on a 32 GB machine -- then Windows' own CIM figure (what the owner's PowerShell check read) through one
PowerShell call, held to the same bounds. vigil-pc.cfg is read here only on the PC worker, never in a test run.
"""
import json
import os
import subprocess
import time

import ai_provider

_HERE = os.path.dirname(os.path.abspath(__file__))
_GB = 1024 ** 3
DEFAULT_MODELS = {ai_provider.DEFAULT_MODEL: {"label": "Fast analysis", "timeout_s": 300}}
TIMEOUT_MIN, TIMEOUT_MAX, TIMEOUT_DEFAULT = 60, 3600, 300
CTX_MIN, CTX_MAX, CTX_DEFAULT = 2048, 65536, 16384
RAM_RESERVE_GB = 4.0        # what Windows, the owner's own applications and Vigil's lanes keep beyond the model
VRAM_RESERVE_GB = 0.5       # the desktop and the driver
LOAD_FACTOR = 1.10          # a loaded model takes ~10% more than its file (compute graph, buffers)
KV_GB_16K = 2.0             # the context cache at 16,384 tokens when vigil-pc.cfg gives none: a conservative default


def _cfg_ok():
    return os.environ.get("VIGIL_PC_WORKER") == "1" and not os.environ.get("VIGIL_NO_BG")


def load_cfg():
    """vigil-pc.cfg as a dict on the PC worker; {} anywhere else (the server, a test run)."""
    if not _cfg_ok():
        return {}
    try:
        with open(os.path.join(_HERE, "vigil-pc.cfg")) as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def norm(name):
    """Ollama's own spelling: a name with no tag is ':latest'."""
    n = str(name or "").strip()
    return n if ":" in n or not n else n + ":latest"


def approved(cfg):
    """({name: spec}, [problems]) from vigil-pc.cfg's "ai_models" -- each spec {label, timeout_s, think, num_ctx,
    kv_gb} -- and the default model (cfg "ai_model", else the first approved). A bad entry is left out, saying why."""
    raw = cfg.get("ai_models") if isinstance(cfg, dict) else None
    raw = raw if isinstance(raw, dict) and raw else DEFAULT_MODELS
    out, problems = {}, []
    for name, spec in list(raw.items())[:12]:
        n = norm(name)
        if not n or len(n) > 80 or any(c.isspace() for c in n):
            problems.append(f"{name!r}: not a model name")
            continue
        spec = spec if isinstance(spec, dict) else {}
        try:
            t = int(spec.get("timeout_s", TIMEOUT_DEFAULT))
        except (TypeError, ValueError):
            problems.append(f"{n}: timeout_s is not a whole number of seconds")
            continue
        if not TIMEOUT_MIN <= t <= TIMEOUT_MAX:
            problems.append(f"{n}: timeout_s {t} is outside {TIMEOUT_MIN}-{TIMEOUT_MAX}")
            continue
        think = spec.get("think")
        if think not in (None, False) and think not in ai_provider.THINK_LEVELS:
            problems.append(f"{n}: think must be true, false, \"low\", \"medium\" or \"high\"")
            continue
        try:
            ctx = int(spec.get("num_ctx", CTX_DEFAULT))
            kv = float(spec["kv_gb"]) if spec.get("kv_gb") is not None else KV_GB_16K * ctx / CTX_DEFAULT
        except (TypeError, ValueError):
            problems.append(f"{n}: num_ctx / kv_gb are not numbers")
            continue
        if not CTX_MIN <= ctx <= CTX_MAX or not 0 <= kv <= 64:
            problems.append(f"{n}: num_ctx {ctx} or kv_gb {kv} out of range")
            continue
        out[n] = {"label": str(spec.get("label") or n)[:40], "timeout_s": t,
                  "think": think if think not in (None, False) else None, "num_ctx": ctx, "kv_gb": round(kv, 2)}
    return out, problems


def default_model(cfg, models):
    want = norm(cfg.get("ai_model")) if isinstance(cfg, dict) and cfg.get("ai_model") else None
    if want in models:
        return want
    return next(iter(models), None)


# ---- the local Ollama: what is installed, what is loaded, unload -------------------------------------------------
def installed(get=None):
    """{name: {size_gb, digest}} from Ollama's /api/tags. Raises when Ollama does not answer."""
    got = (get or ai_provider.local_get)("/api/tags")
    out = {}
    for m in (got or {}).get("models") or []:
        if isinstance(m, dict) and m.get("name"):
            out[norm(m["name"])] = {"size_gb": round(float(m.get("size") or 0) / _GB, 2),
                                    "digest": str(m.get("digest") or "")[:80]}
    return out


def loaded(get=None):
    """[{name, size_gb, vram_gb}] from Ollama's /api/ps (what holds memory now). Raises when Ollama does not answer."""
    got = (get or ai_provider.local_get)("/api/ps")
    out = []
    for m in (got or {}).get("models") or []:
        if isinstance(m, dict) and m.get("name"):
            out.append({"name": norm(m["name"]), "size_gb": round(float(m.get("size") or 0) / _GB, 2),
                        "vram_gb": round(float(m.get("size_vram") or 0) / _GB, 2)})
    return out


def unload(name, post=None):
    """Ask Ollama to drop a model from memory now (keep_alive 0)."""
    (post or ai_provider.local_post)("/api/generate", {"model": name, "keep_alive": 0})


# ---- free memory ---------------------------------------------------------------------------------------------------
def vram(run=None):
    """{total_gb, used_gb, free_gb} of the first NVIDIA card (nvidia-smi), or None."""
    try:
        out = (run or _run)(["nvidia-smi", "--query-gpu=memory.total,memory.used,memory.free",
                             "--format=csv,noheader,nounits"])
        tot, used, free = (float(x) / 1024 for x in out.strip().splitlines()[0].split(","))
    except Exception:                     # no card, no driver tool, or an answer we cannot read: unknown, said so
        return None
    if not (tot > 0 and 0 <= free <= tot):
        return None
    return {"total_gb": round(tot, 2), "used_gb": round(used, 2), "free_gb": round(free, 2)}


def _run(cmd, timeout=10):
    flags = 0x08000000 if os.name == "nt" else 0          # CREATE_NO_WINDOW: no console flashes on the owner's screen
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=True,
                          creationflags=flags).stdout


def _cim_free(run=None):
    """(available, total) bytes from Windows' own CIM figures (FreePhysicalMemory / TotalVisibleMemorySize, KB)."""
    out = (run or _run)(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                         "Get-CimInstance Win32_OperatingSystem | Select-Object FreePhysicalMemory,"
                         "TotalVisibleMemorySize | ConvertTo-Json -Compress"], timeout=20)
    j = json.loads(out)
    return int(j["FreePhysicalMemory"]) * 1024, int(j["TotalVisibleMemorySize"]) * 1024


def ram(readers=None, cim=None):
    """{total_gb, avail_gb, source} of the machine's memory, or None when no reader is believable."""
    import memprobe
    used, total = memprobe.system_used(readers)
    if used is not None:
        return {"total_gb": round(total / _GB, 2), "avail_gb": round((total - used) / _GB, 2), "source": "memprobe"}
    if os.name != "nt" and cim is None:
        return None
    try:
        avail, total = (cim or _cim_free)()
    except Exception:                     # PowerShell missing or slow: unknown, and the caller refuses to load
        return None
    if memprobe.why_not(total - avail, total, None, memprobe.installed_bytes()) is not None:
        return None
    return {"total_gb": round(total / _GB, 2), "avail_gb": round(avail / _GB, 2), "source": "Windows CIM"}


def fits(name, spec, inv, ram_now, vram_now, loaded_now, ram_reserve=RAM_RESERVE_GB, vram_reserve=VRAM_RESERVE_GB):
    """(ok, why, figures): whether `name` can be loaded now without pushing the PC's free RAM under `ram_reserve`. A
    model already loaded fits (nothing new is loaded). `inv` is installed(); `ram_now` ram(); `vram_now` vram()."""
    if any(m.get("name") == name for m in loaded_now or []):
        return True, None, {"loaded": True}
    info = (inv or {}).get(name)
    if not info:
        return False, f"{name} is not installed on the PC", {}
    need = info["size_gb"] * LOAD_FACTOR + float(spec.get("kv_gb") or 0)
    card = max(0.0, (vram_now or {}).get("free_gb", 0.0) - vram_reserve) if vram_now else 0.0
    on_card = min(need, card)
    ram_need = need - on_card + ram_reserve
    figs = {"need_gb": round(need, 1), "on_card_gb": round(on_card, 1), "ram_need_gb": round(ram_need, 1),
            "ram_free_gb": (ram_now or {}).get("avail_gb"), "vram_free_gb": (vram_now or {}).get("free_gb")}
    if not ram_now:
        return False, "the PC's free memory cannot be read, so no model is loaded (it could run the PC out)", figs
    if ram_now["avail_gb"] < ram_need:
        return False, (f"{name} needs about {ram_need:.1f} GB of free RAM ({need:.1f} GB for the model and its "
                       f"context, {on_card:.1f} GB of it on the graphics card, {ram_reserve:g} GB kept free); "
                       f"{ram_now['avail_gb']:.1f} GB is free"), figs
    return True, None, figs


def snapshot(cfg=None, get=None, ram_fn=None, vram_fn=None, checks=None, now=None):
    """The lane's view for the status indicator and the selector: {models, default, problems, ollama, resources}.
    Each model: label, timeout_s, reasoning, installed, size_gb, json_ok (None = not checked for this digest yet),
    eligible, why. `checks`: {name: {digest, ok, ...}} from the lane's JSON-check record."""
    cfg = load_cfg() if cfg is None else cfg
    models, problems = approved(cfg)
    checks = checks or {}
    inv, up, err = {}, [], None
    try:
        inv = installed(get)
        up = loaded(get)
    except Exception as e:                # Ollama off: every model reads "not installed", the reason says why
        err = f"the local model server is not answering ({type(e).__name__})"
    rows = []
    for n, s in models.items():
        i = inv.get(n)
        ck = checks.get(n) if isinstance(checks.get(n), dict) else {}
        json_ok = ck.get("ok") if i and ck.get("digest") == i["digest"] else None
        why = (err if err else None) or (None if i else f"not installed: run `ollama pull {n}`")
        if not why and json_ok is None:
            why = "waiting for its JSON check (runs when the PC is free)"
        elif not why and json_ok is False:
            why = "failed the strict JSON check: " + "; ".join(ck.get("failures") or [])[:200]
        rows.append({"name": n, "label": s["label"], "timeout_s": s["timeout_s"], "reasoning": bool(s["think"]),
                     "installed": bool(i), "size_gb": (i or {}).get("size_gb"), "digest": (i or {}).get("digest"),
                     "json_ok": json_ok,
                     "eligible": why is None, "why": why})
    return {"models": rows, "default": default_model(cfg, models), "problems": problems[:6],
            "ollama": None if err else "answering", "resources": {
                "ram": (ram_fn or ram)(), "vram": (vram_fn or vram)(), "loaded": up},
            "at": time.time() if now is None else now}
