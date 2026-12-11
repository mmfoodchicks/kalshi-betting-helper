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
import re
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


def _whole(spec, key, lo, hi):
    v = spec.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f"{key} must be a whole number from {lo} to {hi}")
    return v


def _options(d, key):
    """Sampling options (ai_reasoning.SAMPLING_KEYS), each a number in its range; seed a whole number."""
    import ai_reasoning as RS
    if d is None:
        return {}
    if not isinstance(d, dict):
        raise ValueError(f"{key} must be an object")
    out = {}
    for k, v in d.items():
        if k not in RS.SAMPLING_KEYS:
            raise ValueError(f"{key}.{k} is not a sampling option ({', '.join(sorted(RS.SAMPLING_KEYS))})")
        lo, hi = RS.SAMPLING_KEYS[k]
        whole = k in ("seed", "top_k")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (whole and not isinstance(v, int)) \
                or not lo <= v <= hi:
            raise ValueError(f"{key}.{k} must be {'a whole number' if whole else 'a number'} from {lo} to {hi}")
        out[k] = v
    return out


def _reasoning_spec(spec, ctx):
    """The model's reasoning controls from its vigil-pc.cfg entry (ai_reasoning), or ValueError saying what is wrong.
    A budget the owner sets must fit the context beside the prompt; one left unset is fitted to what the context
    leaves (the default, or less)."""
    import ai_reasoning as RS
    ans = _whole(spec, "answer_tokens", 128, 16384) or RS.ANSWER_TOKENS
    tb = _whole(spec, "think_budget", 256, 65536)
    if tb is None:
        tb = min(RS.THINK_BUDGET, ctx - ans - RS.NUM_PREDICT_SLACK - RS.PROMPT_ROOM_MIN)
        if tb < 256:
            raise ValueError(RS.context_problem(ctx, 256, ans))
    why = RS.context_problem(ctx, tb, ans)
    if why:
        raise ValueError(why)
    rp = _whole(spec, "replan_max", 0, 20)
    # the question's whole thinking budget (v2 answers): at least one step's, at most 16 steps'; unset is
    # ai_reasoning.TOTAL_FACTOR steps' (Fable: the docs said it was settable and this refused to read it)
    tt = _whole(spec, "think_total", 256, 16 * 65536)
    if tt is not None and tt < tb:
        raise ValueError(f"think_total {tt} is under think_budget {tb}: the question's budget holds at least one step")
    ft = spec.get("final_think", False)
    if not (type(ft) is bool or ft in ("low", "medium", "high")):       # 0 == False: a number is not a setting
        raise ValueError('final_think must be false, true, "low", "medium" or "high"')
    return {"think_budget": tb, "think_total": tt or RS.TOTAL_FACTOR * tb, "answer_tokens": ans,
            "replan_max": RS.REPLAN_MAX if rp is None else rp,
            "final_think": ft, "options": _options(spec.get("options"), "options"),
            "final_options": _options(spec.get("final_options"), "final_options")}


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
        if not (think is None or type(think) is bool or think in ("low", "medium", "high")):   # never 0 / 1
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
        try:
            rc = _reasoning_spec(spec, ctx)
        except ValueError as e:
            problems.append(f"{n}: {e}")
            continue
        exp = spec.get("experimental", False)
        if not isinstance(exp, bool):
            problems.append(f"{n}: experimental must be true or false")
            continue
        # think False is KEPT (a model told not to think is told so: ai_provider sends it); unset is None, the model's
        # own default -- for Bonsai 2.5 that default is its heaviest effort, xhigh
        out[n] = dict({"label": str(spec.get("label") or n)[:40], "timeout_s": t, "think": think, "num_ctx": ctx,
                       "kv_gb": round(kv, 2), "experimental": exp}, **rc)
    return out, problems


def settings_sig(spec):
    """The settings a JSON check or probe verdict was reached under, as one short hash: the reasoning controls the
    model runs with (context, think, budgets, sampling) and the check's and probe's versions. A changed setting or a
    changed check is a new verdict to earn."""
    import hashlib
    import ai_probe
    import ai_reasoning
    c = ai_reasoning.controls(spec)
    key = json.dumps({"c": c, "check": ai_provider.JSON_CHECK_VERSION, "probe": ai_probe.PROBE_VERSION},
                     sort_keys=True, default=str)
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def default_model(cfg, models):
    """The model a question with none named runs on: cfg "ai_model", else the first approved -- never an experimental
    one (the owner: "Do not deploy Bonsai automatically")."""
    want = norm(cfg.get("ai_model")) if isinstance(cfg, dict) and cfg.get("ai_model") else None
    if want in models and not models[want].get("experimental"):
        return want
    return next((n for n, s in models.items() if not s.get("experimental")), None)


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
            # `raw`: Ollama's own fields as it gave them (2026-12-09: /api/ps read Gemma 4 at 1.37 GB beside a 7.47 GB
            # weights file and a 9.12 GB card rise -- the next reader needs what Ollama said, not only our rounding)
            raw = {k: m.get(k) for k in ("size", "size_vram", "context_length", "expires_at") if k in m}
            det = m.get("details") if isinstance(m.get("details"), dict) else {}
            raw.update({k: det.get(k) for k in ("family", "families", "parameter_size", "quantization_level")
                        if k in det})
            out.append({"name": norm(m["name"]), "size_gb": round(float(m.get("size") or 0) / _GB, 2),
                        "vram_gb": round(float(m.get("size_vram") or 0) / _GB, 2), "raw": raw})
    return out


def gpu_procs(run=None):
    """{"ollama": [{pid, name, used_mib}], "other": {count, used_mib}} -- the card's memory by process, as nvidia-smi
    reports it (Windows' WDDM driver can answer "[N/A]" per process; kept as it came), or None when nvidia-smi does not
    answer. The arena records it beside /api/ps: Gemma 4's /api/ps entry read 1.37 GB while the card rose 9 GB, and only
    the card's own per-process figures can say whether a second runner (a draft model) held the rest.

    Only Ollama's own processes are named, and by the program's FILE NAME: nvidia-smi gives every program's full path
    (a Windows path carries the owner's user name) and every app on the card, and an arena record is published on the
    data branch (Fable, 2026-12-10). Everything else is a count and its total memory."""
    try:
        out = (run or _run)(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
                             "--format=csv,noheader,nounits"])
    except Exception:                     # no card, no driver tool, or an answer we cannot read: unknown, said so
        return None
    mine, other_n, other_mib, other_unread = [], 0, 0.0, 0
    for line in (out or "").strip().splitlines()[:40]:
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 3:
            continue
        used = parts[-1]
        mib = float(used) if re.fullmatch(r"\d+(?:\.\d+)?", used) else None
        base = re.split(r"[\\/]", ",".join(parts[1:-1]))[-1][:60]
        if re.match(r"(?:ollama|llama)", base, re.I):
            mine.append({"pid": parts[0], "name": base, "used_mib": mib if mib is not None else used[:12]})
        else:
            other_n += 1
            if mib is None:
                other_unread += 1
            other_mib += mib or 0.0
    # 2026-12-11: on Windows every process read "[N/A]" and the record said "26 others, 0.0 MiB" -- unknown is not zero.
    # The total is given only when every other process reported one
    return {"ollama": mine[:10], "other": {"count": other_n, "unread": other_unread,
                                           "used_mib": round(other_mib, 1) if not other_unread else None}}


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


def snapshot(cfg=None, get=None, ram_fn=None, vram_fn=None, checks=None, now=None, probes=None):
    """The lane's view for the status indicator and the selector: {models, default, problems, ollama, resources}.
    Each model: label, timeout_s, reasoning, installed, size_gb, json_ok (None = not checked for this digest yet),
    eligible, why. `checks`: {name: {digest, ok, ...}} from the lane's JSON-check record; `probes` likewise from its
    compatibility-probe record (ai_probe) -- an EXPERIMENTAL model is offered only once its probe passed for the
    digest installed now, and is never the default."""
    cfg = load_cfg() if cfg is None else cfg
    models, problems = approved(cfg)
    checks, probes = checks or {}, probes or {}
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
        sig = settings_sig(s)
        # a verdict holds for the digest AND the settings it was reached under (Fable's review, 2026-12-09: a PASS at
        # one thinking budget or context said nothing about another), and the check's own version
        json_ok = ck.get("ok") if i and ck.get("digest") == i["digest"] and ck.get("sig") == sig else None
        why = (err if err else None) or (None if i else f"not installed: run `ollama pull {n}`")
        if not why and json_ok is None and s.get("experimental"):
            why = (f"experimental: waiting for its compatibility probe (`python pc_worker.py --ai-probe {n}`), "
                   f"which runs its JSON check")
        elif not why and json_ok is None and ck.get("ok") is None and ck.get("infra") and ck.get("sig") == sig:
            why = ("its JSON check could not run (the machine, not the model: " + str((ck.get("infra") or [""])[0])[:120]
                   + "); it is tried again later")
        elif not why and json_ok is None:
            why = "waiting for its JSON check (runs when the PC is free)"
        elif not why and json_ok is False:
            why = "failed the strict JSON check: " + "; ".join(ck.get("failures") or [])[:400]
            if (ck.get("rerun") or {}).get("ok"):
                why += (" (it PASSED when run again only to record its turns; kept failed until the owner decides)")
        pr = probes.get(n) if isinstance(probes.get(n), dict) else {}
        probe_ok = pr.get("ok") if i and pr.get("digest") == i["digest"] and pr.get("sig") == sig else None
        if not why and s.get("experimental") and probe_ok is not True:
            why = (f"experimental: offered only after its compatibility probe passes (`python pc_worker.py --ai-probe "
                   f"{n}`)" if probe_ok is None else
                   "experimental: its compatibility probe failed: " + "; ".join(pr.get("failures") or [])[:200])
        # what each failing turn of its JSON check sent, and how its reasoning ended (the owner's evidence for a model
        # left out of the list; the check's own prompts only -- never one of his questions)
        failed_steps = [x for x in (ck.get("steps") or []) if isinstance(x, dict) and not x.get("ok")][:5] \
            if json_ok is False else []
        rows.append({"name": n, "label": s["label"], "timeout_s": s["timeout_s"], "reasoning": bool(s["think"]),
                     "check_failed": failed_steps,
                     "installed": bool(i), "size_gb": (i or {}).get("size_gb"), "digest": (i or {}).get("digest"),
                     "json_ok": json_ok, "experimental": bool(s.get("experimental")), "probe_ok": probe_ok,
                     "eligible": why is None, "why": why})
    return {"models": rows, "default": default_model(cfg, models), "problems": problems[:6],
            "ollama": None if err else "answering", "resources": {
                "ram": (ram_fn or ram)(), "vram": (vram_fn or vram)(), "loaded": up},
            "at": time.time() if now is None else now}
