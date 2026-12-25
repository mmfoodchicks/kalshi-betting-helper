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
// by itself. The TABLE does follow by itself (the owner, 2026-12-22): when the poll's table_sig says a status, a
// projection or his word moved, the file is read again in the background, and the table, the strip of held players and
// the CSV are the new ones (_ndRefresh). The owner's own words on a player ("confirmed starting", "confirmed out", a minutes limit) are typed in
// his breakdown, kept on the server labelled OWNER-CONFIRMED, and expire at his game's tip.
const _ND_POLL_MS = 60000;
const _ND_SOON_MS = 20000;      // the next look while the PC is on a new simulation
const _ND = {
  csv: "", source: "", dg: "", slate: null, slates: null, sort: { key: "salary", dir: -1 },
  filter: { q: "", pos: "", status: "" }, open: {}, res: null, lineups: [], checks: [], edit: null, shown: 60,
  locks: [], excludes: [], captains: [], exposure: {}, confirmed: [], busy: false, msg: "", bad: false, swap: {},
  live: null, builtTs: null, keptTs: null, ovMin: {}, poll: null, sig: null,
  // the lineups he saved on the site (saved_lineups): the list, whether it is unfolded, which saved one a lineup on screen
  // is (by its place), and what its Save button is doing or why it failed
  saved: null, savOpen: false, from: {}, saving: {}, watch: null,
  // the owner's attribution for his next word (where he read it, that source's time in MT "HH:MM", a note) and the
  // club whose players he is confirming at once ({team, ids})
  src: { source: "nba_report", at: "", note: "" }, cfm: null,
  // when DraftKings' words in the file were read (pasted text: only when it was pasted); the change list's start; the table's own last update; the parts of the
  // card that wait to be redrawn because he was typing in them
  csvTs: null, csvUndated: false, sinceTs: null, autoTs: null, refreshing: false, dirty: new Set(), heldAll: false, soon: null,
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
// minutes_model: "" the standard model, "headroom" the owner's switch to the registered, unproven one (nba_dfs_live.ALT).
// ON until he unticks it himself (2026-12-23, "Just turn it on for me"): mm_by "me" marks his own tap, so an "" a device
// kept from before that day is no choice. The server's default, and what the registered tests read, stay the standard model.
let _ndSettings = Object.assign({}, _ND_DEF, { obj_q: "", minutes_model: "headroom", mm_by: "" });

// What every request carries: the file's text, when DraftKings' words in it were read (only a file OLDER than ESPN
// clearing a man gives way to it, nba_dfs.status_record) and the minutes model his switch is on.
function _ndReq(extra) {
  const b = { csv: _ND.csv, csv_ts: _ND.csvTs };
  if (_ND.csvUndated) b.csv_undated = true;
  if (_ndSettings.minutes_model) b.minutes_model = _ndSettings.minutes_model;
  return Object.assign(b, extra || {});
}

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
    if (s && typeof s === "object") for (const k of _ND_SET.concat(["obj_q"], s.mm_by === "me" ? ["minutes_model", "mm_by"] : [])) if (k in s) _ndSettings[k] = String(s[k]);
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
    _ndLoadSlates(el); _ndLoadSaved(el).then(() => _ndAsked(el));
    _ND.poll = setInterval(() => _ndPoll(el), _ND_POLL_MS);
    // a phone that slept, or another app: look at once instead of up to a minute later
    document.addEventListener("visibilitychange", () => { if (!document.hidden) _ndPoll(el); });
  } else { _ndPoll(el); _ndAsked(el); }
}

// ---- the injury watch ---------------------------------------------------------------------------------------------
function _ndSince() { return _ND.builtTs || _ND.sinceTs || (_ND.slate && _ND.slate.read_ts) || null; }

async function _ndPoll(el) {
  if (!_ND.slate || _ND.busy || document.hidden || !el.offsetParent) return;
  if (_ndWatchPast(_ND.watch)) _ndSavedCall().then(() => _ndRedraw(el, ["nd-savbox"]));
  const d = await _ndJSON("/api/nba/dfs/live", _ndReq({ since: _ndSince() })).catch(() => null);
  if (!d || d.error || !_ND.slate || _ND.busy) return;
  _ND.live = d;
  const moved = d.table_sig && d.table_sig !== _ND.slate.table_sig;
  if (!(moved && await _ndRefresh(el))) _ndReadTimes(el, d);
  _ndRedraw(el, ["nd-livebox", "nd-modelbox"]);
  // the PC is on a new simulation: look again soon, so the table has it within seconds of its landing
  if (d.recalc_pending && !_ND.soon) _ND.soon = setTimeout(() => { _ND.soon = null; _ndPoll(el); }, _ND_SOON_MS);
}
// The file read again in the background (nothing on screen says busy). The table, the held players and the CSV follow;
// his settings, locks, confirmations, open rows and lineups stay as they are -- a lineup already built keeps its
// players and the figures it was built on.
async function _ndRefresh(el) {
  if (_ND.refreshing) return false;
  _ND.refreshing = true;
  const sig = _ND.slate.signature, csv = _ND.csv, mm = _ndSettings.minutes_model;
  const d = await _ndJSON("/api/nba/dfs/slate", _ndReq()).catch(() => null);
  _ND.refreshing = false;
  // another file, the switch or a button moved on while the server answered: this is no longer the table's answer
  if (!d || d.error || !_ND.slate || _ND.busy || d.signature !== sig || csv !== _ND.csv || mm !== _ndSettings.minutes_model) return false;
  const was = !!(_ND.slate.projections || {}).available;
  _ND.slate = d; _ND.autoTs = d.read_ts;
  if (was !== !!(d.projections || {}).available) _ND.dirty.add("nd-setbox");      // the Build button came alive, or went
  _ndRedraw(el, ["nd-headbox", "nd-heldbox", "nd-modelbox", "nd-valbox", "nd-pickbox", "nd-pool", "nd-lubox"]);
  return true;
}

// A read that changed nothing still re-confirms every status of its game: only the time beside each one moves.
function _ndReadTimes(el, d) {
  const at = {};
  for (const g of d.games || []) if (g.read_ts && g.ok !== false) at[g.game] = g.read_ts;
  const cells = {};
  for (const c of el.querySelectorAll("[data-rt]")) (cells[c.dataset.rt] = cells[c.dataset.rt] || []).push(c);
  for (const p of _ND.slate.players || []) {
    const g = p.gate || {}, t = at[p.game];
    if (!t || !g.read_ts || t <= g.read_ts || String(g.source || "").startsWith("OWNER-CONFIRMED")) continue;
    g.read_ts = t;
    for (const c of cells[p.id] || []) c.textContent = `read ${_ndMT(t)}`;
  }
}

// ---- redrawing a part of the card -----------------------------------------------------------------------------------
// The parts that follow by themselves, each its own box. A box he is typing in waits for the next look.
const _ND_PARTS = {
  "nd-savbox": () => _ndSavedBox(),
  "nd-headbox": () => _ndHeadBox(), "nd-heldbox": () => _ndHeld(), "nd-modelbox": () => _ndModelBox(),
  "nd-valbox": () => _ndValBox(), "nd-livebox": () => _ndLive(),
  "nd-setbox": () => _ndSettingsForm((_ND.slate.projections || {}).available, _ND.slate),
  "nd-pickbox": () => _ndPicks(_ND.slate), "nd-pool": () => _ndPoolTable(), "nd-lubox": () => _ndLineups(),
};
function _ndRedraw(el, parts) {
  for (const k of parts) _ND.dirty.add(k);
  if (!_ND.slate) return;
  const a = document.activeElement;
  for (const k of [..._ND.dirty]) {
    const box = el.querySelector("." + k);
    if (box && a && box.contains(a) && a.matches("input:not([type=checkbox]), select, textarea")) continue;
    _ND.dirty.delete(k);
    if (box) _ndFill(box, _ND_PARTS[k]());
  }
}
// New HTML in a box, with the folds he had opened (or closed) as he left them.
function _ndFill(box, html) {
  const key = (x) => { const t = x.querySelector("summary"); return t ? t.textContent.replace(/[0-9]+/g, "#").slice(0, 40) : ""; };
  const was = {};
  for (const x of box.querySelectorAll("details")) was[key(x)] = x.open;
  box.innerHTML = html;
  for (const x of box.querySelectorAll("details")) if (key(x) in was) x.open = was[key(x)];
}

async function _ndOverride(el, id, kind) {
  const body = Object.assign(_ndReq({ id, kind }), kind === "clear" || kind === "clear_minutes" ? {} : _ndAttribution());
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

// One word for a club's ticked players (the confirm form): each recorded on his own, with the source and its time.
async function _ndConfirmTeam(el, kind) {
  const c = _ND.cfm;
  if (!c || !c.ids.length) return;
  const body = Object.assign(_ndReq({ ids: c.ids.slice(), kind }), _ndAttribution());
  _ND.busy = true; _ndDraw(el);
  const d = await _ndJSON("/api/nba/dfs/override", body).catch(() => ({ error: "network error" }));
  _ND.busy = false;
  if (d.error) { _ND.msg = d.error; _ND.bad = true; _ndDraw(el); return; }
  const at = body.source_ts ? ` as of ${_ndMT(body.source_ts)}` : "";
  const f = d.five;                        // a whole five: whether it is the one that now counts, and the server's word on it
  _ND.msg = `${c.team}: ${(d.set || []).length} recorded ${kind} (your word; ${_ND_SOURCES[body.source] || "no source"}${at})` +
    (!f ? "" : !_ndSettings.minutes_model ? ". Only the newer minutes model counts a starting five, and it is off"
      : f.used ? ". Your PC redoes the numbers with this five next (it has to be on); the table changes over by itself"
      : f.note ? ` · ${f.note}` : "") +
    ((d.replaced || []).length ? ` · no longer counted as starting: ${d.replaced.join(", ")} (if he is held again and still plays, confirm him as available)` : "") +
    ((d.skipped || []).length ? ` · not recorded: ${d.skipped.map((x) => `${x.name || x.id} (${x.why})`).join("; ")}` : "");
  _ND.bad = !!(d.skipped || []).length;
  _ND.live = d.live || _ND.live; _ND.cfm = null;
  const open = Object.assign({}, _ND.open);
  await _ndReadSlate(el);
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

// Four kinds of status, never blurred (the owner, 2026-12-16: "Clearly distinguish reported availability, absence of an
// injury designation, stale information and owner-confirmed availability"):
//   REPORTED        ESPN's listing names him, with its word ("Questionable · ESPN")
//   NO DESIGNATION  ESPN does not list him -- not a confirmation: muted, amber while his club's report is still due
//   STALE           the read is too old to trust, or has no time (held for confirmation, the gate's own rule)
//   YOUR WORD       what the owner confirmed, with where he read it and when -- the only green
// The owner saw San Antonio's players ticked before the Spurs had filed. Vigil never reads the league's report
// (nba.com's terms); the card links it for him. The gate (who may enter a lineup) is unchanged.
const _ND_NOT_READ = "Vigil does not read the league's injury report (nba.com's terms); every status here is ESPN's listing or your own word, and a player ESPN does not list has no designation -- never confirmed available.";
const _ND_LEGEND = "Status words: Reported (ESPN lists him, with its word) · No designation (ESPN does not list him -- not a confirmation) · Stale (the read is too old to trust) · Your word (what you confirmed, with its source and time).";
const _ND_SOURCES = { nba_report: "NBA official injury report", team: "Team announcement", reporter: "Reporter / news", dk: "DraftKings", other: "Other" };
function _ndTeamRep(team) {
  const reps = (_ND.live && _ND.live.team_reports) || [];
  return reps.find((r) => r.team === team) || null;
}
function _ndCap(w) { w = String(w || ""); return w.charAt(0).toUpperCase() + w.slice(1).toLowerCase(); }
function _ndStatusWord(p, conf) {
  const g = p.gate || {};
  const read = g.read_ts ? ` (read ${_ndMT(g.read_ts)})` : " (no read time)";
  const notRead = (_ND.live && _ND.live.not_read) || _ND_NOT_READ;
  const held = conf ? " · confirmed for this build" : "";
  if (String(g.source || "").startsWith("OWNER-CONFIRMED")) {
    const o = (p.owner && p.owner.status) || {};
    return { kind: "owner", word: `${g.level === "out" ? "Out" : _ndCap(o.kind || "plays")} · your word`,
      cls: g.level === "out" ? "nd-out" : "nd-ok", title: g.source || "your confirmation" };
  }
  // a stricter word from DraftKings' own file sets the level (nba_dfs.status_record) and is named as such
  const by = /DraftKings' file lists/.test(String(g.source || "")) ? "DK file" : "ESPN";
  if (p.avail === "out") return { kind: "reported", word: `${_ndCap(g.flag || "out")} · ${by}`, cls: "nd-out", title: (g.reason || "") + read };
  if (g.stale || (!g.read_ts && g.level !== "unknown")) {
    const w = g.level === "active" || !g.flag ? "No designation" : _ndCap(g.flag);
    return { kind: "stale", word: `${w} · stale${g.read_ts ? ", read " + _ndMT(g.read_ts) : ", no read time"}${held}`,
      cls: conf ? "nd-ok" : "nd-q", title: `${g.reason || ""}${read}. ${notRead}` };
  }
  if (g.level === "unknown") return { kind: "stale", word: `No read${held}`, cls: conf ? "nd-ok" : "nd-q", title: `${g.reason || ""}${read}` };
  if (g.flag) return { kind: "reported", word: `${_ndCap(g.flag)} · ${by}${held}`, cls: p.avail === "confirm" ? (conf ? "nd-ok" : "nd-q") : "", title: (g.reason || "") + read };
  const rep = _ndTeamRep(p.team);
  const why = `${g.reason || "Not listed on ESPN's injury listing"}${read}. ${notRead}`;
  // the watch saw ESPN take him off its list: still no confirmation that he plays, but the time is worth having
  if (g.cleared) return { kind: "none", word: `No designation · off ESPN's list ${_ndMT(g.cleared.ts)}`, cls: "nd-muted", title: rep ? `${rep.text} ${why}` : why };
  if (rep && rep.state === "due_ahead") return { kind: "none", word: `No designation · report due ${_ndMT(rep.due_ts)}`, cls: "nd-q", title: `${rep.text} ${why}` };
  return { kind: "none", word: "No designation", cls: "nd-muted", title: rep ? `${rep.text} ${why}` : why };
}

// What set each flag, from which sources and when (the owner's handoff 1.4: tap a flag and understand it). The words
// are the code's own conditions (nba_dfs_proj._row / _status_flags / _pool_flags, nba_dfs.uncertain_rotation).
function _ndFlagWhy(f, p) {
  const g = p.gate || {}, s = _ND.slate || {};
  const espn = `ESPN's listing${g.read_ts ? ` (read ${_ndMT(g.read_ts)})` : " (no read time)"}`;
  const file = `DraftKings' file (read ${_ndMT(_ND.csvTs || s.read_ts)})`;
  const newer = _ND.csvTs && g.read_ts > _ND.csvTs ? ` ESPN's read is NEWER than the file: ${_ND.dg ? "tap ↻ Reload beside the slate" : "load a fresh file"} to get DraftKings' latest word.` : "";
  const five = p.starting_five || {};
  const his = five.by === "you";          // whose five the simulation on the page was played with, not whose stands now
  const why = {
    out: `${espn} says he will not play. He never enters a new lineup.`,
    doubtful: `${espn} lists him doubtful. He enters a lineup only once you confirm him.`,
    questionable: `${espn} lists him questionable (or day-to-day). He enters a lineup only once you confirm him.`,
    probable: `${espn} lists him probable. He may enter lineups; the flag stays.`,
    status_unknown: `No read of ESPN's listing covers his game, or ESPN used a word Vigil does not know. Held for your confirmation.`,
    status_stale: `${espn} is older than its limit (an hour; 10 minutes from 30 minutes before his tip). Held until a fresh read or your confirmation.`,
    status_no_read_time: "His status carries no read time, so its age is unknown. Held for your confirmation.",
    gate_confirm: "He enters a lineup only after you confirm him (doubtful, questionable, unknown or stale status).",
    gate_blocked: "OUT: he never enters a new lineup.",
    pool_more_severe: /DraftKings' file lists/.test(String(g.source || ""))
      ? `${file} says "${p.status || "?"}", which is stricter than ESPN's listing, and the stricter word stands. Only ESPN seen taking him off its list after the file was read, or your own word, outranks a Questionable; nothing outranks an Out.${newer}`
      : g.cleared && g.cleared.over
        ? `${file} still says "${g.cleared.over}", but the injury watch saw ESPN take him off its list at ${_ndMT(g.cleared.ts)}, after that file was read: he is not held.`
        : `${file} says "${p.status || "?"}" and ESPN's listing does not. Your own word on him outranks the file.`,
    after_lock: "His game had started when this projection was made: it is NOT a pre-game prediction.",
    // nba_prelock: a started player's row is the one kept before his tip, never a later simulation
    frozen_at_lock: `Frozen at lock ${_ndMT((p.frozen || {}).staged_ts)}: his game has started, so this is the projection kept before his tip (made ${_ndMT((p.frozen || {}).source_ts)}${(p.frozen || {}).minutes_cap != null ? `, your ${(p.frozen || {}).minutes_cap}-minute limit applied` : ""}). Nothing made after the tip replaces it.`,
    pre_lock_not_frozen: "His game has started and no row was frozen for him, but the projection shown was itself made before his tip.",
    standard_minutes: "His game has started, and only the standard minutes model's projection is kept at the tip: this row is that one, not the newer model's.",
    thin_history: "Fewer than 10 games of history behind his rates: wider uncertainty.",
    new_team: "Traded: most of his history is with another club.",
    returning: "He missed 3 or more of his team's recent games: his minutes on return are uncertain.",
    dnp_risk: "The model gives him under 80% to play at all.",
    low_minutes: "Projected under 10 minutes on average.",
    board_build_differs: "This build's inputs, re-derived here, differ from the published projection board's beyond the tolerance.",
    minutes_fill_far: "His team's minutes had to be scaled far from normal to reach 240 (a short-handed or crowded roster). Measured on 2024-25, that over-deals the top men's minutes when short-handed and under-deals when crowded.",
    rung6_rederived: "The teammates-out adjustment was re-derived for tonight's absences rather than read from the board.",
    teammate_questionable: "A teammate in tonight's file is questionable or doubtful. If he sits, this player's minutes and role change; the mean assumes the listed statuses.",
    confirmed_starter_not_modelled: "DraftKings marks him starting, and this simulation did not use that: its starter figure is its own. The newer minutes model uses a club's five once DraftKings has marked all five of them.",
    // nba_dfs_proj._row: only the two cases that are news, on a simulation that knew his club's five
    spot_start: `${his ? "You ticked him as one of" : "DraftKings marks him in"} tonight's starting five, and he usually comes off the bench. He is taken as sure to play and his projected minutes were moved from ${_ndNum(five.minutes_before)} to ${_ndNum(five.minutes_after)} before the team's 240 were dealt. On 2023-24 games such men scored 5.3 points over this model's old projection and 1.5 over this one.`,
    left_out_of_five: `${his ? "You ticked" : "DraftKings has marked"} his club's starting five and he is not in it, though he usually starts. His projected minutes were moved from ${_ndNum(five.minutes_before)} to ${_ndNum(five.minutes_after)} before the team's 240 were dealt.`,
    not_projected: "No projection for him: shown, never built.",
    "role?": "His rotation role is uncertain (a chance he does not play, low minutes, or returning from absence): see his other flags.",
  };
  return why[f] || "No explanation recorded for this flag yet.";
}
// "yes" / "no" / "", or "yes (you)": the five he ticked for the club where it is the one in force (the server's
// `starting_by`), else DraftKings' mark in the file loaded now; where that file says nothing, the note of the simulation
// shown, which knew his club's five from a newer file (a saved lineup's automatic check reads one between his visits).
function _ndStarter(p) {
  if (p.starting === true) return p.starting_by === "you" ? "yes (you)" : "yes";
  if (p.starting === false) return "no";
  const f = p.starting_five;
  if (f) return f.starting ? "yes" : "no";
  if (p.starter === true || p.starter === "confirmed") return "yes";
  if (p.starter === false || p.starter === "bench") return "no";
  return "";
}
// The minutes box's line on tonight's starting fives: whose five the simulation SERVED knew (minutes_model.five, kept
// in that simulation's own file), and why another club's was not used. Nothing for a simulation from before this.
function _ndFiveLine(mm) {
  const f = mm && mm.five;
  if (!f) return "";
  const clubs = Object.keys(f).sort(), on = clubs.filter((t) => f[t].applied);
  const none = clubs.filter((t) => !f[t].applied && /no starting five/.test(f[t].why || ""));
  const odd = clubs.filter((t) => !f[t].applied && !none.includes(t));
  const mine = (t) => t + (f[t].by === "you" ? " (your ticks)" : "");
  const parts = [on.length ? `used for ${_ndEsc(on.map(mine).join(", "))} (${on.length} of ${clubs.length} clubs)` : `used for no club`];
  if (none.length) parts.push(`${none.length} club${none.length > 1 ? "s" : ""} had no five marked in the file this ran on`);
  if (odd.length) parts.push(`not used: ${_ndEsc(odd.map((t) => `${t} (${f[t].why || "no reason given"})`).join("; "))}`);
  return `<p class="nd-q">Starting fives: ${parts.join("; ")}. DraftKings marks a club's five before its game (how long before is not measured yet); ↻ Reload near a tip reads them, and a saved lineup's automatic check does too. If it is slow, tick a club's five yourself: League injury reports, Confirm a club, "Ticked: the starting five".</p>`;
}
// What the server says about the fives he ticked (nba_dfs_live.fives_said): whose five each club goes by, and a count
// that is not five. Shown whether or not the simulation that reads them has landed.
function _ndFiveNotes() {
  const notes = (_ND.live && _ND.live.fives) || [];
  return notes.length ? `<ul class="nd-fives nd-q">${notes.map((x) => `<li>${_ndEsc(x)}</li>`).join("")}</ul>` : "";
}
function _ndFlagList(p) {
  const flags = (p.uncertain ? ["role?"] : []).concat((p.flags || []).map(String));
  if (!flags.length) return "";
  return `<div>Flags:<ul class="nd-flagwhy">${flags.map((f) => `<li><b>${_ndEsc(f)}</b>: ${_ndEsc(_ndFlagWhy(f, p))}</li>`).join("")}</ul></div>`;
}

// Every clock behind the card's figures, apart (the owner's handoff 1.6): a fresh injury read does not make the
// simulation fresh. The warning fires when the watch saw a status change after the simulation the card shows.
function _ndFresh(v) {
  const s = _ND.slate || {};
  const pm = ((s.projections || {}).meta) || {};
  const st = pm.store || {};
  // the simulation behind the figures shown: the injury watch's recalculation when one was applied (nba_dfs stamps
  // live_recalc_ts on the projections it serves), else the stored night's build, else the projection call's own
  const simTs = pm.live_recalc_ts || st.built_ts || pm.built_ts || null;
  const reads = ((v && v.games) || []).map((g) => g.read_ts).filter(Boolean);
  const stat = ((v && v.changes) || []).filter((c) => c.kind === "status" && c.ts);
  const lastCh = stat.length ? stat.reduce((a, c) => (c.ts > a.ts ? c : a)) : null;
  const rows = [
    ["Salary pool read (DraftKings' own words)", _ND.csvTs || s.read_ts],
    ["This table", s.read_ts, _ND.autoTs ? "updated by itself" : null],
    ["Injury listing read (newest game)", reads.length ? Math.max(...reads) : null],
    ["Last status change the watch saw", lastCh ? lastCh.ts : null],
    ["Rotation inputs (games through)", pm.data_ts || null, pm.data_through ? `games through ${pm.data_through}` : null],
    ["Simulation the card shows", simTs, ((s.projections || {}).minutes_model || {}).served === "headroom" ? "the newer minutes model, unproven" : null],
    ["Projection board published", (pm.board || {}).projection_ts || null],
    ["Your lineups built", _ND.builtTs || null],
  ];
  let h = `<details class="nd-fresh small"><summary>Freshness: each clock apart</summary><ul>${rows.map(([k, ts, extra]) =>
    `<li>${_ndEsc(k)}: ${ts ? _ndMT(ts) : "–"}${extra ? ` (${_ndEsc(extra)})` : ""}</li>`).join("")}</ul></details>`;
  if (lastCh && simTs && lastCh.ts > simTs) {
    h = `<p class="small nd-warn">The projections predate injury news: ${_ndEsc(lastCh.name || "a player")} ${_ndEsc(lastCh.from || "")} → ${_ndEsc(lastCh.to || "")} at ${_ndMT(lastCh.ts)}, after the simulation the card shows (${_ndMT(simTs)}).</p>` + h;
  }
  if (_ND.builtTs && simTs && _ND.builtTs < simTs) {
    h = `<p class="small nd-warn">Your lineups were built ${_ndMT(_ND.builtTs)}, before the projections the card now shows (${_ndMT(simTs)}).</p>` + h;
  }
  return h;
}

// The players waiting for his word, best value first (Astra's idea, the owner's yes, 2026-12-22): on 2026-12-21 the
// slate's best value sat held as Questionable -- ESPN had not caught up with the news -- and nothing on the card said
// so. One tap confirms a man for the next build; it is the same Confirm as on his row. Reads that are only OLD are
// counted, not listed: they clear by themselves with the next read.
const _ND_HELD_N = 6;
function _ndHeld() {
  const s = _ND.slate;
  if (!s) return "";
  const nowS = Date.now() / 1000;
  const held = (s.players || []).filter((p) => p.avail === "confirm" && p.mean != null && !(p.start_ts && p.start_ts <= nowS));
  if (!held.length) return "";
  const named = held.filter((p) => _ndStatusWord(p, false).kind === "reported").sort((a, b) => (b.value_per_k || 0) - (a.value_per_k || 0));
  const old = held.length - named.length;
  const rows = (_ND.heldAll ? named : named.slice(0, _ND_HELD_N)).map((p) => {
    const conf = _ND.confirmed.includes(p.id);
    return `<li><span><b>${_ndEsc(p.name)}</b> ${_ndEsc(p.team)} · ${_ndMoney(p.salary)} · <b>${_ndNum(p.mean)}</b> pts · ${_ndNum(p.value_per_k, 2)} per $1K
      <span class="nd-pos"><span class="nd-q">${_ndEsc(_ndStatusWord(p, false).word)}</span>${(p.gate || {}).read_ts ? `, <span data-rt="${_ndEsc(p.id)}">read ${_ndMT(p.gate.read_ts)}</span>` : ""} · tips ${_ndMT(p.start_ts)}</span></span>
      <button type="button" class="pk-btn nd-conf${conf ? " pk-on" : ""}" data-nd="confirm" data-id="${_ndEsc(p.id)}" data-cpt="${_ndEsc(p.cpt_id || "")}" title="${_ndEsc((p.gate || {}).reason || "")}">${conf ? "Confirmed ✓" : "Confirm"}</button></li>`;
  }).join("");
  const more = named.length > _ND_HELD_N ? `<button type="button" class="track-mini" data-nd="heldall">${_ND.heldAll ? "Show fewer" : `Show all ${named.length}`}</button>` : "";
  return `<div class="nd-held small"><b>Waiting for your word${named.length ? ` (${named.length})` : ""}</b>
    ${named.length ? `<ul>${rows}</ul>${more}<p class="nd-muted">Vigil keeps a held player out of every lineup until you confirm him. ESPN can be slow to clear someone: if you have seen that he plays, tap Confirm, then Build.</p>` : ""}
    ${old ? `<p class="nd-muted">${old} more ${old === 1 ? "is" : "are"} held only because the last read of ${old === 1 ? "his" : "their"} status is missing or too old; the next good read clears that by itself.</p>` : ""}</div>`;
}

// The owner's switch to the registered alternative minutes model (nba_dfs_live.ALT). Every sentence about its accuracy
// is the committed report's (research/reports/nba_dfs_proj.md, "The 240 fill").
function _ndModelBox() {
  const on = !!_ndSettings.minutes_model, s = _ND.slate || {};
  const mm = (s.projections || {}).minutes_model || {}, alt = (_ND.live && _ND.live.alt) || s.alt || {};
  const why = alt.pending && alt.why ? alt.why : "";
  const st = !on ? "" : mm.served === "headroom"
    ? `<p class="nd-q">On: this table and your next build use it (simulated ${_ndMT(mm.ts)}).${why ? ` A newer run is on its way: ${_ndEsc(why)}.` : ""}</p>${_ndFiveLine(mm)}`
    : `<p class="nd-warn">Not ready yet, so the table still shows the standard minutes: ${_ndEsc(why || mm.why || "its simulation has not landed")}. It changes over by itself.</p>`;
  return `<div class="nd-model small"><label><input type="checkbox" data-nd="mm"${on ? " checked" : ""}${_ND.busy ? " disabled" : ""}/> 🧪 Use Vigil's newer minutes model <b>(unproven)</b></label>${st}${on ? _ndFiveNotes() : ""}
    <details class="nd-help"><summary>What this changes</summary><p>When a team is short-handed, the standard model stretches every healthy player's minutes by the same share, so its stars come out too high: about 12 minutes too many on the most depleted teams. On a crowded team it squeezes them too low. The newer model gives the extra minutes mostly to the bench, and takes spare ones mostly from it. On last season's games it missed by 4.9 minutes a player on average, against 5.2.</p>
    <p>It also uses tonight's starters once DraftKings has marked all five of a club, or you have ticked them yourself (the newer of the two counts): a starter is taken as sure to play, a bench man who starts gets closer to starter minutes, and a regular left out loses some. That rule passed its one test, on 2023-24 games: on this minutes model, bench men who started were missed by 5.3 points before and 1.5 after. How long before a tip DraftKings marks the five has not been measured yet.</p>
    <p>Its one fair test covers this season's games from December 3 to January 31 and is read on February 3. Until then it is unproven. It is on because you asked for it on December 23; untick it for the standard model. Neither choice touches that test. Your PC runs it after the standard simulation and any injury update, so give it a couple of minutes.</p></details></div>`;
}

// The league's report, for the owner to read himself (Vigil never fetches it), and the club-at-a-time confirmation:
// after reading a club's report he ticks its players and records them in one step, with the source and its time.
function _ndOfficialLink(v) {
  const u = (v && v.official_url) || "https://www.nba.com/players/injury-report";
  return `<a class="nd-official" href="${_ndEsc(u)}" target="_blank" rel="noopener noreferrer">Open the NBA's official injury report ↗</a>`;
}
function _ndSrcForm() {
  const srcs = (_ND.live && _ND.live.sources) ? Object.keys(_ND.live.sources) : Object.keys(_ND_SOURCES);
  return `<span class="nd-src small">source <select data-nd="srcsel">${srcs.map((k) => `<option value="${_ndEsc(k)}"${_ND.src.source === k ? " selected" : ""}>${_ndEsc(_ND_SOURCES[k] || k)}</option>`).join("")}</select>
    <label>as of <input type="time" data-nd="srcat" value="${_ndEsc(_ND.src.at)}" title="the source's own time, Mountain time; empty = now"/></label>
    <label>note <input type="text" maxlength="120" data-nd="srcnote" value="${_ndEsc(_ND.src.note)}" placeholder="optional"/></label></span>`;
}
// "HH:MM" in Mountain time -> epoch, today in MT (yesterday when that is still ahead: a report filed last evening).
function _ndSrcTs(hhmm, nowMs) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(String(hhmm || "").trim());
  if (!m || Number(m[1]) > 23 || Number(m[2]) > 59) return null;
  nowMs = nowMs == null ? Date.now() : nowMs;
  const wall = new Date(new Date(nowMs).toLocaleString("en-US", { timeZone: "America/Denver" }));
  const offset = nowMs - wall.getTime();
  const at = new Date(wall.getTime());
  at.setHours(Number(m[1]), Number(m[2]), 0, 0);
  let ms = at.getTime() + offset;
  if (ms > nowMs + 120000) ms -= 86400000;
  return Math.round(ms / 1000);
}
function _ndAttribution() {
  const b = { source: _ND.src.source || null, note: _ND.src.note || null };
  const ts = _ndSrcTs(_ND.src.at);
  if (ts != null) b.source_ts = ts;
  return b;
}
function _ndCfmForm() {
  const c = _ND.cfm, s = _ND.slate;
  if (!c || !s) return "";
  const players = (s.players || []).filter((p) => p.team === c.team && !(p.start_ts && Date.now() / 1000 >= p.start_ts));
  const rows = players.map((p) => {
    const sw = _ndStatusWord(p, false);
    const espnOut = p.avail === "out" && sw.kind === "reported";
    return `<li><label><input type="checkbox" data-nd="cfmtog" data-id="${_ndEsc(p.id)}"${c.ids.includes(p.id) ? " checked" : ""}${espnOut ? " disabled" : ""}/>
      ${_ndEsc(p.name)}</label> <span class="${sw.cls}">${_ndEsc(sw.word)}</span>${espnOut ? ' <span class="nd-muted">(ESPN lists him out: an OUT is never overridden)</span>' : ""}</li>`;
  }).join("");
  return `<div class="nd-cfm"><b>Confirm ${_ndEsc(c.team)}</b> -- read its report first (${_ndOfficialLink(_ND.live)}), then tick who it says plays.
    <ul>${rows || "<li>No player of this club left before his tip.</li>"}</ul>
    <div class="nd-ctl">${_ndSrcForm()}</div>
    <div class="nd-ctl"><span class="small">${c.ids.length} ticked</span>
      <button type="button" class="pk-btn" data-nd="cfmgo" data-kind="available"${_ND.busy || !c.ids.length ? " disabled" : ""}>Ticked: available</button>
      <button type="button" class="pk-btn" data-nd="cfmgo" data-kind="starting"${_ND.busy || c.ids.length !== 5 ? " disabled" : ""} title="the club's five starters, as the source names them">Ticked: the starting five</button>
      <button type="button" class="pk-btn" data-nd="cfmgo" data-kind="out"${_ND.busy || !c.ids.length ? " disabled" : ""}>Ticked: out</button>
      <button type="button" class="pk-btn" data-nd="cfmnone">Untick all</button>
      <button type="button" class="pk-btn" data-nd="cfmcancel">Close</button></div>
    <p class="nd-muted">Recorded as YOUR word (OWNER-CONFIRMED) with the source and its time, until each game's tip. "Available" lets a doubtful or questionable man in; it never lifts an OUT. "The starting five" takes exactly five: they are in play, and the newer minutes model takes them as the club's starters until DraftKings marks a different five. Ticking a new five replaces the old one.</p></div>`;
}
function _ndTeamReports(v) {
  const reps = (v && v.team_reports) || [];
  const head = `<p class="small">${_ndOfficialLink(v)} <span class="nd-muted">${_ndEsc(_ND_LEGEND)}</span></p>`;
  if (!reps.length) return head + _ndCfmForm();
  const due = reps.filter((r) => r.state === "due_ahead");
  const teams = new Set(((_ND.slate || {}).players || []).map((p) => p.team));
  return head + `<details class="nd-fresh small"${due.length || _ND.cfm ? " open" : ""}><summary>League injury reports: ${due.length ? `${due.length} team${due.length === 1 ? "" : "s"} still due` : "when each was due"}</summary>
    <ul>${reps.map((r) => `<li class="${r.state === "due_ahead" ? "nd-q" : ""}">${_ndEsc(r.text)}${teams.has(r.team) ? ` <button type="button" class="track-mini" data-nd="cfmteam" data-team="${_ndEsc(r.team)}">Confirm ${_ndEsc(r.team)}…</button>` : ""}</li>`).join("")}</ul>
    ${_ndCfmForm()}
    <p class="nd-muted">${_ndEsc(v.report_rule || "")} ${_ndEsc(v.not_read || _ND_NOT_READ)}</p></details>`;
}

function _ndLive() {
  const v = _ND.live;
  if (!v) return _ND.slate ? _ndFresh(null) : "";
  const games = (v.games || []).map((g) => `${_ndEsc(g.game)} ${_ndMT(g.tip_ts)}: ${g.tipped ? "tipped" : g.in_window
    ? (g.read_ts ? `ESPN read ${_ndMT(g.read_ts)}${g.ok === false ? " (the last read failed)" : ""}` : "first read due")
    : `watch opens ${_ndMT(g.window_open_ts)}`}`).join(" · ");
  const pm = (_ND.slate && _ND.slate.projections && _ND.slate.projections.meta) || {};
  const newer = v.recalc_ts && (!pm.live_recalc_ts || v.recalc_ts > pm.live_recalc_ts);
  const ch = (v.changes || []).slice().reverse();
  let h = `<div class="small nd-head">Injury watch: ESPN's listing every ${Math.round((v.every_s || 300) / 60)} min from ${Math.round((v.window_s || 5400) / 60)} min before each tip${v.recalc_ts ? ` · projections recalculated ${_ndMT(v.recalc_ts)}` : ""}</div>`;
  if (games) h += `<p class="small nd-muted">${games}</p>`;
  h += _ndTeamReports(v) + _ndFresh(v);
  if (v.recalc_pending && v.alt) {
    // the second minutes model (his switch): say what the table shows meanwhile and that he can build on it -- the
    // standard wording ("since –", "retried every minute") read as something broken, minutes before a lock (2026-12-25)
    const mm = ((_ND.slate || {}).projections || {}).minutes_model || {}, p = v.recalc_pending;
    h += `<p class="small nd-warn">Newer minutes model: the latest numbers are not here yet${p.since ? ` (asked for ${_ndMT(p.since)}${Number(v.alt.tries) > 1 ? `, started over ${Number(v.alt.tries) - 1}× by new injury or starter news` : ""})` : ""}: ${_ndEsc(p.why || "")}. <b>You can build now</b>: the table shows ${mm.served === "headroom" ? `this model's last finished numbers, from ${_ndMT(mm.ts)}` : "the standard model's numbers"}, and changes by itself when the new ones land.</p>`;
  } else if (v.recalc_pending) {
    // a recalculation the watch owes (refused while the server was busy, failed, or not saved): it is asked again
    // every pass until it lands or the games tip -- until then the projections below are the older ones
    h += `<p class="small nd-warn">Recalculation pending since ${_ndMT(v.recalc_pending.since)} (${_ndEsc(v.recalc_pending.why || "")}): the projections below predate the newest injury read; it is retried every minute until it lands or the games tip.</p>`;
  }
  if (ch.length || newer) {
    h += `<div class="nd-changes small"><b>${ch.length ? `${v.n_changes} change${v.n_changes === 1 ? "" : "s"} since ${_ND.builtTs ? "your last build" : "you loaded this slate"}` : "New projections"}</b>${newer ? " · the card's projections are older than the newest recalculation" : ""}
      <ul>${ch.slice(0, 12).map((c) => `<li>${_ndChangeLine(c)}</li>`).join("")}</ul>${ch.length > 12 ? `<p class="nd-muted">and ${ch.length - 12} more</p>` : ""}
      <button type="button" class="primary" data-nd="rebuild"${_ND.busy ? " disabled" : ""}>Rebuild with the newest projections</button>
      <span class="nd-muted">The table follows by itself. No lineup is rebuilt, entered or changed until you tap it.</span></div>`;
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
  _ND.csvTs = (d.fetched_ts || Date.now() / 1000) - (d.age_s || 0);      // a copy the PC relayed is as old as its read
  _ND.csvUndated = false;
  _ND.source = `DraftKings draft group ${dg}` + (d.source === "pc-relay" ? " (relayed by your PC)" : "");
  _ND.sinceTs = null;
  await _ndReadSlate(el);
}

async function _ndReadSlate(el, extra) {
  _ND.busy = true; _ND.msg = "Reading the salary file…"; _ND.bad = false; _ndDraw(el);
  const d = await _ndJSON("/api/nba/dfs/slate", _ndReq(extra)).catch(() => ({ error: "network error" }));
  _ND.busy = false;
  if (d.error) { _ND.slate = null; _ND.msg = d.error; _ND.bad = true; _ndDraw(el); return; }
  // against the last slate READ, not the one on screen: a failed read clears that, and the old slate's lineups, locks
  // and confirmations stood on the next one ("id ... is not in this file")
  if (_ND.sig && _ND.sig !== d.signature) {
    _ND.sinceTs = null; _ND.heldAll = false;
    _ND.res = null; _ND.lineups = []; _ND.checks = []; _ND.locks = []; _ND.excludes = []; _ND.captains = []; _ND.exposure = {};
    _ND.confirmed = []; _ND.builtTs = null; _ND.live = null; _ND.cmp = null; _ND.prevExpo = null; _ND.keptTs = null; _ND.swap = {};
    _ND.from = {}; _ND.saving = {};
  }
  _ND.slate = d; _ND.sig = d.signature; _ND.msg = ""; _ND.open = {}; _ND.shown = 60; _ND.autoTs = null;
  if (!_ND.sinceTs) _ND.sinceTs = d.read_ts;
  _ndRestoreLineups();
  _ndDraw(el);
  _ndPoll(el);
}

// The switch between the two minutes models: the table answers on the other one at once when its simulation is on the
// server; else it keeps the standard figures, says so, and changes over by itself when the PC's lands (_ndPoll).
async function _ndMinutes(el, on) {
  _ndSettings.minutes_model = on ? "headroom" : ""; _ndSettings.mm_by = "me"; _ndSaveSettings();
  if (!_ND.slate) return;
  const open = Object.assign({}, _ND.open), shown = _ND.shown;
  await _ndReadSlate(el, on ? {} : { minutes_switch: "off" });
  _ND.open = open; _ND.shown = shown; _ndDraw(el);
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
  const d = await _ndJSON("/api/nba/dfs/build", _ndReq({ settings: _ndSettingsBody() })).catch(() => ({ error: "network error" }));
  _ND.busy = false;
  if (d.error) { _ND.msg = d.error; _ND.bad = true; _ndDraw(el); return; }
  // the last build's exposures, so the portfolio panel can say what changed between two runs (5.5)
  if (_ND.res && _ND.res.concentration) _ND.prevExpo = { n: _ND.res.concentration.entries, players: Object.fromEntries((_ND.res.concentration.players || []).map((x) => [x.name, x.n])) };
  _ND.res = d;
  _ND.builtTs = Date.now() / 1000;
  _ND.lineups = (d.export_ids || []).map((x) => x.slice());
  _ND.checks = (d.lineups || []).map(() => null);
  _ND.edit = null; _ND.swap = {}; _ND.keptTs = null; _ND.from = {}; _ND.saving = {};
  _ND.msg = (d.refused && d.refused.length) ? d.refused.join(" · ") : ""; _ND.bad = !!(d.refused && d.refused.length);
  _ndDraw(el);
}

// Re-checks one lineup against the file (after an edit) -- the server's answer is final.
async function _ndCheck(el, i) {
  const d = await _ndJSON("/api/nba/dfs/validate", _ndReq({ lineups: [_ND.lineups[i]], confirmed: _ND.confirmed.slice() }))
    .catch(() => ({ error: "network error" }));
  _ND.checks[i] = d.error && !d.results ? { errors: [d.error], warnings: [] } : (d.results || [{}])[0];
  _ndDraw(el);
}

// The owner, 2026-12-19: every projected player as a CSV to hand on (a phone's copy could not hold 362 rows). The
// table's own figures for EVERY player on the slate (not the filter's 60); nothing fetched or computed anew.
function _ndCsvCell(v) { const s = v == null ? "" : String(v); return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; }
// The table is brought up to date first (the minute poll's own look), so the file never carries an older status.
async function _ndPoolCsvNow(el) { await _ndPoll(el); _ndPoolCsv(); }
// "2026-12-21 16:36 MT": sorts, and no comma
function _ndStamp(ts) { return ts ? new Date(ts * 1000).toLocaleString("sv-SE", { timeZone: "America/Denver" }).slice(0, 16) + " MT" : ""; }
function _ndPoolCsv() {
  const s = _ND.slate;
  if (!s || !(s.players || []).length) return;
  const f = (v, d) => v == null || !isFinite(v) ? "" : Number(v).toFixed(d == null ? 2 : d);
  const head = ["name", "dk_id", "positions", "team", "opp", "salary", "cpt_salary", "mean", "median", "p25", "p90",
    "minutes", "pts_per_1k", "status", "starter", "flags", "dk_avg", "dk_status", "status_read", "simulated",
    "minutes_model"];
  // how old each figure is, and whose word each status was (2026-12-21: the file could not say why a man was held)
  const pm = (s.projections || {}).meta || {}, simTs = pm.live_recalc_ts || (pm.store || {}).built_ts || pm.built_ts;
  const newer = ((s.projections || {}).minutes_model || {}).served === "headroom";
  const rows = (s.players || []).slice().sort((a, b) => (b.mean == null ? -1e9 : b.mean) - (a.mean == null ? -1e9 : a.mean));
  const lines = [head.join(",")].concat(rows.map((p) => [p.name, p.id, (p.positions || []).join("/"), p.team, p.opp,
    p.salary, p.cpt_salary || "", f(p.mean), f(p.median), f(p.floor), f(p.ceiling), f(p.minutes ? p.minutes.mean : null, 1),
    f(p.value_per_k), _ndStatusWord(p, _ND.confirmed.includes(p.id)).word,
    _ndStarter(p), (p.uncertain ? ["role?"] : []).concat((p.flags || []).map(String)).join(" "),
    f(p.hist_fppg), p.status || "", _ndStamp((p.gate || {}).read_ts), p.mean == null ? "" : _ndStamp((p.frozen || {}).source_ts || simTs),
    p.mean == null ? "" : newer && !(p.flags || []).includes("standard_minutes") ? "newer (unproven)" : "standard"].map(_ndCsvCell).join(",")));
  const blob = new Blob([lines.join("\n") + "\n"], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `Vigil_NBA_projections_${new Intl.DateTimeFormat("en-CA", { timeZone: "America/Denver" }).format(new Date())}.csv`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

async function _ndExport(el) {
  if (!_ND.lineups.length) return;
  const body = _ndReq({ lineups: _ND.lineups, confirmed: _ND.confirmed.slice() });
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

async function _ndLateSwap(el, i, settings) {
  const ask = { busy: true }, table = _ND.slate.read_ts;
  const changed_ts = Math.max((_ndSavedOf(i) || {}).changed_ts || 0, (_ND.took || {})[JSON.stringify(_ND.lineups[i])] || 0) || null;
  _ND.swap[i] = ask; _ndDraw(el);          // the press answers at once, beside the button
  const d = await _ndJSON("/api/nba/dfs/lateswap", _ndReq({ lineup: _ND.lineups[i], settings: settings || _ndSettingsBody(), changed_ts }))
    .catch(() => ({ error: "network error" }));
  const at = Object.keys(_ND.swap).find((k) => _ND.swap[k] === ask);         // its number moves when one above it is removed
  if (at === undefined) return;            // a new build, his own edit or a second press while the server worked
  _ND.swap[at] = Object.assign(d, { table });
  _ndDraw(el);
}
// The server's answer is slot by slot, and the players who stay move too (the later games go to UTIL, G and F): on 1,653
// swaps of made-up slates two lists in three held more slots than players changed. So who leaves and who comes in is
// said first; the slots follow, because each one is what he sets on DraftKings.
function _ndMoves(rows, same) {
  const ins = new Set(rows.map((c) => c.in)), outs = new Set(rows.map((c) => c.out));
  const slots = rows.map((c) => `${_ndEsc(c.slot)} ${_ndEsc(c.out)} → <b>${_ndEsc(c.in)}</b>`).join(" · ");
  const leave = rows.filter((c) => !ins.has(c.out)).map((c) => _ndEsc(c.out));
  const come = rows.filter((c) => !outs.has(c.in)).map((c) => _ndEsc(c.in));
  if (leave.length === rows.length) return slots;
  return leave.length ? `<b>${leave.join(", ")}</b> out, <b>${come.join(", ")}</b> in. Slot by slot: ${slots}`
    : `${same || "the same players in other slots, the later games in UTIL, G and F"}: ${slots}`;
}
// What Late swap found, right under its button: until 2026-12-22 it stood below the players, the simulated line and the
// notes, and the owner tapped it on a fresh build, saw nothing move and took it for broken. Before a game of the
// lineup has started nothing is locked, so it says it does Build's job; a change he takes is only Vigil's copy. An
// answer the table has moved past (an Out, a new simulation) stays, and says to ask again.
function _ndSwapBox(i) {
  const sw = _ND.swap[i], ids = _ND.lineups[i] || [];
  if (!sw) return "";
  const box = (cls, t) => `<div class="small nd-swap ${cls}" role="status">${t}</div>`;
  if (sw.busy) return box("nd-muted", "Late swap: looking at the games that have not started…");
  if (sw.error) return box("nd-q", `Late swap: ${_ndEsc(sw.error)}`);
  const rows = sw.done || sw.changes || [], list = rows.length ? _ndMoves(rows) : "", now = (_ND.slate || {}).read_ts;
  const since = sw.table && now > sw.table ? ` <b class="nd-q">The table was updated after this answer (${_ndMT(now)}): tap Late swap again.</b>` : "";
  if (sw.done) return box("nd-ok", `Changed here: ${list}. Now make the same change in your DraftKings entry: Vigil never touches it.${_ndSavedOf(i) ? " Tap Save change to keep this version." : ""}${since}`);
  const locked = sw.locked || [], proven = !!(sw.lineup || {}).proven;
  const use = list ? ` <button type="button" class="track-mini" data-nd="takeswap" data-i="${i}">Use it</button>` : "";
  // a change too small to matter is not a suggestion: said as "leave it", the names one tap away (nba_dfs.swap_bar)
  const small = list && sw.worth === false, by = Number(sw.gain) > 0 ? ` by ${Number(sw.gain).toFixed(1)} points` : "";
  const held = (sw.held || []).length ? `<b class="nd-q">${sw.held.map((x) => _ndEsc(x)).join(", ")}</b> may not play (see the status in the table). ` : "";
  const leave = small ? `<b>Leave it.</b> ${by ? `The best change left is only ${Number(sw.gain).toFixed(1)} projected points better, too little to matter` : "Nothing left adds projected points"}${by && sw.bar > 3
    ? ` (you changed this lineup within the hour, so the next change has to be worth ${sw.bar} points)` : ""}. <details class="nd-anyway"><summary>See it anyway</summary>${list}.${use}</details>` : "";
  if (!locked.length) {
    const tips = ((_ND.slate || {}).players || []).filter((p) => ids.includes(p.id) && p.start_ts).map((p) => p.start_ts);
    return box("", `Late swap: none of this lineup's games has started, so nobody is locked. ${held}${small ? leave : list ? `On the newest numbers a better one${by} is ${list}.${use}`
      : proven ? "On the newest numbers this is still the best one." : "Nothing better was found in the time allowed."} Until the first tip${tips.length ? ` (${_ndMT(Math.min(...tips))})` : ""} it does the same job as Build; after it, players whose games have started stay and the rest are chosen again.${since}`);
  }
  return box("", `Late swap: ${locked.length} locked (${locked.map((x) => _ndEsc(x.name)).join(", ")}). ${held}${small ? leave : list ? `Better for the open slots${by}: ${list}.${use}`
    : proven ? "The open slots already hold the best players left." : "Nothing better was found in the time allowed."}${since}`);
}

// The lineups on screen, kept in this browser until their slate's last game starts: late swap comes hours after the
// build, and a page closed in between had lost the lineup he entered. They come back to a file that holds every one of
// their players (DraftKings' upload ids belong to one slate), so a player added to the pool since loses nothing, and
// his confirmations come with them, as on a page left open: without them late swap would trade away the questionable
// man he had confirmed. (No confirmation lifts an Out.) A convenience, never the record of what he entered on DraftKings.
const _ND_LU_KEY = "vigil.nbadfs.lineups";
const _ND_LU_KEEP = 20;
function _ndKept() {
  try {
    const all = JSON.parse(localStorage.getItem(_ND_LU_KEY) || "{}") || {}, live = {};
    for (const [k, v] of Object.entries(all)) if (v && Array.isArray(v.lineups) && Number(v.until) * 1000 > Date.now()) live[k] = v;
    return live;
  } catch (e) { return {}; }
}
function _ndKeepLineups() {
  const s = _ND.slate, lus = _ND.lineups.filter((l) => l.some(Boolean)).slice(0, _ND_LU_KEEP);
  if (!s || !s.signature || !lus.length) return;
  const all = _ndKept(), was = all[s.signature], conf = _ND.confirmed.slice(), same = JSON.stringify(lus);
  if (was && JSON.stringify(was.lineups) === same && JSON.stringify(was.confirmed) === JSON.stringify(conf)) return;
  const old = Object.values(all).find((v) => JSON.stringify(v.lineups) === same);      // unchanged lineups: their time stands
  all[s.signature] = { ts: old ? old.ts : Date.now() / 1000, until: Math.max(0, ...(s.players || []).map((p) => p.start_ts || 0)),
    lineups: lus, confirmed: conf };
  try { localStorage.setItem(_ND_LU_KEY, JSON.stringify(all)); } catch (e) { /* not kept: fine */ }
}
// Takes lineup i off the page for good (the owner, 2026-12-23: "how do I get rid of them theres like 3 lineups down here"):
// out of the list, everything kept by its number, and every copy this browser holds, or a reload would bring it back. His
// saved lineups are on the site and are not touched.
function _ndRemove(i) {
  const gone = _ND.lineups[i];
  if (!gone) return;
  const later = (o) => Object.fromEntries(Object.entries(o || {}).filter(([k]) => Number(k) !== i)
    .map(([k, v]) => [Number(k) > i ? Number(k) - 1 : k, v]));
  _ND.lineups.splice(i, 1); _ND.checks.splice(i, 1);
  _ND.swap = later(_ND.swap); _ND.from = later(_ND.from); _ND.saving = later(_ND.saving); _ND.edit = null;
  // the build's own figures follow their lineups; a report on the whole set is no longer about this one
  if (_ND.res && Array.isArray(_ND.res.lineups)) _ND.res = Object.assign({}, _ND.res, { lineups: _ND.res.lineups.filter((_x, k) => k !== i), portfolio: null, concentration: null });
  // every copy of this slate's lineups in the browser goes, older builds' and versions before an edit too (DraftKings adding a
  // player gives the slate a new signature, and its old copies had brought a removed lineup back); what is left is kept again
  try {
    const all = _ndKept(), ids = _ndIds();
    for (const [k, v] of Object.entries(all)) if (v.lineups.every((l) => l.every((x) => x === "" || ids.has(x)))) delete all[k];
    localStorage.setItem(_ND_LU_KEY, JSON.stringify(all));
  } catch (e) { /* nothing kept: fine */ }
  _ndKeepLineups();
  if (!_ND.lineups.length) { _ND.res = null; _ND.keptTs = null; }
  _ND.msg = `Lineup removed from this page.${_ndMine().length ? " Your saved lineups are still in the list at the top." : ""}`; _ND.bad = false;
}
function _ndRestoreLineups() {
  const s = _ND.slate;
  if (!s || _ND.lineups.length) return;
  const ids = _ndIds(), n = ((s.rules || {}).slots || []).length;
  for (const k of Object.values(_ndKept()).sort((a, b) => b.ts - a.ts)) {
    const good = k.lineups.filter((l) => Array.isArray(l) && l.length === n && l.some(Boolean) && l.every((x) => x === "" || ids.has(x)));
    if (!good.length) continue;
    _ND.lineups = good.map((l) => l.slice()); _ND.checks = good.map(() => null); _ND.keptTs = k.ts;
    _ndConfirmAgain(k.confirmed);
    return;
  }
}
// every upload id in the file on screen
function _ndIds() {
  const ids = new Set();
  for (const p of (_ND.slate || {}).players || []) { ids.add(p.id); if (p.cpt_id) ids.add(p.cpt_id); }
  return ids;
}
function _ndConfirmAgain(list) {
  const ids = _ndIds();
  for (const id of Array.isArray(list) ? list : []) if (ids.has(id) && !_ND.confirmed.includes(id)) _ND.confirmed.push(id);
}

// ---- saved lineups ------------------------------------------------------------------------------------------------
// The owner, 2026-12-22: "Add a save button where I can save a lineup ... on my phone, it will reset the site ... then I
// can just tap or click it and it brings it back up". Save keeps a lineup on the site (saved_lineups: his page only), so the
// computer has it too. The list stands above everything else, before any slate is loaded; a tap reads that slate again
// and puts the lineup, with his confirmations among its players, back on the card.
async function _ndSavedCall(body) {
  const d = await _ndJSON("/api/nba/dfs/saved", body).catch(() => ({ error: "network error" }));
  if (!d.error && Array.isArray(d.lineups)) { _ND.saved = d.lineups; _ND.watch = d.watch || null; }
  return d;
}
// Before each start time Vigil runs Late swap on every saved lineup by itself, and his PC emails him when there is
// something to change (the owner, 2026-12-23). One line says when the next look is, what the last one found, and the
// truth about the email: a look he counts on must never be one that cannot reach him. Both sports' boxes use it.
function _ndWatchLine(w, rows) {
  if (!w) return "";
  const now = Date.now() / 1000, last = rows.map((r) => r.look).filter((x) => x && now - x.ts < 43200).sort((a, b) => b.ts - a.ts)[0];
  const found = !last ? "" : ` Last look ${_ndMT(last.ts)}: ${last.act ? `<b class="nd-q">something to change, tap the lineup</b>` : last.why ? `<span class="nd-q">it could not run (${_ndEsc(last.why)})</span>` : "nothing better"}.`;
  if (!w.next_ts && !found) return "";
  const mail = { on: "and emails you only if there is something to change", failing: `<span class="nd-q">but your PC's last email did not go out</span>`,
    off: `<span class="nd-q">but email is not set up on your PC, so look here</span>` }[w.email] || `<span class="nd-q">but no email has gone out from your PC yet, so look here too</span>`;
  const says = !w.next_ts ? "" : !w.asking ? `<span class="nd-q">Your PC is not checking these right now (it is off, or finishing something before it updates): tap Late swap yourself before each start.</span>`
    : `Vigil runs Late swap on these by itself, ${mail}. Next look <b>${_ndMT(w.next_ts)}</b>.`;
  return `<p class="small nd-watch">${says}${found}</p>`;
}
// the next look has come and gone: time to ask the site what it found
function _ndWatchPast(w) { return !!(w && w.next_ts && Date.now() / 1000 > w.next_ts + 60); }
// The email's link: that lineup on the card, Late swap already asked.
async function _ndAsked(el) {
  const ask = typeof _askedLineup === "undefined" ? null : _askedLineup;
  if (!ask || ask.page !== "nba" || !Array.isArray(_ND.saved)) return;
  _askedLineup = null;
  if (!_ND.saved.some((r) => r.id === ask.id)) { _ND.msg = "That saved lineup is no longer kept."; _ND.bad = true; _ndDraw(el); return; }
  await _ndOpenSaved(el, ask.id);
  const i = _ND.lineups.findIndex((l, k) => _ND.from[k] === ask.id);
  if (i < 0 || !((_ND.slate || {}).rules || {}).late_swap) return;
  // the settings it was saved with, as Vigil's own look used them: this phone's may be others
  const kept = (_ND.saved.find((r) => r.id === ask.id) || {}).settings;
  await _ndLateSwap(el, i, kept ? Object.assign({}, kept, { confirmed: _ND.confirmed.slice() }) : null);
  const card = el.querySelectorAll(".nd-lu")[i];
  if (card) card.scrollIntoView({ block: "start" });
}
async function _ndLoadSaved(el) {
  const d = await _ndSavedCall();
  if (d.error) _ND.saved = { error: d.error };
  _ndDraw(el);
}
// The saved copy of lineup i: the one it was opened from or last saved as, else one holding the same players.
function _ndSavedOf(i) {
  const all = Array.isArray(_ND.saved) ? _ND.saved : [], ids = JSON.stringify(_ND.lineups[i]);
  return all.find((r) => r.id === _ND.from[i]) || all.find((r) => JSON.stringify(r.ids) === ids) || null;
}
// The owner, 2026-12-23: he reloaded, pressed Build again and "the star kept saying saved by the lineup so I assumed it was the
// same one because most of the people were the same". Build picks from scratch on the newest numbers, and all that moved
// was "★ Saved" to "☆ Save". So a lineup that is not one he saved says so, names who is in and who is out, and brings
// the saved one back in one tap. DraftKings' upload ids belong to one slate, so they say which saved lineups are its.
function _ndMine() {
  const ids = _ndIds();
  return Array.isArray(_ND.saved) ? _ND.saved.filter((r) => (r.ids || []).some(Boolean) && r.ids.every((x) => x === "" || ids.has(x))) : [];
}
// The saved lineup that lineup i is NOT, the nearest one of the slate; null when i is a saved one, a change of the one it
// was opened from ("Save change" says that), still empty, or when none is saved.
function _ndOther(i, mine) {
  const l = _ND.lineups[i] || [], key = JSON.stringify(l);
  if (!l.some(Boolean) || mine.some((r) => r.id === _ND.from[i] || JSON.stringify(r.ids) === key)) return null;
  const shared = (r) => r.ids.filter((x) => x && l.includes(x)).length;
  return mine.reduce((best, r) => (!best || shared(r) > shared(best) ? r : best), null);
}
function _ndNotMine(i, mine) {
  const r = _ndOther(i, mine);
  if (!r) return "";
  const l = _ND.lineups[i], name = {};
  for (const p of (_ND.slate || {}).players || []) { name[p.id] = p.name; if (p.cpt_id) name[p.cpt_id] = p.name; }
  const say = (ids) => ids.map((x) => _ndEsc(name[x] || "a player")).join(", ");
  const come = l.filter((x) => x && !r.ids.includes(x)), leave = r.ids.filter((x) => x && !l.includes(x));
  const at = _ND.lineups.findIndex((x) => JSON.stringify(x) === JSON.stringify(r.ids));
  return `<div class="small nd-notmine" role="status"><b class="nd-q">Not the lineup you saved</b> (${_ndMT(r.ts)}). ${come.length || leave.length
    ? `In: <b>${say(come) || "nobody"}</b>. Out: <b>${say(leave) || "nobody"}</b>.` : "The same players in other spots."} ${at >= 0 ? `Yours is #${at + 1}.` : "Yours has not changed."}
    <button type="button" class="track-mini" data-nd="opensaved" data-id="${_ndEsc(r.id)}">Open my saved lineup</button></div>`;
}
async function _ndSave(el, i) {
  const was = _ndSavedOf(i), ask = { busy: true };
  _ND.saving[i] = ask; _ndDraw(el);
  const d = await _ndSavedCall(_ndReq({ action: "save", lineup: _ND.lineups[i], confirmed: _ND.confirmed.slice(), dg: _ND.dg,
    source: _ND.source, replace: was ? was.id : "", settings: _ndSettingsBody() }));
  const at = Object.keys(_ND.saving).find((k) => _ND.saving[k] === ask);     // its number moves when one above it is removed
  if (at === undefined) { _ndDraw(el); return; }        // another slate, a new build or removed meanwhile: the list has it
  if (d.error) _ND.saving[at] = { error: d.error }; else { delete _ND.saving[at]; _ND.from[at] = d.id; }
  _ndDraw(el);
}
async function _ndOpenSaved(el, id) {
  const r = (Array.isArray(_ND.saved) ? _ND.saved : []).find((x) => x.id === id);
  if (!r || _ND.busy) return;
  const fits = () => { const ids = _ndIds(); return ids.size > 0 && r.ids.every((x) => x === "" || ids.has(x)); };
  if (!fits()) {
    if (r.dg) await _ndLoadPool(el, r.dg);
    else {
      const f = await _ndJSON(`/api/nba/dfs/saved?id=${encodeURIComponent(id)}`).catch(() => ({ error: "network error" }));
      if (f.error) { _ND.msg = f.error; _ND.bad = true; _ndDraw(el); return; }
      _ND.csv = f.csv; _ND.dg = ""; _ND.source = f.source || "your saved file"; _ND.csvTs = f.csv_ts; _ND.csvUndated = !!f.undated; _ND.sinceTs = null;
      await _ndReadSlate(el);
    }
    if (!fits()) {
      if (!_ND.msg) { _ND.msg = "That slate no longer lists every player of the saved lineup."; _ND.bad = true; }
      _ndDraw(el); return;
    }
  }
  const key = JSON.stringify(r.ids);
  let i = _ND.lineups.findIndex((l) => JSON.stringify(l) === key);
  if (i < 0) { i = _ND.lineups.push(r.ids.slice()) - 1; _ND.checks[i] = null; }
  _ND.from[i] = r.id; _ND.savOpen = false;
  _ndConfirmAgain(r.confirmed);
  _ndDraw(el);
  const card = el.querySelectorAll(".nd-lu")[i];
  if (card) card.scrollIntoView({ block: "start" });
}
function _ndSavedBox() {
  const all = _ND.saved;
  if (!all) return "";
  if (all.error) return `<p class="small nd-q">Your saved lineups could not be read: ${_ndEsc(all.error)} <button type="button" class="track-mini" data-nd="resaved">Try again</button></p>`;
  if (!all.length) return "";
  const open = !_ND.slate || _ND.savOpen, last = (n) => n.split(" ").slice(1).join(" ") || n;
  const rows = !open ? "" : `<ul>${all.map((r) => `<li><button type="button" class="nd-savopen" data-nd="opensaved" data-id="${_ndEsc(r.id)}"><b>${_ndMT(r.ts)}</b> · ${Number(r.games)}-game ${_ndEsc(r.mode)} · ${_ndMoney(r.salary)}${r.over ? ` <span class="nd-q">· every game has started</span>` : r.look && r.look.act ? ` <span class="nd-q">· Late swap found a change</span>` : ""}<span class="nd-pos">${(r.players || []).filter((p) => p.name).map((p) => _ndEsc(last(p.name))).join(", ")}</span></button><button type="button" class="pk-btn" data-nd="delsaved" data-id="${_ndEsc(r.id)}" title="Delete this saved lineup">✕</button></li>`).join("")}</ul>`;
  const head = `★ Saved lineups (${all.length})`;
  return `<div class="nd-saved">${_ND.slate ? `<button type="button" class="track-mini" data-nd="savtoggle" aria-expanded="${open}">${head} ${open ? "▴" : "▾"}</button>` : `<b class="small">${head}</b>`}${open ? ` <span class="small nd-muted">Tap one to bring it back.</span>` : ""}${rows}${_ndWatchLine(_ND.watch, all)}</div>`;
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
  if (act === "csvpool") { _ndPoolCsvNow(el); return; }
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
  } else if (act === "heldall") {
    _ND.heldAll = !_ND.heldAll;
  } else if (act === "pos") {
    _ND.filter.pos = b.dataset.pos || "";
  } else if (act === "build") {
    _ndBuild(el); return;
  } else if (act === "compare") {
    _ndCompareRun(el); return;
  } else if (act === "export") {
    _ndExport(el); return;
  } else if (act === "edit") {
    _ND.edit = _ND.edit && _ND.edit.i === i && _ND.edit.k === Number(b.dataset.k) ? null : { i, k: Number(b.dataset.k) };
  } else if (act === "arrange") {
    // the rearrangement _ndFind proposed: every player in his new slot, then DraftKings' rules checked on the server
    const e = _ND.edit;
    if (e && b.dataset.arr) {
      const lu = b.dataset.arr.split(",");
      _ND.lineups[e.i] = lu; _ND.checks[e.i] = null; delete _ND.swap[e.i];       // late swap answered another lineup
      const next = lu.indexOf("");                 // a lineup by hand: on to its next empty slot, checked once full
      if (next >= 0) { _ND.edit = { i: e.i, k: next }; _ndDraw(el); } else { _ND.edit = null; _ndCheck(el, e.i); }
    }
    return;
  } else if (act === "check") {
    _ndCheck(el, i); return;
  } else if (act === "save") {
    _ndSave(el, i); return;
  } else if (act === "rmlu") {
    if (!_ndSavedOf(i) && !confirm(`Remove lineup #${i + 1} from this page? It is not saved.`)) return;
    _ndRemove(i);
  } else if (act === "opensaved") {
    _ndOpenSaved(el, id); return;
  } else if (act === "delsaved") {
    if (!confirm("Delete this saved lineup?")) return;           // it sits a thumb's width from the one that opens it
    _ndSavedCall({ action: "delete", id }).then((d) => { if (d.error) { _ND.msg = `Not deleted: ${d.error}`; _ND.bad = true; } _ndDraw(el); }); return;
  } else if (act === "resaved") {
    _ndLoadSaved(el); return;
  } else if (act === "savtoggle") {
    _ND.savOpen = !_ND.savOpen;
  } else if (act === "swap") {
    _ndLateSwap(el, i); return;
  } else if (act === "takeswap") {
    const d = _ND.swap[i];
    if (d && d.lineup) { _ND.lineups[i] = d.lineup.lineup.map((x) => x.id);
      if (d.worth !== null) _ND.took = Object.assign({}, _ND.took, { [JSON.stringify(_ND.lineups[i])]: Date.now() / 1000 }); _ND.checks[i] = null; _ND.swap[i] = { done: d.changes || [], table: d.table }; _ndCheck(el, i); }
    return;
  } else if (act === "reslates") {
    _ndLoadSlates(el); return;
  } else if (act === "repool") {
    if (_ND.dg) _ndLoadPool(el, _ND.dg);
    return;
  } else if (act === "ov") {
    _ndOverride(el, id, b.dataset.kind); return;
  } else if (act === "cfmteam") {
    // ticked by default: every player of the club with no designation or a stale read; a REPORTED word stays unticked
    const team = b.dataset.team;
    const ids = ((_ND.slate || {}).players || []).filter((p) => p.team === team && !(p.start_ts && Date.now() / 1000 >= p.start_ts))
      .filter((p) => { const k = _ndStatusWord(p, false).kind; return k === "none" || k === "stale"; }).map((p) => p.id);
    _ND.cfm = _ND.cfm && _ND.cfm.team === team ? null : { team, ids };
  } else if (act === "cfmtog") {
    if (_ND.cfm) _ndToggle(_ND.cfm.ids, id);
  } else if (act === "cfmcancel") {
    _ND.cfm = null;
  } else if (act === "cfmnone") {
    if (_ND.cfm) _ND.cfm.ids = [];
  } else if (act === "cfmgo") {
    _ndConfirmTeam(el, b.dataset.kind); return;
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
  if (k) {
    _ndSettings[k] = t.value; _ndSaveSettings();
    // a setting that only modifies another is greyed out while its parent is off (5.4)
    const dep = { team_exposure: "team_stack", game_exposure: "game_stack" }[k];
    const box = dep && t.closest(".nd-settings");
    const d = box && box.querySelector(`[data-ndset="${dep}"]`);
    if (d) d.disabled = String(t.value).trim() === "";
    return;
  }
  if (t.dataset.nd === "slate") { if (t.value) _ndLoadPool(el, t.value); return; }
  if (t.dataset.nd === "file") {
    const f = t.files && t.files[0];
    if (!f) return;
    const r = new FileReader();
    r.onload = () => {
      _ND.csv = String(r.result || ""); _ND.dg = ""; _ND.source = `your file ${f.name}`; _ND.sinceTs = null;
      // DraftKings wrote it no later than the file's own time; a device that gives none (or this very moment): undated
      const now = Date.now(), lm = f.lastModified;
      _ND.csvTs = Math.min(now, lm || now) / 1000; _ND.csvUndated = !(lm && now - lm > 2000);
      _ndReadSlate(el);
    };
    r.readAsText(f);
    return;
  }
  if (t.dataset.nd === "paste") {
    _ND.csv = t.value; _ND.dg = ""; _ND.source = "pasted text"; _ND.csvTs = Date.now() / 1000; _ND.csvUndated = true; _ND.sinceTs = null;
    _ndReadSlate(el); return;
  }
  if (t.dataset.nd === "mm") { _ndMinutes(el, t.checked); return; }
  if (t.dataset.nd === "status") { _ND.filter.status = t.value; _ndDraw(el); return; }
  if (t.dataset.nd === "replace") {
    const e = _ND.edit;
    if (e && t.value) {
      const lu = _ND.lineups[e.i];
      lu[e.k] = t.value; _ND.checks[e.i] = null; delete _ND.swap[e.i];
      const next = lu.indexOf("");                 // a lineup by hand: on to its next empty slot, checked once full
      if (next >= 0) { _ND.edit = { i: e.i, k: next }; _ndDraw(el); } else { _ND.edit = null; _ndCheck(el, e.i); }
    }
    return;
  }
  if (t.dataset.nd === "ovmin") { _ND.ovMin[t.dataset.id] = t.value; return; }
  if (t.dataset.nd === "srcsel") { _ND.src.source = t.value; return; }
  if (t.dataset.nd === "srcat") { _ND.src.at = t.value; return; }
  if (t.dataset.nd === "srcnote") { _ND.src.note = t.value; return; }
  if (t.dataset.nd === "expo") {
    const id = t.dataset.id, side = t.dataset.side;
    const cur = _ND.exposure[id] || { min: "", max: "" };
    cur[side] = t.value; _ND.exposure[id] = cur; return;
  }
}
function _ndInput(el, ev) {
  const t = ev.target;
  if (t.dataset.nd === "find") { _ndFind(el, t); return; }
  if (t.dataset.nd === "q") {
    _ND.filter.q = t.value;
    const box = el.querySelector(".nd-pool");
    if (box) box.innerHTML = _ndPoolTable();
  }
}

// ---- drawing ------------------------------------------------------------------------------------------------------
function _ndDraw(el) {
  const s = _ND.slate;
  // DraftKings' own words are read when a slate is loaded and stand until he loads it again: this does that in one tap
  const again = s && _ND.dg ? `<button type="button" class="track-mini" data-nd="repool" title="Read DraftKings' player pool again for its newest statuses. Your lineups, locks and confirmations stay."${_ND.busy ? " disabled" : ""}>↻ Reload</button>` : "";
  let h = `<div class="nd-ctl">${_ndSlatePicker()}${again}
    <label class="track-mini nd-file">Load salary file<input type="file" accept=".csv,text/csv,text/plain" data-nd="file"/></label>
    <details class="nd-paste"><summary>or paste it</summary><textarea rows="4" data-nd="paste" placeholder="Position,Name + ID,Name,ID,Roster Position,Salary,Game Info,TeamAbbrev,AvgPointsPerGame"></textarea></details></div>`;
  if (_ND.msg) h += `<p class="nd-msg${_ND.bad ? " neg" : ""}">${_ndEsc(_ND.msg)}</p>`;
  h += `<div class="nd-savbox">${_ndSavedBox()}</div>`;
  if (s) {
    // each part that follows by itself is its own box (_ndRedraw), so an update never touches what he is typing
    h += `<div class="nd-headbox">${_ndHeadBox()}</div>`;
    h += `<div class="nd-heldbox">${_ndHeld()}</div>`;
    h += `<div class="nd-modelbox">${_ndModelBox()}</div>`;
    h += `<div class="nd-valbox">${_ndValBox()}</div>`;
    h += `<div class="nd-livebox">${_ndLive()}</div>`;
    h += `<div class="nd-setbox">${_ndSettingsForm((s.projections || {}).available, s)}</div>`;
    h += `<div class="nd-pickbox">${_ndPicks(s)}</div>`;
    h += `<div class="nd-filters nd-ctl"><input type="search" data-nd="q" placeholder="player or team" value="${_ndEsc(_ND.filter.q)}"/>
      ${["", "PG", "SG", "SF", "PF", "C"].map((p) => `<button type="button" class="ptchip${_ND.filter.pos === p ? " on" : ""}" data-nd="pos" data-pos="${p}">${p || "All"}</button>`).join("")}
      <select data-nd="status"><option value="">every status</option><option value="ok"${_ND.filter.status === "ok" ? " selected" : ""}>no confirmation needed</option><option value="confirm"${_ND.filter.status === "confirm" ? " selected" : ""}>needs your confirmation</option><option value="out"${_ND.filter.status === "out" ? " selected" : ""}>out</option></select>
      <button type="button" class="track-mini" data-nd="csvpool" title="Every player on the slate, the table's figures, as a CSV file">Export CSV</button></div>`;
    h += `<div class="nd-scroll nd-pool">${_ndPoolTable()}</div>`;
    h += `<div class="nd-lubox">${_ndLineups()}</div>`;
  }
  _ND.dirty.clear();
  el.querySelector(".nd-body").innerHTML = h;
  _ndKeepLineups();
}

// What the file is, DraftKings' rules for it, and the projections in the table.
function _ndHeadBox() {
  const s = _ND.slate, pj = s.projections || {}, r = s.rules || {};
  const games = Object.keys(s.games || {}).length;
  let h = `<div class="nd-head small"><b>${s.mode === "showdown" ? "Showdown Captain Mode" : "Classic"}</b> · ${_ndEsc(_ND.source)}${_ND.csvTs ? ` (${_ND.csvUndated ? "loaded" : "read"} ${_ndMT(_ND.csvTs)})` : ""} ·
      ${(s.players || []).length} players, ${games} game${games === 1 ? "" : "s"} · first tip ${_ndMT(s.first_start_ts)} ·
      table ${_ND.autoTs ? "updated itself" : "read"} ${_ndMT(s.read_ts)}</div>`;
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
    const simTs = pm.live_recalc_ts || (pm.store || {}).built_ts;
    h += `<div class="small nd-head">Projections: ${c.projected} of ${c.pool} players${c.no_projection ? ` (${c.no_projection} without one are never built)` : ""}${c.outside_file_ignored ? ` · ${c.outside_file_ignored} projected players outside this file ignored` : ""}${pj.n_worlds ? ` · ${pj.n_worlds.toLocaleString()} simulated worlds` : ""}${simTs ? ` · simulated ${_ndMT(simTs)}` : ""}${(pj.minutes_model || {}).served === "headroom" ? " · <b>newer minutes model (unproven)</b>" : ""}</div>`;
    h += _ndUnmatchedLine(s.players, Date.now() / 1000);
  }
  return h;
}

// Priced players DraftKings does not list as out whom Vigil has no projection for: a name the two lists spell
// differently ("Alexandre Sarr" on DraftKings, "Alex" on ESPN, 2026-12-22) reads as a dash and is never built, and
// nothing said so. A cheap man without one is a deep bench player and is left out of the list.
const _ND_PRICED = 4000;
function _ndUnmatched(players, nowS) {
  return (players || []).filter((p) => p.mean == null && (p.salary || 0) >= _ND_PRICED && !(p.start_ts && p.start_ts <= nowS)
    && !["out", "doubtful"].includes((p.gate || {}).level)).sort((a, b) => b.salary - a.salary);
}
function _ndUnmatchedLine(players, nowS) {
  const m = _ndUnmatched(players, nowS);
  if (!m.length) return "";
  const who = m.slice(0, 4).map((p) => `<b>${_ndEsc(p.name)}</b> (${_ndEsc(p.team)}, ${_ndMoney(p.salary)})`).join(", ");
  return `<p class="nd-warn small nd-unmatched">No projection for ${who}${m.length > 4 ? ` and ${m.length - 4} more` : ""}, and DraftKings does not list ${m.length === 1 ? "him" : "them"} as out. ESPN may spell the name differently, or ${m.length === 1 ? "he is" : "one is"} back from a long absence. No built lineup can hold ${m.length === 1 ? "him" : "them"}: type ${m.length === 1 ? "him" : "one"} into a lineup by hand if you want ${m.length === 1 ? "him" : "them"}.</p>`;
}

// The projection model's own verdict with its caveats (printed, never folded), and the file's notes.
function _ndValBox() {
  const s = _ND.slate, pj = s.projections || {};
  return (pj.available ? _ndValidation(pj.meta || {}) : "")
    + (s.notes && s.notes.length ? `<p class="small nd-muted">${s.notes.map(_ndEsc).join(" · ")}</p>` : "");
}

function _ndSlatePicker() {
  const sl = _ND.slates;
  if (sl == null) return `<select disabled><option>loading DraftKings…</option></select>`;
  if (sl.error) return `<span class="small nd-muted">${_ndEsc(sl.error)}</span> <button type="button" class="track-mini" data-nd="reslates">↻</button>`;
  if (!sl.length) return `<span class="small nd-muted">No NBA salary-cap slate posted on DraftKings right now.</span>`;
  const opts = sl.map((x) => {
    const kind = x.contest_type === 81 ? `${x.matchup || "one game"} showdown` : `Classic, ${x.games} games`;
    const tag = x.tag && x.contest_type !== 81 ? ` ${x.tag}` : "";
    // the slate's biggest contest by name: he looks for the one he entered ("Holiday BBall Special", 2026-12-25)
    const top = String(x.top_name || "").replace(/^NBA\s+(Showdown\s+)?/i, "").replace(/\s*\[.*$/, "")
      .replace(/(\s*\([^)]*\))+\s*$/, "").replace(/\s+/g, " ").trim();
    const tail = x.in_progress ? `in progress · late swap until ${_ndMT(x.last_start_ts)}` : `${Number(x.n_contests || 0)} contests`;
    return `<option value="${_ndEsc(x.draft_group_id)}"${String(x.draft_group_id) === _ND.dg ? " selected" : ""}>${_ndEsc(_ndLobbyMT(x.starts))} · ${_ndEsc(kind + tag)}${top ? ` · ${_ndEsc(top)}` : ""} · ${_ndEsc(tail)}</option>`;
  }).join("");
  return `<label class="small nd-slate">DraftKings slate <select data-nd="slate"><option value="">pick a slate</option>${opts}</select></label>`;
}

function _ndSettingsForm(available, s) {
  const v = (k) => _ndEsc(_ndSettings[k]);
  // a dependent setting (stack size, game size) is disabled while its parent is off: alone it does nothing (5.4)
  const parentOff = (k) => ({ team_stack: "team_exposure", game_stack: "game_exposure" }[k] !== undefined
    && String(_ndSettings[{ team_stack: "team_exposure", game_stack: "game_exposure" }[k]] ?? "").trim() === "");
  // the owner, 2026-12-18: a greyed box that ignored his tap gave no reason -- it now says which box opens it (the
  // hint shows while the input is disabled, by CSS, so it follows the live toggle in the change handler)
  const needs = { team_stack: "team stack exp%", game_stack: "game exp%" };
  const num = (k, label, title, lo, hi) => `<label class="small" title="${_ndEsc(title)}">${label} <input type="number" data-ndset="${k}" value="${v(k)}" min="${lo}" max="${hi}" placeholder="off"${parentOff(k) ? " disabled" : ""}/>${needs[k] ? `<span class="nd-dep">set ${needs[k]} first</span>` : ""}</label>`;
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
    ${_ND_SETTINGS_HELP}
    <button type="button" class="primary nd-build" data-nd="build"${available && !_ND.busy ? "" : " disabled"}>${available ? "Build" : "Build (projections unavailable)"}</button>
    <button type="button" class="track-mini" data-nd="compare"${available && !_ND.busy ? "" : " disabled"} title="One lineup per objective under your other settings, every one scored on the same simulated worlds (research view)">Compare objectives</button>
  </details>`;
}

// What each setting does (the handoff's 5.4; the owner was unsure whether game size sets how many teams a lineup
// uses -- it does not). nba_dfs.SETTING_HELP says the same in the build's restriction report.
const _ND_SETTINGS_HELP = `<details class="nd-help small"><summary>What these settings do</summary><ul>
  <li><b>lineups</b>: how many to build. Each is the exact best under your rules GIVEN the lineups before it (built in order, not jointly).</li>
  <li><b>unique</b>: every two lineups differ by at least this many players. Example: 3 means any two lineups share at most 5 of their 8 players.</li>
  <li><b>max exp%</b>: no player in more than this % of the lineups. Example: 60% of 5 lineups is 3. A player's own limit in his row wins.</li>
  <li><b>salary min / max</b>: each lineup uses at least / at most this much of the $50,000.</li>
  <li><b>max confirmed</b>: at most this many players you confirmed by hand (doubtful, questionable, unknown or stale) in one lineup.</li>
  <li><b>max uncertain role</b>: at most this many players whose rotation role is flagged uncertain, per lineup.</li>
  <li><b>max per team</b> / <b>max per game</b>: at most this many players from ONE team / ONE game in a lineup. These are the settings that limit a team or a game.</li>
  <li><b>team stack exp%</b> with <b>stack size</b>: at most this % of lineups may hold a stack (stack size or more players) from one team. Stack size alone does nothing.</li>
  <li><b>game exp%</b> with <b>game size</b>: at most this % of lineups may hold game size or more players from one game. <b>Game size does NOT set how many teams or games a lineup uses</b>; alone it does nothing.</li>
  <li>DraftKings' own rules always apply: the $50,000 cap, the slots, and on a classic slate players from at least two games.</li>
  </ul><p>After a build, "Your settings" under the lineups says which were on and whether each changed the result.</p></details>`;

// After a build: every setting that was on, and whether it affected the result (nba_dfs.restriction_report).
function _ndRestrictions(r) {
  const x = r.restrictions;
  if (!x || !x.rows) return "";
  const on = x.rows.filter((y) => y.active);
  const word = (y) => y.effect === "changed lineup 1" ? `<span class="nd-q">changed lineup 1</span> (without it: ${_ndNum(y.without, 2)} vs ${_ndNum(y.with, 2)})`
    : y.effect === "bound" ? `<span class="nd-q">bound</span>${y.detail ? ` (${_ndEsc(y.detail)})` : ""}`
    : `${_ndEsc(y.effect)}${y.detail ? ` (${_ndEsc(y.detail)})` : ""}`;
  const idle = x.rows.filter((y) => !y.active && /inactive/.test(y.effect || ""));
  return `<details class="nd-port"><summary class="small"><b>Your settings</b>: ${on.length ? `${on.length} on` : "none on (the defaults)"}</summary>
    ${on.length ? `<ul class="small">${on.map((y) => `<li title="${_ndEsc(y.help || "")}"><b>${_ndEsc(y.key.replace(/_/g, " "))}</b> ${_ndEsc(y.value)}: ${word(y)}</li>`).join("")}</ul>` : ""}
    ${idle.length ? `<p class="small nd-muted">${idle.map((y) => `${_ndEsc(y.key.replace(/_/g, " "))}: ${_ndEsc(y.effect)}`).join(" · ")}</p>` : ""}
    <p class="small nd-muted">"Changed lineup 1" re-solves the first lineup without that setting; "bound" means it held a lineup back (whether a different portfolio would score more needs a rebuild). ${_ndEsc(x.always)}</p></details>`;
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
    const sw = _ndStatusWord(p, conf);
    const usable = p.avail === "ok" || (p.avail === "confirm" && conf);
    // flags: the projection's role doubt and its own flags, then the owner's words (all the payload's)
    const flags = (p.uncertain ? ["role?"] : []).concat((p.flags || []).map(String));
    // each flag is a button: it opens his detail row, where _ndFlagWhy says what set it, from which sources and when
    const flagHtml = flags.map((f) => `<button type="button" class="nd-flag" data-nd="open" data-id="${_ndEsc(p.id)}" title="${_ndEsc(_ndFlagWhy(f, p))}">${_ndEsc(f)}</button>`).join(" ")
      + (p.owner ? ` <span class="nd-owner-chip">${_ndEsc(_ndOwnerWord(p.owner))}</span>` : "");
    const readTs = (p.gate || {}).read_ts;
    h += `<tr class="${excl ? "nd-excl" : ""}"><td><button type="button" class="nd-name" data-nd="open" data-id="${_ndEsc(p.id)}">${_ndEsc(p.name)}</button></td>
      <td class="nd-l">${_ndEsc((p.positions || []).join("/"))}</td>
      <td class="nd-l">${_ndEsc(p.team)} <span class="nd-muted">v ${_ndEsc(p.opp)}</span></td><td>${_ndMoney(p.salary)}${p.cpt_salary ? `<span class="nd-pos">CPT ${_ndMoney(p.cpt_salary)}</span>` : ""}</td>
      <td><b>${_ndNum(p.mean)}</b></td><td>${_ndNum(p.median)}</td><td>${_ndNum(p.ceiling)}</td><td>${_ndNum(p.minutes ? p.minutes.mean : null)}</td>
      <td>${_ndNum(p.value_per_k, 2)}</td>
      <td class="nd-l ${sw.cls}" title="${_ndEsc(sw.title)}">${_ndEsc(sw.word)}${p.avail === "confirm" && conf ? " ✓" : ""}${p.avail === "confirm" ? `<button type="button" class="pk-btn nd-conf${conf ? " pk-on" : ""}" data-nd="confirm" data-id="${_ndEsc(p.id)}" data-cpt="${_ndEsc(p.cpt_id || "")}" title="${_ndEsc(g.reason || "")}">${conf ? "confirmed" : "confirm"}</button>` : ""}<span class="nd-pos">${String(g.source || "").startsWith("OWNER-CONFIRMED") && p.owner && p.owner.status ? `your word, typed ${_ndMT(p.owner.status.ts)}` : readTs ? `<span data-rt="${_ndEsc(p.id)}">read ${_ndMT(readTs)}</span>` : "no read time"}</span></td>
      <td class="nd-l nd-flags">${flagHtml || `<span class="nd-muted">–</span>`}</td>
      <td>${_ndStarter(p) || "–"}</td><td>${_ndNum(p.floor)}</td>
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
    <div>Availability: <b>${_ndEsc(_ndStatusWord(p, _ND.confirmed.includes(p.id)).word)}</b> -- ${_ndEsc(_ndStatusWord(p, _ND.confirmed.includes(p.id)).title)}${(p.gate || {}).read_ts ? ` (read ${_ndMT(p.gate.read_ts)})` : " (no read time)"}${p.avail === "confirm" ? " · enters a lineup only once you confirm him" : p.avail === "out" ? " · never enters a lineup" : ""}</div>
    <div>${_ndEsc(p.game)} · tip ${_ndMT(p.start_ts)} · DraftKings slots ${_ndEsc((p.slots || []).join("/") || "CPT/UTIL")} · upload id ${_ndEsc(p.id)}${p.cpt_id ? ` (CPT ${_ndEsc(p.cpt_id)})` : ""}</div>
    ${p.projected ? `<div>Minutes ${_ndNum(m.mean)} expected, ${_ndNum(m.p10)} / ${_ndNum(m.p50)} / ${_ndNum(m.p90)} (p10 / p50 / p90)${m.p_play != null ? ` · plays in ${_ndNum(100 * m.p_play, 0)}% of worlds` : ""} · fantasy points p10 ${_ndNum(p.p10)}, p25 ${_ndNum(p.floor)}, median ${_ndNum(p.median)}, mean ${_ndNum(p.mean)}, p90 ${_ndNum(p.ceiling)}, p95 ${_ndNum(p.p95)}, sd ${_ndNum(p.sd)}${p.fp_per_min != null ? ` · ${_ndNum(p.fp_per_min, 2)} per minute` : ""}</div>
    ${p.frozen ? `<div class="nd-muted">Frozen at lock ${_ndMT(p.frozen.staged_ts)} (projection made ${_ndMT(p.frozen.source_ts)})</div>` : ""}
    ${st ? `<div>Projected box: ${st}</div>` : ""}
    <div>Double-double ${p.dd_prob == null ? "–" : _ndNum(100 * p.dd_prob, 0) + "%"} · triple-double ${p.td_prob == null ? "–" : _ndNum(100 * p.td_prob, 0) + "%"}${p.uncertain ? " · rotation role uncertain" : ""}</div>
    ${_ndFlagList(p)}` : `<div>No projection for him${p.no_projection_reason ? ` (${_ndEsc(p.no_projection_reason)})` : ""}: he is shown and never built.</div>${_ndFlagList(p)}`}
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
  if (o.status) parts.push(o.status.kind || "plays");
  if (o.minutes) parts.push(`≤${_ndNum(o.minutes.limit)} min`);
  return parts.join(" ");
}
function _ndAttrText(w) {
  if (!w) return "";
  let t = "";
  if (w.source_label) t += ` · source: ${_ndEsc(w.source_label)}`;
  if (w.source_ts) t += ` as of ${_ndMT(w.source_ts)}`;
  if (w.note) t += ` · "${_ndEsc(w.note)}"`;
  if (w.reconfirmed_ts) t += ` · reconfirmed ${_ndMT(w.reconfirmed_ts)}`;
  return t || " · no source given";
}
function _ndOwnerControls(p) {
  if (p.start_ts && Date.now() / 1000 >= p.start_ts) return `<div class="nd-muted">His game has tipped: no more overrides.</div>`;
  const o = p.owner, caps = ((_ND.slate.projections || {}).live || {}).minutes_caps || [];
  const cap = caps.find((c) => c.id === p.id);
  const mv = _ND.ovMin[p.id] != null ? _ND.ovMin[p.id] : (o && o.minutes ? o.minutes.limit : "");
  return `<div class="nd-owner">
    ${o ? `<div><span class="nd-owner-chip">${_ndEsc(_ndOwnerWord(o))}</span> typed ${_ndMT((o.status || o.minutes || {}).ts)}${_ndAttrText(o.status || o.minutes)}, until the tip (${_ndMT(o.tip_ts)})${o.minutes ? (cap && cap.applied ? " · your minutes limit applied; how the minutes are redistributed is not validated" : " · the minutes limit is NOT YET APPLIED: the projection shown was made without it; the injury watch's next recalculation applies it") : ""}</div>` : ""}
    <div class="nd-ctl">${_ndSrcForm()}</div>
    <div class="nd-ctl">Your word: <button type="button" class="pk-btn${o && o.status && o.status.kind === "available" ? " pk-on" : ""}" data-nd="ov" data-kind="available" data-id="${_ndEsc(p.id)}"${_ND.busy ? " disabled" : ""}>Confirmed available</button>
      <button type="button" class="pk-btn${o && o.status && o.status.kind === "starting" ? " pk-on" : ""}" data-nd="ov" data-kind="starting" data-id="${_ndEsc(p.id)}"${_ND.busy ? " disabled" : ""}>Confirmed starting</button>
      <button type="button" class="pk-btn${o && o.status && o.status.kind === "out" ? " pk-on" : ""}" data-nd="ov" data-kind="out" data-id="${_ndEsc(p.id)}"${_ND.busy ? " disabled" : ""}>Confirmed out</button>
      <label class="small">minutes limit <input type="number" min="1" max="48" step="0.5" data-nd="ovmin" data-id="${_ndEsc(p.id)}" value="${_ndEsc(mv)}"/></label>
      <button type="button" class="pk-btn" data-nd="ov" data-kind="minutes" data-id="${_ndEsc(p.id)}"${_ND.busy ? " disabled" : ""}>Set</button>
      ${o ? `<button type="button" class="pk-btn" data-nd="ov" data-kind="clear" data-id="${_ndEsc(p.id)}"${_ND.busy ? " disabled" : ""}>Clear</button>` : ""}</div>
    <div class="nd-muted">Only what you type here is OWNER-CONFIRMED; Available and starting both put him in play. Starting moves minutes only when exactly five of his club are marked starting, and only on the newer minutes model; your source and its time are kept beside the word.</div>
  </div>`;
}

// A lineup by hand: every slot empty, each filled from the players the file lets take it, then Check and Export --
// the rules and the upload file need no projection.
const _ND_HAND = `<div class="nd-ctl"><button type="button" class="track-mini" data-nd="blank" title="Fill each slot from the players DraftKings' file lets take it; Check and Export need no projection">Start a lineup by hand</button></div>`;

// The handoff's 5.6: one lineup per objective, all scored on the same simulated worlds (nba_dfs.compare_objectives).
// A research view: it builds nothing you can export and says that no objective is shown to make more money.
async function _ndCompareRun(el) {
  if (!_ND.slate) return;
  _ND.busy = true; _ND.msg = "Comparing objectives…"; _ND.bad = false; _ndDraw(el);
  const d = await _ndJSON("/api/nba/dfs/build", _ndReq({ settings: _ndSettingsBody(), compare: true })).catch(() => ({ error: "network error" }));
  _ND.busy = false;
  if (d.error) { _ND.msg = d.error; _ND.bad = true; _ndDraw(el); return; }
  _ND.cmp = d; _ND.msg = ""; _ndDraw(el);
}
function _ndCompare() {
  const c = _ND.cmp;
  if (!c || !c.rows) return "";
  const sim = (x) => x.simulated || {};
  const rows = c.rows.map((x) => x.error ? `<tr><td>${_ndEsc(x.objective)}</td><td colspan="7" class="nd-left">${_ndEsc(x.error)}</td></tr>`
    : `<tr><td title="${_ndEsc(x.label || "")}">${_ndEsc(x.objective)}${x.proven ? "" : " *"}</td><td>${_ndMoney(x.salary)}</td><td>${_ndNum(x.sum_mean)}</td><td>${_ndNum(sim(x).mean)}</td><td>${_ndNum(sim(x).p10)}</td><td>${_ndNum(sim(x).p50)}</td><td>${_ndNum(sim(x).p90)}</td><td>${x.shared_with_mean == null ? "–" : x.shared_with_mean}</td></tr>`).join("");
  return `<details class="nd-port" open><summary class="small"><b>Objectives compared</b> on ${Number(c.n_worlds || 0).toLocaleString()} simulated worlds</summary>
    <div class="nd-scroll"><table class="nd-table"><thead><tr><th>Objective</th><th>Salary</th><th>Sum of means</th><th>Sim. mean</th><th>p10</th><th>Median</th><th>p90</th><th>Shared with mean</th></tr></thead><tbody>${rows}</tbody></table></div>
    <p class="small nd-muted">${_ndEsc(c.note || "")} * = not proven optimal (time limit).</p></details>`;
}

function _ndLineups() {
  const r = _ND.res || {};
  if (!_ND.lineups.length) return _ndCompare() + _ND_HAND;
  const s = _ND.slate;
  const byId = {};
  for (const p of s.players || []) { byId[p.id] = { p, cpt: false }; if (p.cpt_id) byId[p.cpt_id] = { p, cpt: true }; }
  // A sum of each player's own quantile is not the lineup's quantile: teammates' big nights rarely coincide (the
  // simulator's shot competition sums to zero), so a "ceiling" sum overstates the lineup's p90 and ignores which
  // players move together (an outside review, 2026-12-03). Ranking by the lineup's own simulated p90 is a new
  // objective and waits for a registered test on real NBA slates; until then the note says what the sum is.
  const qNote = r.objective && r.objective !== "mean" && r.objective !== "value"
    ? `A sum of each player's own ${_ndEsc(r.objective)} figure is not the lineup's own: compare the "Simulated" line under each lineup, which is. ` : "";
  const mmNote = r.minutes_model === "headroom" ? `<b class="nd-q">Built on the newer minutes model (unproven).</b> ` : "";
  let h = `<h3 class="nd-h3">Lineups</h3><p class="small nd-muted">${mmNote}${r.labels ? _ndEsc(r.labels.objective) + ". " : ""}${qNote}${r.sequential ? _ndEsc(r.labels.portfolio) + ". " : ""}Ownership is not modelled yet; nothing here is an estimate of a contest finish.</p>`;
  h += `<div class="nd-ctl"><button type="button" class="primary" data-nd="export">Export ${_ND.lineups.length} for DraftKings upload</button><span class="small nd-muted">Every lineup is re-checked against the salary file before the file is written.</span></div>`;
  if (_ND.keptTs) h += `<p class="small nd-kept">The lineup${_ND.lineups.length === 1 ? "" : "s"} last on this page, from ${_ndMT(_ND.keptTs)}, with your confirmations: kept in this browser until the slate's last game starts.</p>`;
  // his saved lineups of this slate: a few on screen each say who differs, a portfolio says it once
  const mineAll = _ndMine(), few = _ND.lineups.length <= 3, others = _ND.lineups.filter((_l, i) => _ndOther(i, mineAll)).length;
  if (!few && others) {
    const yours = _ND.lineups.map((_l, i) => i).filter((i) => _ND.lineups[i].some(Boolean) && !_ndOther(i, mineAll)).map((i) => `#${i + 1}`);
    h += `<div class="small nd-notmine" role="status"><b class="nd-q">${yours.length ? `Only ${yours.join(", ")} ${yours.length === 1 ? "is a lineup" : "are lineups"} you saved` : `None of these ${_ND.lineups.length} is a lineup you saved`}.</b> Yours ${mineAll.length === 1 ? "has" : "have"} not changed.
      <button type="button" class="track-mini" data-nd="opensaved" data-id="${_ndEsc(mineAll[0].id)}">Open my ${mineAll.length === 1 ? "saved lineup" : "newest saved lineup"}</button></div>`;
  }
  if (r.concentration && r.concentration.entries >= 3) {
    const c = r.concentration;
    h += `<p class="small">Most used: ${c.players.slice(0, 6).map((x) => `${_ndEsc(x.name)} ${x.n}/${c.entries}`).join(" · ")}${c.flags.length ? ` <span class="nd-q">${c.flags.map(_ndEsc).join(" · ")}</span>` : ""}</p>`;
  }
  h += _ndRestrictions(r) + _ndPortfolio(r) + _ndCompare();
  _ND.lineups.forEach((ids, i) => {
    const lu = (r.lineups || [])[i] || {};
    const ck = _ND.checks[i];
    const built = !!lu.lineup;
    const edited = built && lu.lineup.some((x, k) => x.id !== ids[k]);
    let sal = 0, pts = 0, filled = 0;
    const cells = ids.map((id, k) => {
      const hit = byId[id];
      const slot = (s.rules.slots || [])[k];
      const pickHere = _ND.edit && _ND.edit.i === i && _ND.edit.k === k ? _ndReplaceSelect(slot, ids) : "";
      const editBtn = `<button type="button" class="pk-btn" data-nd="edit" data-i="${i}" data-k="${k}" title="Swap this player">✎</button>`;
      if (!id) return `<tr><td>${_ndEsc(slot)}</td><td class="nd-muted">empty${pickHere}</td><td></td><td></td><td>${editBtn}</td></tr>`;
      if (!hit) return `<tr><td>${_ndEsc(slot)}</td><td class="nd-out">id ${_ndEsc(id)} is not in this file${pickHere}</td><td></td><td></td><td>${editBtn}</td></tr>`;
      const p = hit.p, salary = hit.cpt ? p.cpt_salary : p.salary, mult = hit.cpt ? 1.5 : 1;
      sal += salary || 0;
      if (p.mean != null) pts += p.mean * mult;
      filled += 1;
      const opts = _ND.edit && _ND.edit.i === i && _ND.edit.k === k ? _ndReplaceSelect(slot, ids) : "";
      const pc = _ND.confirmed.includes(p.id);
      const gateHtml = p.avail === "out" ? ` · <span class="nd-out">${_ndEsc((p.gate || {}).flag || "OUT")}</span>`
        : p.avail === "confirm" ? ` · <span class="${pc ? "nd-ok" : "nd-q"}">${_ndEsc((p.gate || {}).flag || "unconfirmed")}</span> <button type="button" class="pk-btn nd-conf${pc ? " pk-on" : ""}" data-nd="confirm" data-id="${_ndEsc(p.id)}" data-cpt="${_ndEsc(p.cpt_id || "")}" title="${_ndEsc((p.gate || {}).reason || "")}">${pc ? "confirmed" : "confirm"}</button>` : "";
      return `<tr><td>${_ndEsc(slot)}</td><td>${_ndEsc(p.name)}<span class="nd-pos">${_ndEsc(p.team)} · ${_ndMT(p.start_ts)}${gateHtml}</span>${opts}</td>
        <td>${_ndMoney(salary)}</td><td>${_ndNum(p.mean == null ? null : p.mean * mult)}</td>
        <td><button type="button" class="pk-btn" data-nd="edit" data-i="${i}" data-k="${k}" title="Swap this player">✎</button></td></tr>`;
    }).join("");
    // a built lineup carries its spread; one typed or edited by hand gets it from Check, on the same worlds (7.4)
    const sObj = built && !edited ? lu.simulated : (ck && ck.simulated) || null;
    const sim = sObj ? `<div class="small">Simulated (${Number(sObj.n_worlds).toLocaleString()} worlds${built && !edited ? "" : ", your lineup as checked"}): mean ${_ndNum(sObj.mean)}, p10 ${_ndNum(sObj.p10)}, p25 ${_ndNum(sObj.p25)}, median ${_ndNum(sObj.p50)}, p90 ${_ndNum(sObj.p90)}, p95 ${_ndNum(sObj.p95)}</div>` : "";
    const whyHtml = built && !edited && lu.explain ? `<ul class="nd-why small">${lu.explain.map((x) => `<li>${_ndEsc(x)}</li>`).join("")}</ul>` : "";
    const objTxt = lu.objective === "mean" ? "" : ` · ${_ndEsc(lu.objective)} ${_ndNum(lu.objective_value, 2)}`;
    // his saved copy of it: the button says whether what is on screen is what is saved
    const mine = _ndSavedOf(i), same = !!mine && JSON.stringify(mine.ids) === JSON.stringify(ids), sv = _ND.saving[i] || {};
    if (same) _ND.from[i] = mine.id;
    const saveBtn = `<button type="button" class="track-mini nd-save${same ? " pk-on" : mine || _ndOther(i, mineAll) ? " nd-unsaved" : ""}" data-nd="save" data-i="${i}" title="Keep this lineup on the site: it is in Saved lineups at the top after the page reloads, on any device"${sv.busy ? " disabled" : ""}>${sv.busy ? "Saving…" : same ? "✓ Saved" : mine ? "Save change" : _ndOther(i, mineAll) ? "Not saved · Save" : "☆ Save"}</button>`;
    const saveErr = sv.error ? `<div class="small nd-swap nd-q" role="status">Not saved: ${_ndEsc(sv.error)}</div>` : "";
    const head = !built ? (same ? `saved` : _ND.keptTs ? `kept` : `by hand`) : edited ? `edited by you` : `${lu.proven ? "proven optimal" : "NOT proven optimal (time limit)"}${objTxt}`;
    const check = ck ? (ck.errors && ck.errors.length ? `<p class="nd-msg neg small">${ck.errors.map(_ndEsc).join(" · ")}</p>` : `<p class="small nd-ok">Legal under DraftKings' rules${ck.warnings && ck.warnings.length ? `: ${ck.warnings.map(_ndEsc).join(" · ")}` : ""}.</p>`) : "";
    // what is left under the cap, at both ends of the lineup (the owner reads it while swapping on a phone, 12.1)
    const cap = (s.rules || {}).cap || 50000, left = cap - sal;
    const capTxt = `${_ndMoney(sal)} <span class="${left < 0 ? "nd-out" : "nd-muted"}">(${left < 0 ? `${_ndMoney(-left)} over` : `${_ndMoney(left)} left`})</span>`;
    const foot = `<tr class="nd-lutot"><td>Total</td><td>${filled} of ${ids.length} filled</td><td>${capTxt}</td><td>${_ndNum(pts)}</td><td></td></tr>`;
    // the table under it may have moved since: the lineup's own mean is the one it was built on, the same men's now beside
    // it. One he edited, swapped or typed has only the table's: until 2026-12-22 its head kept the built lineup's mean
    const nowTxt = built && !edited && lu.sum_mean != null && filled === ids.length && Math.abs(pts - lu.sum_mean) >= 0.05
      ? ` when built, <b>${_ndNum(pts)}</b> on the table now` : "";
    h += `<div class="matchup-card nd-lu"><div class="nd-luhead"><b>#${i + 1}</b> ${head} · ${capTxt} · mean ${_ndNum(built && !edited ? lu.sum_mean : filled ? pts : null)}${nowTxt}
      <button type="button" class="track-mini" data-nd="check" data-i="${i}">Check</button>${s.rules.late_swap ? `<button type="button" class="track-mini" data-nd="swap" data-i="${i}" title="After a game has started: keep the players who have started where they are and choose the rest again">Late swap</button>` : ""}${saveBtn}<button type="button" class="track-mini nd-rm" data-nd="rmlu" data-i="${i}" aria-label="Remove lineup #${i + 1} from this page" title="Take this lineup off the page. A lineup you saved stays in Saved lineups at the top">✕</button></div>${saveErr}${few || _ND.swap[i] ? _ndNotMine(i, mineAll) : ""}${_ndSwapBox(i)}
      <div class="nd-scroll"><table class="nd-table nd-lutable"><tbody>${cells}${foot}</tbody></table></div>${check}${sim}${whyHtml}</div>`;
  });
  return h + _ND_HAND;
}

// The portfolio diagnostics (nba_dfs.portfolio_report; the handoff's 5.1 and 5.5): exposure by team and game, every
// pair's shared players and the share of each lineup's projection they carry, the lineups' simulated correlation, the
// best-of-portfolio over the shared worlds, and what changed since the last build. Display only: it moves no lineup,
// and the worlds are the model's, not a contest (no field, ownership or payout).
function _ndPortfolio(r) {
  const p = r.portfolio;
  if (!p || !p.entries || p.entries < 2) return "";
  const sm = p.summary || {};
  const pc = (x) => (x == null ? "–" : `${Number(x).toFixed(1)}%`);
  const chips = (rows, key) => rows.slice(0, 10).map((x) => `<span class="chip">${_ndEsc(x[key])} ${x.entries}/${p.entries} · ${_ndNum(x.players_avg, 2)} a lineup</span>`).join(" ");
  let h = `<details class="nd-port"><summary class="small"><b>Portfolio diagnostics</b>: ${p.entries} lineups share ${_ndNum(sm.mean_shared, 2)} players a pair on average (most ${sm.max_shared})${sm.mean_corr != null ? `; simulated correlation ${_ndNum(sm.mean_corr, 2)} on average (highest ${_ndNum(sm.max_corr, 2)})` : ""}</summary>`;
  if (p.warnings && p.warnings.length) h += `<p class="small nd-q">${p.warnings.map(_ndEsc).join(" · ")}</p>`;
  h += `<p class="small">Teams: ${chips(p.teams || [], "team")}</p><p class="small">Games: ${chips(p.games || [], "game")}</p>`;
  const rows = (p.pairs || []).map((x) => `<tr><td>#${x.a} · #${x.b}</td><td>${x.shared_n}</td><td>${pc(x.shared_pct_a)}</td><td>${pc(x.shared_pct_b)}</td><td>${x.corr == null ? "–" : _ndNum(x.corr, 2)}</td><td class="nd-names">${(x.shared || []).map(_ndEsc).join(", ")}</td></tr>`).join("");
  h += `<p class="small nd-muted">${p.pairs_every ? "Every pair" : `The ${(p.pairs || []).length} most-shared of ${p.pairs_total} pairs`}: the players two lineups share, the share of EACH lineup's projected mean they carry${sm.corr_lineups ? `, and how the two lineups' simulated scores move together (the first ${sm.corr_lineups} lineups, ${Number(sm.corr_worlds || 0).toLocaleString()} worlds)` : " (no simulated worlds with this projection: no correlation)"}.</p>`;
  h += `<div class="nd-scroll"><table class="nd-table"><thead><tr><th>Pair</th><th>Shared</th><th>% of first</th><th>% of second</th><th>Corr.</th><th>Players</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  const o = p.outcomes;
  if (o) h += `<p class="small">Best of the first ${o.lineups} lineups in each of ${Number(o.n_worlds).toLocaleString()} simulated worlds: mean ${_ndNum(o.mean)}, p10 ${_ndNum(o.p10)}, median ${_ndNum(o.p50)}, p90 ${_ndNum(o.p90)}, p99 ${_ndNum(o.p99)}. Share of worlds each is the best: ${o.best_share.map((x, i) => `#${i + 1} ${x}%`).join(" · ")}. <span class="nd-muted">${_ndEsc(o.label)}.</span></p>`;
  const prev = _ND.prevExpo;
  const cur = r.concentration;
  if (prev && cur) {
    const now = Object.fromEntries((cur.players || []).map((x) => [x.name, x.n]));
    const names = new Set([...Object.keys(prev.players), ...Object.keys(now)]);
    const ch = [...names].map((nm) => [nm, prev.players[nm] || 0, now[nm] || 0]).filter((x) => x[1] / prev.n !== x[2] / cur.entries)
      .sort((a, b) => Math.abs(b[2] / cur.entries - b[1] / prev.n) - Math.abs(a[2] / cur.entries - a[1] / prev.n)).slice(0, 12);
    h += `<p class="small">Since the last build (${prev.n} lineups): ${ch.length ? ch.map((x) => `${_ndEsc(x[0])} ${x[1]}/${prev.n} → ${x[2]}/${cur.entries}`).join(" · ") : "no player's exposure changed"}.</p>`;
  }
  return h + "</details>";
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
  const find = s.mode === "showdown" ? "" : `<input type="search" data-nd="find" class="nd-find-q" placeholder="or find any player by name" autocomplete="off"/><div class="nd-findres"></div>`;
  return `<select data-nd="replace" class="nd-replace"><option value="">swap in…</option>${opts.join("")}</select>${find}`;
}

// Late swap and edits, by NAME (the handoff's 4.2; on 2026-12-15 the owner could not find Julian Strawther because he
// was looking under a slot Strawther cannot take). Any player, whatever the slot: his eligible slots, why he cannot go
// where you looked, and the legal arrangement that makes room when one exists -- players whose game has started keep
// their slots, nobody moves to a slot DraftKings' file does not list for him, and nothing is offered over the cap. Classic
// only (in a showdown every player may take every slot).
function _ndArrange(slots, men, fixed) {
  // men: [{id, slots: [...], cur: slot index or -1, start}] ; fixed: {man index: slot index}. Every legal
  // assignment of the men to the slots, the one with the FEWEST moves first, then the most later-game flexibility
  // (a later start in UTIL, then G/F -- 4.3), as {slotIndex: manIndex}, or null.
  const flex = (sl) => (sl === "UTIL" ? 3 : sl === "G" || sl === "F" ? 2 : 1);
  // an empty slot (a lineup started by hand) is a null man: nobody to place there (Opus's review)
  const order = men.map((_, i) => i).filter((i) => men[i]).sort((a, b) => men[a].slots.length - men[b].slots.length);
  let best = null, bestKey = null;
  const used = new Array(slots.length).fill(-1);
  const rank = men.map((m) => (m && m.start) || 0);
  function go(k) {
    if (k === order.length) {
      let moves = 0, fl = 0;
      used.forEach((mi, si) => { if (mi === -1) return; if (men[mi].cur !== si) moves += 1; fl += flex(slots[si]) * rank[mi]; });
      const key = [moves, -fl];
      if (!bestKey || key[0] < bestKey[0] || (key[0] === bestKey[0] && key[1] < bestKey[1])) { bestKey = key; best = used.slice(); }
      return;
    }
    const mi = order[k];
    const cand = fixed[mi] != null ? [fixed[mi]] : slots.map((_, si) => si);
    for (const si of cand) {
      if (used[si] !== -1 || !men[mi].slots.includes(slots[si])) continue;
      used[si] = mi; go(k + 1); used[si] = -1;
    }
  }
  go(0);
  return best;
}

function _ndFind(el, inp) {
  const box = inp.nextElementSibling;
  const e = _ND.edit, s = _ND.slate;
  if (!box || !e || !s) return;
  const q = inp.value.trim().toLowerCase();
  if (q.length < 2) { box.innerHTML = ""; return; }
  const ids = _ND.lineups[e.i], slots = s.rules.slots || [];
  const byId = Object.fromEntries((s.players || []).map((p) => [p.id, p]));
  const nowS = Date.now() / 1000;
  const startedP = (p) => p && p.start_ts != null && p.start_ts <= nowS;
  const hits = (s.players || []).filter((p) => p.name.toLowerCase().includes(q) && !ids.includes(p.id)).slice(0, 8);
  box.innerHTML = hits.length ? hits.map((p) => {
    const elig = (p.slots || []).join("/");
    const head = `<b>${_ndEsc(p.name)}</b> ${_ndEsc(p.team)} · ${_ndMoney(p.salary)} · ${_ndNum(p.mean)} · eligible ${_ndEsc(elig)}`;
    if (p.avail === "out") return `<div class="small">${head} · <span class="nd-out">OUT: never enters a lineup</span></div>`;
    if (startedP(p)) return `<div class="small">${head} · <span class="nd-q">his game has started: he cannot be swapped in</span></div>`;
    const out = byId[ids[e.k]];
    if (out && startedP(out)) return `<div class="small">${head} · <span class="nd-q">${_ndEsc(out.name)}'s game has started: that slot is locked</span></div>`;
    const sal = ids.reduce((t, id, k) => t + (k === e.k || !byId[id] ? 0 : byId[id].salary), 0) + p.salary;
    if (sal > 50000) return `<div class="small">${head} · <span class="nd-q">over the cap by ${_ndMoney(sal - 50000)}: not legal</span></div>`;
    const men = ids.map((id, k) => (k === e.k ? { id: p.id, slots: p.slots || [], cur: -1, start: p.start_ts } : !id ? null : { id, slots: (byId[id] || {}).slots || [], cur: k, start: (byId[id] || {}).start_ts }));
    const fixed = {};
    men.forEach((m, k) => { if (m && k !== e.k && startedP(byId[m.id])) fixed[k] = k; });
    const arr = _ndArrange(slots, men, fixed);
    if (!arr) return `<div class="small">${head} · <span class="nd-q">cannot fit: not eligible at ${_ndEsc(slots[e.k])}${Object.keys(fixed).length ? ", and with the started players fixed" : ""} no arrangement frees one of his slots</span></div>`;
    const moved = arr.map((mi, si) => [mi, si]).filter(([mi, si]) => mi !== -1 && men[mi].cur !== si && mi !== e.k).map(([mi, si]) => `${(byId[men[mi].id] || {}).name || ""} → ${slots[si]}`);   // raw: escaped once below
    const at = slots[arr.indexOf(e.k)];
    const how = moved.length ? `rearranged: ${p.name} → ${at}; ${moved.join(", ")}` : `at ${at}`;
    return `<div class="small">${head} · <button type="button" class="track-mini" data-nd="arrange" data-arr="${_ndEsc(arr.map((mi) => (mi === -1 ? "" : men[mi].id)).join(","))}">Put him in ${_ndEsc(how)}</button></div>`;
  }).join("") : `<div class="small nd-muted">No player in this file matches.</div>`;
}
