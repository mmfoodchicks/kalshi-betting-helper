"use strict";
// NBA DFS on the NBA tab (2026-12-02; nba_dfs.py, the /api/nba/dfs routes). The owner's DraftKings salary file --
// loaded from his download or read straight from DraftKings' slate -- IS the player pool; the server re-reads it on
// every request, so a lineup is always checked against the file it was built from. The screen holds the file's text,
// the owner's settings and the lineups; every number on it comes from the server. One delegated listener per mount,
// no inline handlers, every string from the file or the server escaped (_ndEsc).
// Availability is nba_availability's gate (the server's word on every player): OUT never; doubtful, questionable,
// unknown, stale or unread players only once the owner CONFIRMS each one here (_ND.confirmed, upload ids), and every
// build, check, export and late swap sends those confirmations -- nothing is available as a group.
// The injury watch (nba_dfs_live): the card polls /api/nba/dfs/live once a minute while it is on screen and shows
// what changed since the owner's last build, with a one-tap Rebuild -- it never rebuilds, enters or changes a lineup
// by itself. The owner's own words on a player ("confirmed starting", "confirmed out", a minutes limit) are typed in
// his breakdown, kept on the server labelled OWNER-CONFIRMED, and expire at his game's tip.
const _ND_POLL_MS = 60000;
const _ND = {
  csv: "", source: "", dg: "", slate: null, slates: null, sort: { key: "salary", dir: -1 },
  filter: { q: "", pos: "", status: "" }, open: {}, res: null, lineups: [], checks: [], edit: null, shown: 60,
  locks: [], excludes: [], captains: [], exposure: {}, confirmed: [], busy: false, msg: "", bad: false, swap: {},
  live: null, builtTs: null, ovMin: {}, poll: null,
};
const _ND_KEY = "vigil.nbadfs.settings";
const _ND_SET = ["objective", "n", "min_unique", "max_exposure", "salary_min", "salary_max", "q_max",
  "uncertain_max", "team_max", "game_max", "team_exposure", "team_stack", "game_exposure", "game_stack"];
const _ND_DEF = { objective: "mean", n: "1", min_unique: "2", max_exposure: "", salary_min: "", salary_max: "",
  q_max: "", uncertain_max: "", team_max: "", game_max: "", team_exposure: "",
  team_stack: "3", game_exposure: "", game_stack: "4" };
// objective choices: [value sent, floor_q / ceil_q, label]
const _ND_OBJ = [["mean", "", "Mean (projected points)"], ["median", "", "Median"],
  ["floor", "25", "Floor (sum of p25s)"], ["floor", "10", "Floor (sum of p10s)"],
  ["ceiling", "90", "Ceiling (sum of p90s)"], ["ceiling", "95", "Ceiling (sum of p95s)"],
  ["value", "", "Value (points per $1K)"]];
let _ndSettings = Object.assign({}, _ND_DEF, { obj_q: "" });

function _ndEsc(x) {
  return String(x == null ? "" : x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function _ndNum(v, d) { return v == null || !isFinite(v) ? "–" : Number(v).toFixed(d == null ? 1 : d); }
function _ndMoney(v) { return v == null || !isFinite(v) ? "–" : "$" + Number(v).toLocaleString("en-US"); }
// An epoch in the owner's time (Mountain).
// The projection model's own verdict (nba_dfs_proj's pre-registered backtest) with every caveat it states, and
// its notes (no simulation store yet; a store older than the board's latest injury read) -- printed, never folded.
function _ndValidation(pm) {
  const v = pm.validation;
  let h = "";
  if (v) {
    const cav = (v.caveats || []).map(_ndEsc);
    h += `<div class="small nd-valid">Projection model: <b>${_ndEsc(v.label)}</b> (its pre-registered backtest's verdict)${cav.length ? ` · caveats: ${cav.join(" · ")}` : ""}</div>`;
    if (v.detail) h += `<details class="small nd-muted"><summary>what the backtest found</summary>${_ndEsc(v.detail)}</details>`;
  }
  if (pm.notes && pm.notes.length) h += `<p class="small nd-muted">${pm.notes.map(_ndEsc).join(" · ")}</p>`;
  return h;
}

function _ndMT(ts) {
  if (!ts) return "–";
  return new Date(ts * 1000).toLocaleString("en-US", { timeZone: "America/Denver", weekday: "short", hour: "numeric",
    minute: "2-digit" }) + " MT";
}
// DraftKings' lobby writes Eastern wall-clock time with no zone ("2026-12-02T19:00:00.0000000"). Mountain time is two
// hours behind Eastern all year (both zones change clocks on the same dates), so the wall clock less two hours.
function _ndLobbyMT(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(String(s || ""));
  if (!m) return "";
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4] - 2, +m[5]));
  return d.toLocaleString("en-US", { timeZone: "UTC", weekday: "short", hour: "numeric", minute: "2-digit" }) + " MT";
}
function _ndLoadSettings() {
  try {
    const s = JSON.parse(localStorage.getItem(_ND_KEY) || "null");
    if (s && typeof s === "object") for (const k of _ND_SET.concat(["obj_q"])) if (k in s) _ndSettings[k] = String(s[k]);
  } catch (e) { /* a private window: the defaults */ }
}
function _ndSaveSettings() {
  try { localStorage.setItem(_ND_KEY, JSON.stringify(_ndSettings)); } catch (e) { /* not kept: fine */ }
}

// Opens the mount (the NBA tab's initNBA calls it every time the tab opens).
function nbaDfsShow(el) {
  if (!el) return;
  if (!el.dataset.wired) {
    el.dataset.wired = "1";
    _ndLoadSettings();
    el.addEventListener("click", (ev) => _ndClick(el, ev));
    el.addEventListener("change", (ev) => _ndChange(el, ev));
    el.addEventListener("input", (ev) => _ndInput(el, ev));
    _ndDraw(el);
    _ndLoadSlates(el);
    _ND.poll = setInterval(() => _ndPoll(el), _ND_POLL_MS);
  }
}

// ---- the injury watch ---------------------------------------------------------------------------------------------
function _ndSince() { return _ND.builtTs || (_ND.slate && _ND.slate.read_ts) || null; }

async function _ndPoll(el) {
  if (!_ND.slate || _ND.busy || document.hidden || !el.offsetParent) return;
  const d = await _ndJSON("/api/nba/dfs/live", { csv: _ND.csv, since: _ndSince() }).catch(() => null);
  if (!d || d.error) return;
  _ND.live = d;
  const box = el.querySelector(".nd-livebox");
  if (box) box.innerHTML = _ndLive();
}

async function _ndOverride(el, id, kind) {
  const body = { csv: _ND.csv, id, kind };
  if (kind === "minutes") body.minutes = Number(_ND.ovMin[id]);
  _ND.busy = true; _ndDraw(el);
  const d = await _ndJSON("/api/nba/dfs/override", body).catch(() => ({ error: "network error" }));
  _ND.busy = false;
  if (d.error) { _ND.msg = d.error; _ND.bad = true; _ndDraw(el); return; }
  _ND.live = d.live || _ND.live;
  const open = Object.assign({}, _ND.open);
  await _ndReadSlate(el);                  // the gate and the chips are the server's: read the file again
  _ND.open = open; _ndDraw(el);
}

function _ndChangeLine(c) {
  if (c.kind === "status") {
    return `<b>${_ndEsc(c.name)}</b>: ${_ndEsc(c.from)} → ${_ndEsc(c.to)} (${_ndEsc(c.from_word)} → ${_ndEsc(c.to_word)}), read ${_ndMT(c.ts)}`;
  }
  const pts = c.mean_from == null || c.mean_to == null ? (c.mean_to == null ? "no longer projected" : `now projected ${_ndNum(c.mean_to)}`)
    : `${_ndNum(c.mean_from)} → ${_ndNum(c.mean_to)} pts`;
  const mins = c.minutes_from != null && c.minutes_to != null ? ` · minutes ${_ndNum(c.minutes_from)} → ${_ndNum(c.minutes_to)}` : "";
  return `<b>${_ndEsc(c.name)}</b>: ${pts}${mins} (recalculated ${_ndMT(c.ts)})`;
}

function _ndLive() {
  const v = _ND.live;
  if (!v) return "";
  const games = (v.games || []).map((g) => `${_ndEsc(g.game)} ${_ndMT(g.tip_ts)}: ${g.tipped ? "tipped" : g.in_window
    ? (g.read_ts ? `ESPN read ${_ndMT(g.read_ts)}${g.ok === false ? " (the last read failed)" : ""}` : "first read due")
    : `watch opens ${_ndMT(g.window_open_ts)}`}`).join(" · ");
  const pm = (_ND.slate && _ND.slate.projections && _ND.slate.projections.meta) || {};
  const newer = v.recalc_ts && (!pm.live_recalc_ts || v.recalc_ts > pm.live_recalc_ts);
  const ch = (v.changes || []).slice().reverse();
  let h = `<div class="small nd-head">Injury watch: ESPN's listing every ${Math.round((v.every_s || 300) / 60)} min from ${Math.round((v.window_s || 5400) / 60)} min before each tip${v.recalc_ts ? ` · projections recalculated ${_ndMT(v.recalc_ts)}` : ""}</div>`;
  if (games) h += `<p class="small nd-muted">${games}</p>`;
  if (v.recalc_pending) {
    // a recalculation the watch owes (refused while the server was busy, failed, or not saved): it is asked again
    // every pass until it lands or the games tip -- until then the projections below are the older ones
    h += `<p class="small nd-warn">Recalculation pending since ${_ndMT(v.recalc_pending.since)} (${_ndEsc(v.recalc_pending.why || "")}): the projections below predate the newest injury read; it is retried every minute until it lands or the games tip.</p>`;
  }
  if (ch.length || newer) {
    h += `<div class="nd-changes small"><b>${ch.length ? `${v.n_changes} change${v.n_changes === 1 ? "" : "s"} since your ${_ND.builtTs ? "last build" : "file was read"}` : "New projections"}</b>${newer ? " · the card's projections are older than the newest recalculation" : ""}
      <ul>${ch.slice(0, 12).map((c) => `<li>${_ndChangeLine(c)}</li>`).join("")}</ul>${ch.length > 12 ? `<p class="nd-muted">and ${ch.length - 12} more</p>` : ""}
      <button type="button" class="primary" data-nd="rebuild"${_ND.busy ? " disabled" : ""}>Rebuild with the newest projections</button>
      <span class="nd-muted">Nothing is rebuilt, entered or changed until you tap it.</span></div>`;
  }
  h += `<p class="small nd-muted">${_ndEsc(v.starters || "")}</p>`;
  return h;
}

async function _ndRebuild(el) {
  await _ndReadSlate(el);
  if (_ND.slate && _ND.slate.projections && _ND.slate.projections.available) await _ndBuild(el);
}

async function _ndJSON(url, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(url, opt);
  let d = {};
  try { d = await r.json(); } catch (e) { d = { error: `the server answered ${Number(r.status)}` }; }
  d._status = r.status;
  return d;
}

async function _ndLoadSlates(el) {
  // late=1: the server keeps a classic slate the lobby dropped at its first tip, in progress, until its last game
  // starts (late swap; nba_dfs.late_swap_slates)
  const d = await _ndJSON("/api/dfs/slates?sport=nba&late=1").catch(() => ({ error: "DraftKings' lobby could not be read" }));
  _ND.slates = d.error ? { error: d.error } : (d.slates || []);
  _ndDraw(el);
}

async function _ndLoadPool(el, dg) {
  _ND.busy = true; _ND.msg = "Reading DraftKings' player pool…"; _ND.bad = false; _ndDraw(el);
  const d = await _ndJSON(`/api/nba/dfs/pool?dg=${encodeURIComponent(dg)}`).catch(() => ({ error: "network error" }));
  _ND.busy = false;
  if (d.error) { _ND.msg = d.error; _ND.bad = true; _ndDraw(el); return; }
  _ND.csv = d.csv; _ND.dg = String(dg);
  _ND.source = `DraftKings draft group ${dg}` + (d.source === "pc-relay" ? " (relayed by your PC)" : "");
  await _ndReadSlate(el);
}

async function _ndReadSlate(el) {
  _ND.busy = true; _ND.msg = "Reading the salary file…"; _ND.bad = false; _ndDraw(el);
  const d = await _ndJSON("/api/nba/dfs/slate", { csv: _ND.csv }).catch(() => ({ error: "network error" }));
  _ND.busy = false;
  if (d.error) { _ND.slate = null; _ND.msg = d.error; _ND.bad = true; _ndDraw(el); return; }
  if (_ND.slate && _ND.slate.signature !== d.signature) {
    _ND.res = null; _ND.lineups = []; _ND.checks = []; _ND.locks = []; _ND.excludes = []; _ND.captains = []; _ND.exposure = {};
    _ND.confirmed = []; _ND.builtTs = null; _ND.live = null;
  }
  _ND.slate = d; _ND.msg = ""; _ND.open = {}; _ND.shown = 60;
  _ndDraw(el);
  _ndPoll(el);
}

function _ndSettingsBody() {
  const s = {};
  for (const k of _ND_SET) {
    const v = _ndSettings[k];
    if (v === "" || v == null) continue;
    s[k] = k === "objective" ? v : Number(v);
  }
  if (s.objective === "floor" && _ndSettings.obj_q) s.floor_q = Number(_ndSettings.obj_q);
  if (s.objective === "ceiling" && _ndSettings.obj_q) s.ceil_q = Number(_ndSettings.obj_q);
  s.locks = _ND.locks.slice(); s.excludes = _ND.excludes.slice(); s.captains = _ND.captains.slice();
  s.confirmed = _ND.confirmed.slice();
  s.exposure = {};
  for (const [id, v] of Object.entries(_ND.exposure)) {
    if (v.min !== "" || v.max !== "") s.exposure[id] = { min: v.min === "" ? 0 : Number(v.min), max: v.max === "" ? 100 : Number(v.max) };
  }
  return s;
}

async function _ndBuild(el) {
  if (!_ND.slate) return;
  _ND.busy = true; _ND.msg = "Building…"; _ND.bad = false; _ndDraw(el);
  const d = await _ndJSON("/api/nba/dfs/build", { csv: _ND.csv, settings: _ndSettingsBody() }).catch(() => ({ error: "network error" }));
  _ND.busy = false;
  if (d.error) { _ND.msg = d.error; _ND.bad = true; _ndDraw(el); return; }
  _ND.res = d;
  _ND.builtTs = Date.now() / 1000;
  _ND.lineups = (d.export_ids || []).map((x) => x.slice());
  _ND.checks = (d.lineups || []).map(() => null);
  _ND.edit = null; _ND.swap = {};
  _ND.msg = (d.refused && d.refused.length) ? d.refused.join(" · ") : ""; _ND.bad = !!(d.refused && d.refused.length);
  _ndDraw(el);
}

// Re-checks one lineup against the file (after an edit) -- the server's answer is final.
async function _ndCheck(el, i) {
  const d = await _ndJSON("/api/nba/dfs/validate", { csv: _ND.csv, lineups: [_ND.lineups[i]], confirmed: _ND.confirmed.slice() })
    .catch(() => ({ error: "network error" }));
  _ND.checks[i] = d.error && !d.results ? { errors: [d.error], warnings: [] } : (d.results || [{}])[0];
  _ndDraw(el);
}

async function _ndExport(el) {
  if (!_ND.lineups.length) return;
  const body = { csv: _ND.csv, lineups: _ND.lineups, confirmed: _ND.confirmed.slice() };
  if (_ND.res && _ND.res.signature) body.signature = _ND.res.signature;
  const d = await _ndJSON("/api/nba/dfs/validate", body).catch(() => ({ error: "network error" }));
  if (!d.ok) {
    _ND.checks = (d.results || []).map((r) => r);
    _ND.msg = d.error || "a lineup failed DraftKings' rules; nothing was exported"; _ND.bad = true; _ndDraw(el); return;
  }
  const blob = new Blob([d.csv], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `DKUpload_NBA_${d.mode}_${new Intl.DateTimeFormat("en-CA", { timeZone: "America/Denver" }).format(new Date())}.csv`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  _ND.msg = `Exported ${d.n} lineup${d.n === 1 ? "" : "s"}, each re-checked against the salary file.`; _ND.bad = false;
  _ndDraw(el);
}

async function _ndLateSwap(el, i) {
  const d = await _ndJSON("/api/nba/dfs/lateswap", { csv: _ND.csv, lineup: _ND.lineups[i], settings: _ndSettingsBody() })
    .catch(() => ({ error: "network error" }));
  _ND.swap[i] = d;
  _ndDraw(el);
}

// ---- events -------------------------------------------------------------------------------------------------------
function _ndToggle(list, id) {
  const k = list.indexOf(id);
  if (k >= 0) list.splice(k, 1); else list.push(id);
}
function _ndClick(el, ev) {
  const b = ev.target.closest("[data-nd]");
  if (!b || !el.contains(b)) return;
  const act = b.dataset.nd, id = b.dataset.id || "", i = Number(b.dataset.i);
  if (act === "sort") {
    const k = b.dataset.key;
    _ND.sort = _ND.sort.key === k ? { key: k, dir: -_ND.sort.dir } : { key: k, dir: k === "name" || k === "team" ? 1 : -1 };
  } else if (act === "open") {
    _ND.open[id] = !_ND.open[id];
  } else if (act === "confirm") {
    _ndToggle(_ND.confirmed, id);            // the owner's word on THIS player: the gate lets him in
    if (!_ND.confirmed.includes(id)) {       // un-confirming drops the choices that rested on it
      _ND.locks = _ND.locks.filter((x) => x !== id);
      _ND.captains = _ND.captains.filter((x) => x !== b.dataset.cpt);
    }
    _ND.checks = _ND.checks.map(() => null);
  } else if (act === "lock") {
    _ndToggle(_ND.locks, id); _ND.excludes = _ND.excludes.filter((x) => x !== id);
  } else if (act === "exclude") {
    _ndToggle(_ND.excludes, id); _ND.locks = _ND.locks.filter((x) => x !== id);
    _ND.captains = _ND.captains.filter((x) => x !== b.dataset.cpt);
  } else if (act === "captain") {
    _ND.captains = _ND.captains[0] === id ? [] : [id];
  } else if (act === "blank") {
    _ND.lineups.push((_ND.slate.rules.slots || []).map(() => ""));
    _ND.checks.push(null);
    _ND.edit = { i: _ND.lineups.length - 1, k: 0 };
  } else if (act === "more") {
    _ND.shown += 120;
  } else if (act === "pos") {
    _ND.filter.pos = b.dataset.pos || "";
  } else if (act === "build") {
    _ndBuild(el); return;
  } else if (act === "export") {
    _ndExport(el); return;
  } else if (act === "edit") {
    _ND.edit = _ND.edit && _ND.edit.i === i && _ND.edit.k === Number(b.dataset.k) ? null : { i, k: Number(b.dataset.k) };
  } else if (act === "check") {
    _ndCheck(el, i); return;
  } else if (act === "swap") {
    _ndLateSwap(el, i); return;
  } else if (act === "takeswap") {
    const d = _ND.swap[i];
    if (d && d.lineup) { _ND.lineups[i] = d.lineup.lineup.map((x) => x.id); _ND.checks[i] = null; delete _ND.swap[i]; _ndCheck(el, i); }
    return;
  } else if (act === "reslates") {
    _ndLoadSlates(el); return;
  } else if (act === "ov") {
    _ndOverride(el, id, b.dataset.kind); return;
  } else if (act === "rebuild") {
    _ndRebuild(el); return;
  } else return;
  _ndDraw(el);
}
function _ndChange(el, ev) {
  const t = ev.target;
  const k = t.dataset.ndset;
  if (k === "objective") {
    const [obj, q] = String(t.value).split(":");
    _ndSettings.objective = obj; _ndSettings.obj_q = q || ""; _ndSaveSettings(); return;
  }
  if (k) { _ndSettings[k] = t.value; _ndSaveSettings(); return; }
  if (t.dataset.nd === "slate") { if (t.value) _ndLoadPool(el, t.value); return; }
  if (t.dataset.nd === "file") {
    const f = t.files && t.files[0];
    if (!f) return;
    const r = new FileReader();
    r.onload = () => { _ND.csv = String(r.result || ""); _ND.dg = ""; _ND.source = `your file ${f.name}`; _ndReadSlate(el); };
    r.readAsText(f);
    return;
  }
  if (t.dataset.nd === "paste") { _ND.csv = t.value; _ND.dg = ""; _ND.source = "pasted text"; _ndReadSlate(el); return; }
  if (t.dataset.nd === "status") { _ND.filter.status = t.value; _ndDraw(el); return; }
  if (t.dataset.nd === "replace") {
    const e = _ND.edit;
    if (e && t.value) {
      const lu = _ND.lineups[e.i];
      lu[e.k] = t.value; _ND.checks[e.i] = null;
      const next = lu.indexOf("");                 // a lineup by hand: on to its next empty slot, checked once full
      if (next >= 0) { _ND.edit = { i: e.i, k: next }; _ndDraw(el); } else { _ND.edit = null; _ndCheck(el, e.i); }
    }
    return;
  }
  if (t.dataset.nd === "ovmin") { _ND.ovMin[t.dataset.id] = t.value; return; }
  if (t.dataset.nd === "expo") {
    const id = t.dataset.id, side = t.dataset.side;
    const cur = _ND.exposure[id] || { min: "", max: "" };
    cur[side] = t.value; _ND.exposure[id] = cur; return;
  }
}
function _ndInput(el, ev) {
  const t = ev.target;
  if (t.dataset.nd === "q") {
    _ND.filter.q = t.value;
    const box = el.querySelector(".nd-pool");
    if (box) box.innerHTML = _ndPoolTable();
  }
}

// ---- drawing ------------------------------------------------------------------------------------------------------
function _ndDraw(el) {
  const s = _ND.slate;
  const pj = s ? s.projections || {} : {};
  let h = `<div class="nd-ctl">${_ndSlatePicker()}
    <label class="track-mini nd-file">Load salary file<input type="file" accept=".csv,text/csv,text/plain" data-nd="file"/></label>
    <details class="nd-paste"><summary>or paste it</summary><textarea rows="4" data-nd="paste" placeholder="Position,Name + ID,Name,ID,Roster Position,Salary,Game Info,TeamAbbrev,AvgPointsPerGame"></textarea></details></div>`;
  if (_ND.msg) h += `<p class="nd-msg${_ND.bad ? " neg" : ""}">${_ndEsc(_ND.msg)}</p>`;
  if (s) {
    const r = s.rules || {};
    const games = Object.keys(s.games || {}).length;
    h += `<div class="nd-head small"><b>${s.mode === "showdown" ? "Showdown Captain Mode" : "Classic"}</b> · ${_ndEsc(_ND.source)} ·
      ${(s.players || []).length} players, ${games} game${games === 1 ? "" : "s"} · first tip ${_ndMT(s.first_start_ts)} ·
      read ${_ndMT(s.read_ts)}</div>`;
    h += `<div class="nd-rules small">DraftKings' rules: ${(r.slots || []).map(_ndEsc).join(" ")} · ${_ndMoney(r.cap)} cap ·
      players from ${r.min_teams}+ teams${r.min_games ? ` and ${r.min_games}+ games` : ""}${r.captain_mult ? ` · the captain scores and costs ${r.captain_mult}x` : ""} ·
      late swap ${r.late_swap ? "allowed" : "not allowed"}</div>`;
    if (r.late_swap && s.first_start_ts && s.first_start_ts * 1000 <= Date.now()) {
      h += `<p class="nd-warn small">In progress: the first game tipped ${_ndMT(s.first_start_ts)}. DraftKings takes no new entries on this slate; late swap changes an entered lineup's players whose games have not started. Put your lineup in (Start a lineup by hand, or one built here before the lock) and press Late swap on it.</p>`;
    }
    if (!pj.available) {
      h += `<p class="nd-warn">Projections unavailable: ${_ndEsc(pj.why || "no projection model answered")}. The pool, DraftKings' rules, hand-built lineups and the export work; nothing is built from DraftKings' historical average.</p>`;
    } else {
      const c = pj.counts || {};
      const pm = pj.meta || {};
      const st = pm.store || {};
      h += `<div class="small nd-head">Projections: ${c.projected} of ${c.pool} players${c.no_projection ? ` (${c.no_projection} without one are never built)` : ""}${c.outside_file_ignored ? ` · ${c.outside_file_ignored} projected players outside this file ignored` : ""}${pj.n_worlds ? ` · ${pj.n_worlds.toLocaleString()} simulated worlds` : ""}${st.built_ts ? ` · simulated ${_ndMT(st.built_ts)}` : ""}</div>`;
      h += _ndValidation(pm);
    }
    if (s.notes && s.notes.length) h += `<p class="small nd-muted">${s.notes.map(_ndEsc).join(" · ")}</p>`;
    h += `<div class="nd-livebox">${_ndLive()}</div>`;
    h += _ndSettingsForm(pj.available, s);
    h += _ndPicks(s);
    h += `<div class="nd-filters nd-ctl"><input type="search" data-nd="q" placeholder="player or team" value="${_ndEsc(_ND.filter.q)}"/>
      ${["", "PG", "SG", "SF", "PF", "C"].map((p) => `<button type="button" class="ptchip${_ND.filter.pos === p ? " on" : ""}" data-nd="pos" data-pos="${p}">${p || "All"}</button>`).join("")}
      <select data-nd="status"><option value="">every status</option><option value="ok"${_ND.filter.status === "ok" ? " selected" : ""}>available</option><option value="confirm"${_ND.filter.status === "confirm" ? " selected" : ""}>needs your confirmation</option><option value="out"${_ND.filter.status === "out" ? " selected" : ""}>out</option></select></div>`;
    h += `<div class="nd-scroll nd-pool">${_ndPoolTable()}</div>`;
    h += _ndLineups();
  }
  el.querySelector(".nd-body").innerHTML = h;
}

function _ndSlatePicker() {
  const sl = _ND.slates;
  if (sl == null) return `<select disabled><option>loading DraftKings…</option></select>`;
  if (sl.error) return `<span class="small nd-muted">${_ndEsc(sl.error)}</span> <button type="button" class="track-mini" data-nd="reslates">↻</button>`;
  if (!sl.length) return `<span class="small nd-muted">No NBA salary-cap slate posted on DraftKings right now.</span>`;
  const opts = sl.map((x) => {
    const kind = x.contest_type === 81 ? `${x.matchup || "one game"} showdown` : `Classic, ${x.games} games`;
    const tag = x.tag && x.contest_type !== 81 ? ` ${x.tag}` : "";
    const tail = x.in_progress ? `in progress · late swap until ${_ndMT(x.last_start_ts)}` : `${Number(x.n_contests || 0)} contests`;
    return `<option value="${_ndEsc(x.draft_group_id)}"${String(x.draft_group_id) === _ND.dg ? " selected" : ""}>${_ndEsc(_ndLobbyMT(x.starts))} · ${_ndEsc(kind + tag)} · ${_ndEsc(tail)}</option>`;
  }).join("");
  return `<label class="small nd-slate">DraftKings slate <select data-nd="slate"><option value="">pick a slate</option>${opts}</select></label>`;
}

function _ndSettingsForm(available, s) {
  const v = (k) => _ndEsc(_ndSettings[k]);
  const num = (k, label, title, lo, hi) => `<label class="small" title="${_ndEsc(title)}">${label} <input type="number" data-ndset="${k}" value="${v(k)}" min="${lo}" max="${hi}" placeholder="off"/></label>`;
  const objVal = `${_ndSettings.objective}${_ndSettings.obj_q ? ":" + _ndSettings.obj_q : ""}`;
  const obj = _ND_OBJ.map(([o, q, lab]) => {
    const val = q ? `${o}:${q}` : o;
    return `<option value="${val}"${val === objVal || (!q && o === _ndSettings.objective && !_ndSettings.obj_q) ? " selected" : ""}>${_ndEsc(lab)}</option>`;
  }).join("");
  const max = s.max_lineups || 20;
  return `<details class="nd-settings"${available ? " open" : ""}><summary>Build settings</summary>
    <div class="nd-ctl">
      <label class="small" title="What each lineup maximizes. Median, floor and ceiling are the SUM of each player's own figure, not the lineup's own quantile (when the model simulates worlds, the lineup's simulated spread is shown beside it).">objective <select data-ndset="objective">${obj}</select></label>
      ${num("n", "lineups", `How many lineups (up to ${max} on this server; each is the exact best given the ones before it)`, 1, max)}
      ${num("min_unique", "unique", "Each lineup must differ from every other by at least this many players", 1, 8)}
      ${num("max_exposure", "max exp%", "The most entries (as a %) any player may be in; per-player limits are in his row", 1, 100)}
      ${num("salary_min", "salary min", "Use at least this much of the $50,000", 0, 50000)}
      ${num("salary_max", "salary max", "Use at most this much (DraftKings' cap is $50,000)", 1, 50000)}
      ${num("q_max", "max confirmed", "At most this many players you confirmed (doubtful, questionable, unknown or stale status) in one lineup", 0, 8)}
      ${num("uncertain_max", "max uncertain role", "At most this many players whose rotation role the projection flags as uncertain (or whose low-end minutes are half their median or less)", 0, 8)}
      ${num("team_max", "max per team", "At most this many players from one team in a lineup", 1, 8)}
      ${num("game_max", "max per game", "At most this many players from one game in a lineup", 1, 8)}
      ${num("team_exposure", "team stack exp%", s.mode === "showdown" ? "At most this % of entries with their captain on one team" : "At most this % of entries holding a stack (the size below) from one team", 0, 100)}
      ${s.mode === "showdown" ? "" : num("team_stack", "stack size", "How many players from one team count as a stack", 2, 8)}
      ${s.mode === "showdown" ? "" : num("game_exposure", "game exp%", "At most this % of entries holding the size below from one game", 0, 100)}
      ${s.mode === "showdown" ? "" : num("game_stack", "game size", "How many players from one game count for game exposure", 2, 8)}
    </div>
    <button type="button" class="primary nd-build" data-nd="build"${available && !_ND.busy ? "" : " disabled"}>${available ? "Build" : "Build (projections unavailable)"}</button>
  </details>`;
}

function _ndPicks(s) {
  const by = {};
  for (const p of s.players || []) { by[p.id] = p; if (p.cpt_id) by[p.cpt_id] = p; }
  const chip = (id, kind) => { const p = by[id]; return p ? `<span class="pk-chip pk-${kind}">${_ndEsc(kind === "exclude" ? "✕" : kind === "captain" ? "CPT" : "🔒")} ${_ndEsc(p.name)}</span>` : ""; };
  const parts = _ND.locks.map((x) => chip(x, "force")).concat(_ND.captains.map((x) => chip(x, "captain")), _ND.excludes.map((x) => chip(x, "exclude")));
  const ex = Object.entries(_ND.exposure).filter(([, v]) => v.min !== "" || v.max !== "").map(([id, v]) => { const p = by[id]; return p ? `<span class="pk-chip">${_ndEsc(p.name)} ${_ndEsc(v.min || 0)}-${_ndEsc(v.max || 100)}%</span>` : ""; });
  if (!parts.length && !ex.length) return "";
  return `<div class="pk-chips">${parts.join("")}${ex.join("")}</div>`;
}

function _ndRows() {
  const s = _ND.slate;
  if (!s) return [];
  const q = _ND.filter.q.trim().toLowerCase(), pos = _ND.filter.pos, st = _ND.filter.status;
  let rows = (s.players || []).filter((p) => (!q || p.name.toLowerCase().includes(q) || p.team.toLowerCase() === q)
    && (!pos || (p.positions || []).includes(pos)) && (!st || p.avail === st));
  const k = _ND.sort.key, dir = _ND.sort.dir;
  const val = (p) => k === "minutes" ? (p.minutes ? p.minutes.mean : null) : p[k];
  rows = rows.slice().sort((a, b) => {
    const x = val(a), y = val(b);
    if (x == null && y == null) return a.salary < b.salary ? 1 : -1;
    if (x == null) return 1;
    if (y == null) return -1;
    return (typeof x === "string" ? x.localeCompare(y) : x - y) * dir;
  });
  return rows;
}

function _ndPoolTable() {
  const s = _ND.slate;
  const rows = _ndRows();
  const th = (k, lab, title) => `<th><button type="button" class="nd-th" data-nd="sort" data-key="${k}" title="${_ndEsc(title || "")}">${lab}${_ND.sort.key === k ? (_ND.sort.dir > 0 ? " ▲" : " ▼") : ""}</button></th>`;
  // The owner's order (2026-12-03): name, position(s), team / opponent, salary, mean, median, p90, minutes, value,
  // status with its read time (Mountain), flags -- then the rest. Every figure is the payload's (nba_dfs.pool_view).
  let h = `<table class="nd-table"><thead><tr>${th("name", "Player")}<th>Pos</th>${th("team", "Team")}${th("salary", "Salary")}
    ${th("mean", "Mean")}${th("median", "Median")}${th("ceiling", "p90", "90th percentile of his fantasy points")}${th("minutes", "Min", "Projected minutes")}
    ${th("value_per_k", "Pts/$1K", "Projected points per $1,000 of salary")}<th title="nba_availability's word on him, and when his status was read">Status</th><th>Flags</th>
    <th title="Starter per the projection (or DraftKings' Starting column)">Start</th>${th("floor", "p25", "25th percentile (the floor objective)")}<th title="Ownership is not modelled yet">Own</th>${th("hist_fppg", "DK avg", "DraftKings' AvgPointsPerGame: a historical season average, shown for reference and never used as tonight's projection")}<th></th></tr></thead><tbody>`;
  for (const p of rows.slice(0, _ND.shown)) {
    const locked = _ND.locks.includes(p.id), excl = _ND.excludes.includes(p.id), cpt = p.cpt_id && _ND.captains.includes(p.cpt_id);
    const g = p.gate || {}, conf = _ND.confirmed.includes(p.id);
    const stCls = p.avail === "out" ? "nd-out" : p.avail === "confirm" ? (conf ? "nd-ok" : "nd-q") : "";
    const usable = p.avail === "ok" || (p.avail === "confirm" && conf);
    // flags: the projection's role doubt and its own flags, then the owner's words (all the payload's)
    const flags = (p.uncertain ? ["role?"] : []).concat((p.flags || []).map(String));
    const flagHtml = flags.map((f) => `<span class="nd-flag">${_ndEsc(f)}</span>`).join(" ")
      + (p.owner ? ` <span class="nd-owner-chip">${_ndEsc(_ndOwnerWord(p.owner))}</span>` : "");
    const readTs = (p.gate || {}).read_ts;
    h += `<tr class="${excl ? "nd-excl" : ""}"><td><button type="button" class="nd-name" data-nd="open" data-id="${_ndEsc(p.id)}">${_ndEsc(p.name)}</button></td>
      <td class="nd-l">${_ndEsc((p.positions || []).join("/"))}</td>
      <td class="nd-l">${_ndEsc(p.team)} <span class="nd-muted">v ${_ndEsc(p.opp)}</span></td><td>${_ndMoney(p.salary)}${p.cpt_salary ? `<span class="nd-pos">CPT ${_ndMoney(p.cpt_salary)}</span>` : ""}</td>
      <td><b>${_ndNum(p.mean)}</b></td><td>${_ndNum(p.median)}</td><td>${_ndNum(p.ceiling)}</td><td>${_ndNum(p.minutes ? p.minutes.mean : null)}</td>
      <td>${_ndNum(p.value_per_k, 2)}</td>
      <td class="nd-l ${stCls}" title="${_ndEsc(g.reason || "")}">${_ndEsc(g.flag || (p.avail === "ok" ? "✓" : p.avail === "out" ? "OUT" : "held"))}${p.avail === "confirm" && conf ? " ✓" : ""}${p.avail === "confirm" ? `<button type="button" class="pk-btn nd-conf${conf ? " pk-on" : ""}" data-nd="confirm" data-id="${_ndEsc(p.id)}" data-cpt="${_ndEsc(p.cpt_id || "")}" title="${_ndEsc(g.reason || "")}">${conf ? "confirmed" : "confirm"}</button>` : ""}<span class="nd-pos">${String(g.source || "").startsWith("OWNER-CONFIRMED") && p.owner && p.owner.status ? `your word, typed ${_ndMT(p.owner.status.ts)}` : readTs ? `read ${_ndMT(readTs)}` : "no read time"}</span></td>
      <td class="nd-l nd-flags">${flagHtml || `<span class="nd-muted">–</span>`}</td>
      <td>${p.starter === true ? "yes" : p.starter === false ? "no" : "–"}</td><td>${_ndNum(p.floor)}</td>
      <td class="nd-muted">–</td><td class="nd-muted">${_ndNum(p.hist_fppg)}</td>
      <td class="nd-acts"><button type="button" class="pk-btn${locked ? " pk-on" : ""}" data-nd="lock" data-id="${_ndEsc(p.id)}" title="${usable ? "In every lineup" : "Confirm him first (or he is out)"}"${usable ? "" : " disabled"}>🔒</button>${s.mode === "showdown" ? `<button type="button" class="pk-btn${cpt ? " pk-on" : ""}" data-nd="captain" data-id="${_ndEsc(p.cpt_id)}" title="${usable ? "Captain of every lineup" : "Confirm him first (or he is out)"}"${usable ? "" : " disabled"}>C</button>` : ""}<button type="button" class="pk-btn${excl ? " pk-on" : ""}" data-nd="exclude" data-id="${_ndEsc(p.id)}" data-cpt="${_ndEsc(p.cpt_id || "")}" title="In no lineup">✕</button></td></tr>`;
    if (_ND.open[p.id]) h += `<tr class="nd-detail"><td colspan="16">${_ndDetail(p)}</td></tr>`;
  }
  h += `</tbody></table>`;
  // a phone shows the first 60 (a nine-game file is 318 players); the filter and the sort reach everyone
  if (rows.length > _ND.shown) h += `<button type="button" class="track-mini" data-nd="more">Show ${Math.min(rows.length - _ND.shown, 120)} more of ${rows.length - _ND.shown}</button>`;
  if (!rows.length) h += `<p class="small nd-muted">No player matches the filter.</p>`;
  return h;
}

function _ndDetail(p) {
  const st = Object.entries(p.stats || {}).map(([k, v]) => `${_ndEsc(k)} ${_ndNum(v)}`).join(" · ");
  const m = p.minutes || {};
  const ex = _ND.exposure[p.id] || { min: "", max: "" };
  return `<div class="nd-breakdown small">
    <div>Availability: <b>${_ndEsc((p.gate || {}).flag || "available")}</b> -- ${_ndEsc((p.gate || {}).reason || "")}${(p.gate || {}).read_ts ? ` (read ${_ndMT(p.gate.read_ts)})` : " (no read time)"}${p.avail === "confirm" ? " · enters a lineup only once you confirm him" : p.avail === "out" ? " · never enters a lineup" : ""}</div>
    <div>${_ndEsc(p.game)} · tip ${_ndMT(p.start_ts)} · DraftKings slots ${_ndEsc((p.slots || []).join("/") || "CPT/UTIL")} · upload id ${_ndEsc(p.id)}${p.cpt_id ? ` (CPT ${_ndEsc(p.cpt_id)})` : ""}</div>
    ${p.projected ? `<div>Minutes ${_ndNum(m.p10)} / ${_ndNum(m.p50)} / ${_ndNum(m.p90)} (p10 / p50 / p90) · fantasy points p10 ${_ndNum(p.p10)}, p25 ${_ndNum(p.floor)}, median ${_ndNum(p.median)}, mean ${_ndNum(p.mean)}, p90 ${_ndNum(p.ceiling)}, p95 ${_ndNum(p.p95)}, sd ${_ndNum(p.sd)}${p.fp_per_min != null ? ` · ${_ndNum(p.fp_per_min, 2)} per minute` : ""}</div>
    ${st ? `<div>Projected box: ${st}</div>` : ""}
    <div>Double-double ${p.dd_prob == null ? "–" : _ndNum(100 * p.dd_prob, 0) + "%"} · triple-double ${p.td_prob == null ? "–" : _ndNum(100 * p.td_prob, 0) + "%"}${p.uncertain ? " · rotation role uncertain" : ""}</div>
    ${(p.flags || []).length ? `<div>Flags: ${p.flags.map(_ndEsc).join(", ")}</div>` : ""}` : `<div>No projection for him: he is shown and never built.</div>`}
    <div>DraftKings' season average ${_ndNum(p.hist_fppg)} (historical; not tonight's projection) · ownership not modelled yet</div>
    ${_ndOwnerControls(p)}
    <div class="nd-ctl">exposure <label class="small">min % <input type="number" min="0" max="100" data-nd="expo" data-side="min" data-id="${_ndEsc(p.id)}" value="${_ndEsc(ex.min)}"/></label>
      <label class="small">max % <input type="number" min="0" max="100" data-nd="expo" data-side="max" data-id="${_ndEsc(p.id)}" value="${_ndEsc(ex.max)}"/></label></div>
  </div>`;
}

// The owner's word on one player: OWNER-CONFIRMED, time-stamped, until his game's tip. A minutes limit is recorded
// and shown NOT YET APPLIED until the projection served is a recalculation that applied that exact limit (the
// server's minutes_caps says which; the redistribution to his teammates is the model's fill, not validated).
function _ndOwnerWord(o) {
  const parts = [o.label || "OWNER-CONFIRMED"];
  if (o.status) parts.push(o.status.kind === "out" ? "out" : "starting");
  if (o.minutes) parts.push(`≤${_ndNum(o.minutes.limit)} min`);
  return parts.join(" ");
}
function _ndOwnerControls(p) {
  if (p.start_ts && Date.now() / 1000 >= p.start_ts) return `<div class="nd-muted">His game has tipped: no more overrides.</div>`;
  const o = p.owner, caps = ((_ND.slate.projections || {}).live || {}).minutes_caps || [];
  const cap = caps.find((c) => c.id === p.id);
  const mv = _ND.ovMin[p.id] != null ? _ND.ovMin[p.id] : (o && o.minutes ? o.minutes.limit : "");
  return `<div class="nd-owner">
    ${o ? `<div><span class="nd-owner-chip">${_ndEsc(_ndOwnerWord(o))}</span> typed ${_ndMT((o.status || o.minutes || {}).ts)}, until the tip (${_ndMT(o.tip_ts)})${o.minutes ? (cap && cap.applied ? " · your minutes limit applied; how the minutes are redistributed is not validated" : " · the minutes limit is NOT YET APPLIED: the projection shown was made without it; the injury watch's next recalculation applies it") : ""}</div>` : ""}
    <div class="nd-ctl">Your word: <button type="button" class="pk-btn${o && o.status && o.status.kind === "starting" ? " pk-on" : ""}" data-nd="ov" data-kind="starting" data-id="${_ndEsc(p.id)}"${_ND.busy ? " disabled" : ""}>Confirmed starting</button>
      <button type="button" class="pk-btn${o && o.status && o.status.kind === "out" ? " pk-on" : ""}" data-nd="ov" data-kind="out" data-id="${_ndEsc(p.id)}"${_ND.busy ? " disabled" : ""}>Confirmed out</button>
      <label class="small">minutes limit <input type="number" min="1" max="48" step="0.5" data-nd="ovmin" data-id="${_ndEsc(p.id)}" value="${_ndEsc(mv)}"/></label>
      <button type="button" class="pk-btn" data-nd="ov" data-kind="minutes" data-id="${_ndEsc(p.id)}"${_ND.busy ? " disabled" : ""}>Set</button>
      ${o ? `<button type="button" class="pk-btn" data-nd="ov" data-kind="clear" data-id="${_ndEsc(p.id)}"${_ND.busy ? " disabled" : ""}>Clear</button>` : ""}</div>
    <div class="nd-muted">Only what you type here is OWNER-CONFIRMED; no automatic source confirms a starter.</div>
  </div>`;
}

// A lineup by hand: every slot empty, each filled from the players the file lets take it, then Check and Export --
// the rules and the upload file need no projection.
const _ND_HAND = `<div class="nd-ctl"><button type="button" class="track-mini" data-nd="blank" title="Fill each slot from the players DraftKings' file lets take it; Check and Export need no projection">Start a lineup by hand</button></div>`;

function _ndLineups() {
  const r = _ND.res || {};
  if (!_ND.lineups.length) return _ND_HAND;
  const s = _ND.slate;
  const byId = {};
  for (const p of s.players || []) { byId[p.id] = { p, cpt: false }; if (p.cpt_id) byId[p.cpt_id] = { p, cpt: true }; }
  // A sum of each player's own quantile is not the lineup's quantile: teammates' big nights rarely coincide (the
  // simulator's shot competition sums to zero), so a "ceiling" sum overstates the lineup's p90 and ignores which
  // players move together (an outside review, 2026-12-03). Ranking by the lineup's own simulated p90 is a new
  // objective and waits for a registered test on real NBA slates; until then the note says what the sum is.
  const qNote = r.objective && r.objective !== "mean" && r.objective !== "value"
    ? `A sum of each player's own ${_ndEsc(r.objective)} figure is not the lineup's own: compare the "Simulated" line under each lineup, which is. ` : "";
  let h = `<h3 class="nd-h3">Lineups</h3><p class="small nd-muted">${r.labels ? _ndEsc(r.labels.objective) + ". " : ""}${qNote}${r.sequential ? _ndEsc(r.labels.portfolio) + ". " : ""}Ownership is not modelled yet; nothing here is an estimate of a contest finish.</p>`;
  h += `<div class="nd-ctl"><button type="button" class="primary" data-nd="export">Export ${_ND.lineups.length} for DraftKings upload</button><span class="small nd-muted">Every lineup is re-checked against the salary file before the file is written.</span></div>`;
  if (r.concentration && r.concentration.entries >= 3) {
    const c = r.concentration;
    h += `<p class="small">Most used: ${c.players.slice(0, 6).map((x) => `${_ndEsc(x.name)} ${x.n}/${c.entries}`).join(" · ")}${c.flags.length ? ` <span class="nd-q">${c.flags.map(_ndEsc).join(" · ")}</span>` : ""}</p>`;
  }
  _ND.lineups.forEach((ids, i) => {
    const lu = (r.lineups || [])[i] || {};
    const ck = _ND.checks[i];
    const built = !!lu.lineup;
    const edited = built && lu.lineup.some((x, k) => x.id !== ids[k]);
    let sal = 0;
    const cells = ids.map((id, k) => {
      const hit = byId[id];
      const slot = (s.rules.slots || [])[k];
      const pickHere = _ND.edit && _ND.edit.i === i && _ND.edit.k === k ? _ndReplaceSelect(slot, ids) : "";
      const editBtn = `<button type="button" class="pk-btn" data-nd="edit" data-i="${i}" data-k="${k}" title="Swap this player">✎</button>`;
      if (!id) return `<tr><td>${_ndEsc(slot)}</td><td class="nd-muted">empty${pickHere}</td><td></td><td></td><td>${editBtn}</td></tr>`;
      if (!hit) return `<tr><td>${_ndEsc(slot)}</td><td class="nd-out">id ${_ndEsc(id)} is not in this file${pickHere}</td><td></td><td></td><td>${editBtn}</td></tr>`;
      const p = hit.p, salary = hit.cpt ? p.cpt_salary : p.salary, mult = hit.cpt ? 1.5 : 1;
      sal += salary || 0;
      const opts = _ND.edit && _ND.edit.i === i && _ND.edit.k === k ? _ndReplaceSelect(slot, ids) : "";
      const pc = _ND.confirmed.includes(p.id);
      const gateHtml = p.avail === "out" ? ` · <span class="nd-out">${_ndEsc((p.gate || {}).flag || "OUT")}</span>`
        : p.avail === "confirm" ? ` · <span class="${pc ? "nd-ok" : "nd-q"}">${_ndEsc((p.gate || {}).flag || "unconfirmed")}</span> <button type="button" class="pk-btn nd-conf${pc ? " pk-on" : ""}" data-nd="confirm" data-id="${_ndEsc(p.id)}" data-cpt="${_ndEsc(p.cpt_id || "")}" title="${_ndEsc((p.gate || {}).reason || "")}">${pc ? "confirmed" : "confirm"}</button>` : "";
      return `<tr><td>${_ndEsc(slot)}</td><td>${_ndEsc(p.name)}<span class="nd-pos">${_ndEsc(p.team)} · ${_ndMT(p.start_ts)}${gateHtml}</span>${opts}</td>
        <td>${_ndMoney(salary)}</td><td>${_ndNum(p.mean == null ? null : p.mean * mult)}</td>
        <td><button type="button" class="pk-btn" data-nd="edit" data-i="${i}" data-k="${k}" title="Swap this player">✎</button></td></tr>`;
    }).join("");
    const sim = lu.simulated && built && !edited ? `<div class="small">Simulated (${Number(lu.simulated.n_worlds).toLocaleString()} worlds): mean ${_ndNum(lu.simulated.mean)}, p10 ${_ndNum(lu.simulated.p10)}, p25 ${_ndNum(lu.simulated.p25)}, median ${_ndNum(lu.simulated.p50)}, p90 ${_ndNum(lu.simulated.p90)}, p95 ${_ndNum(lu.simulated.p95)}</div>` : "";
    const whyHtml = built && !edited && lu.explain ? `<ul class="nd-why small">${lu.explain.map((x) => `<li>${_ndEsc(x)}</li>`).join("")}</ul>` : "";
    const objTxt = lu.objective === "mean" ? "" : ` · ${_ndEsc(lu.objective)} ${_ndNum(lu.objective_value, 2)}`;
    const head = !built ? `by hand` : edited ? `edited by you` : `${lu.proven ? "proven optimal" : "NOT proven optimal (time limit)"}${objTxt}`;
    const check = ck ? (ck.errors && ck.errors.length ? `<p class="nd-msg neg small">${ck.errors.map(_ndEsc).join(" · ")}</p>` : `<p class="small nd-ok">Legal under DraftKings' rules${ck.warnings && ck.warnings.length ? `: ${ck.warnings.map(_ndEsc).join(" · ")}` : ""}.</p>`) : "";
    const sw = _ND.swap[i];
    let swh = "";
    if (sw) {
      if (sw.error) swh = `<p class="small nd-q">Late swap: ${_ndEsc(sw.error)}</p>`;
      else swh = `<div class="small nd-swap">Late swap (${sw.locked.length} locked where they are): ${sw.changes.length ? sw.changes.map((c) => `${_ndEsc(c.slot)} ${_ndEsc(c.out)} → ${_ndEsc(c.in)}`).join(" · ") : "no change improves it"} ${sw.changes.length ? `<button type="button" class="track-mini" data-nd="takeswap" data-i="${i}">Use it</button>` : ""}</div>`;
    }
    h += `<div class="matchup-card nd-lu"><div class="nd-luhead"><b>#${i + 1}</b> ${head} · ${_ndMoney(sal)} · mean ${_ndNum(lu.sum_mean)}
      <button type="button" class="track-mini" data-nd="check" data-i="${i}">Check</button>${s.rules.late_swap ? `<button type="button" class="track-mini" data-nd="swap" data-i="${i}" title="Keep players whose games have started where they are; re-optimize the rest">Late swap</button>` : ""}</div>
      <div class="nd-scroll"><table class="nd-table nd-lutable"><tbody>${cells}</tbody></table></div>${check}${sim}${whyHtml}${swh}</div>`;
  });
  return h + _ND_HAND;
}

// The players who may take slot `slot` (the file's own eligibility), not already in the lineup.
function _ndReplaceSelect(slot, ids) {
  const s = _ND.slate;
  const opts = [];
  const nowS = Date.now() / 1000;
  for (const p of (s.players || []).slice().sort((a, b) => b.salary - a.salary)) {
    // OUT never enters a lineup (nba_availability) -- except a classic player whose game has started: he can only be a
    // LOCKED slot of a lineup already entered, typed in for late swap, which keeps him where he is (a player scratched
    // before his game's tip would otherwise leave the owner unable to enter his own lineup; Fable's review, 2026-12-05)
    const started = s.mode !== "showdown" && p.start_ts != null && p.start_ts <= nowS;
    if (p.avail === "out" && !started) continue;
    const tag = started ? " (game started: locked)" : p.avail === "confirm" && !_ND.confirmed.includes(p.id) ? " (needs your confirm)" : "";
    if (s.mode === "showdown") {
      const id = slot === "CPT" ? p.cpt_id : p.id;
      if (ids.includes(p.id) || ids.includes(p.cpt_id)) continue;
      opts.push(`<option value="${_ndEsc(id)}">${_ndEsc(p.name)} ${_ndMoney(slot === "CPT" ? p.cpt_salary : p.salary)}${tag}</option>`);
    } else {
      if (!(p.slots || []).includes(slot) || ids.includes(p.id)) continue;
      opts.push(`<option value="${_ndEsc(p.id)}">${_ndEsc(p.name)} ${_ndMoney(p.salary)} · ${_ndNum(p.mean)}${tag}</option>`);
    }
  }
  return `<select data-nd="replace" class="nd-replace"><option value="">swap in…</option>${opts.join("")}</select>`;
}
