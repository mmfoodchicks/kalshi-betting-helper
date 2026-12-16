"use strict";
// The NBA contest center card (2026-12-16; nba_contest.py, /api/nba/contest; the NBA page's DFS view). It draws what
// the PC kept of the owner's DraftKings standings exports -- anonymous competitor rows, no handle, no entry id -- and
// nothing else: every figure on it is the route's, none is worked out here beyond picking which block to show.
//   * ONE address is ever asked: /api/nba/contest (GET the list or one contest; POST the owner's PASTED box score,
//     laid over the export for that one answer and stored nowhere). No score is fetched from anywhere.
//   * The card always says WHOSE numbers it shows: the export as of its download time, or the owner's pasted box
//     with the source and time he typed.
//   * A rank is EXACT or RECONSTRUCTED, with the assumption in words. The cash line is "unknown" without
//     DraftKings' payout table. Nearby competitors get scenario arithmetic only -- never a chance of being caught.
//   * Each player's pregame figure is the one FROZEN before his tip (nba_prelock), with its kind beside it; the live
//     finishing projection is not modelled and never shows a number.
// One delegated listener per mount, no inline handlers, every string from the server or the owner escaped (_ncEsc).
const _NC = { list: null, cid: "", view: null, range: "10", busy: false, msg: "", bad: false, gen: 0,
  box: { text: "", source: "", at: "" }, orig: {}, sent: null };
const _NC_API = "/api/nba/contest";
const _NC_RANGES = ["10", "25", "50"];
const _NC_MARKS = [["first", "1st place"], ["top10", "top 10"], ["top100", "top 100"], ["top1pct", "top 1%"],
  ["cash", "the cash line"]];

function _ncEsc(x) {
  return String(x == null ? "" : x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function _ncNum(v, d) { return v == null || !isFinite(v) ? "–" : Number(v).toFixed(d == null ? 2 : d); }
function _ncInt(v) { return v == null || !isFinite(v) ? "–" : Number(v).toLocaleString("en-US"); }
function _ncSigned(v) { return v == null || !isFinite(v) ? "–" : (v > 0 ? "+" : "") + Number(v).toFixed(2); }
function _ncMoney(v) {
  return v == null || !isFinite(v) ? "–" : "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
// An epoch in the owner's time (Mountain), with the day.
function _ncMT(ts) {
  if (!ts || !isFinite(ts)) return "–";
  return new Date(ts * 1000).toLocaleString("en-US", { timeZone: "America/Denver", weekday: "short", month: "short",
    day: "numeric", hour: "numeric", minute: "2-digit" }) + " MT";
}

function nbaContestShow(el) {
  if (!el) return;
  if (!el.dataset.ready) {
    el.dataset.ready = "1";
    el.addEventListener("click", (ev) => _ncClick(el, ev));
    el.addEventListener("change", (ev) => _ncChange(el, ev));
    el.addEventListener("input", (ev) => _ncInput(ev));
  }
  if (_NC.list == null && !_NC.busy) _ncLoadList(el); else _ncDraw(el);
}

async function _ncAsk(body) {
  // the one address this card asks (GET: the list, or ?cid= one contest; POST: the pasted box for one answer)
  const url = body ? _NC_API : (_NC.cid ? `${_NC_API}?cid=${encodeURIComponent(_NC.cid)}` : _NC_API);
  const opt = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const r = await fetch(url, opt);
  let d = null;
  try { d = await r.json(); } catch (e) { d = null; }
  if (!r.ok || !d) throw new Error((d && d.error) || `the contest center did not answer (${r.status})`);
  return d;
}

async function _ncLoadList(el) {
  const gen = ++_NC.gen;
  _NC.busy = true; _NC.msg = ""; _NC.bad = false; _ncDraw(el);
  try {
    const keep = _NC.cid;
    _NC.cid = "";
    const d = await _ncAsk(null);
    if (gen !== _NC.gen) return;
    _NC.list = d.contests || [];
    _NC.cid = _NC.list.some((c) => String(c.contest_id) === keep) ? keep : (_NC.list[0] ? String(_NC.list[0].contest_id) : "");
  } catch (e) {
    if (gen !== _NC.gen) return;
    _NC.list = _NC.list || []; _NC.msg = String(e.message || e); _NC.bad = true;
  }
  _NC.busy = false;
  if (_NC.cid) return _ncLoadContest(el, null);
  _ncDraw(el);
}

// One contest: the export's own figures (body null), or the owner's pasted box / original lineups laid over.
async function _ncLoadContest(el, body) {
  const gen = ++_NC.gen;
  _NC.busy = true; _NC.msg = ""; _NC.bad = false; _ncDraw(el);
  try {
    const d = await _ncAsk(body);
    if (gen !== _NC.gen) return;
    _NC.view = d; _NC.sent = body;
    if (d.error) { _NC.msg = d.error; _NC.bad = true; }
  } catch (e) {
    if (gen !== _NC.gen) return;
    _NC.msg = String(e.message || e); _NC.bad = true;
  }
  _NC.busy = false;
  _ncDraw(el);
}

function _ncBody(withBox) {
  const b = { cid: _NC.cid };
  if (withBox && _NC.box.text.trim()) {
    b.box = _NC.box.text; b.source = _NC.box.source.trim(); b.source_ts = _NC.box.at.trim();
  }
  const orig = {};
  for (const k of Object.keys(_NC.orig)) {
    const names = String(_NC.orig[k] || "").split(/\n+/).map((s) => s.trim()).filter(Boolean);
    if (names.length) orig[k] = names;
  }
  if (Object.keys(orig).length) b.original = orig;
  return (b.box || b.original) ? b : null;
}

function _ncClick(el, ev) {
  const t = ev.target.closest("[data-nc]");
  if (!t || !el.contains(t)) return;
  const a = t.dataset.nc;
  if (a === "refresh") { _NC.view = null; _ncLoadList(el); }
  else if (a === "box") {
    if (!_NC.box.text.trim()) { _NC.msg = "Paste the box score first."; _NC.bad = true; _ncDraw(el); return; }
    if (!_NC.box.source.trim() || !_NC.box.at.trim()) {
      _NC.msg = "Say where the box score is from and its time: the card shows both beside every figure."; _NC.bad = true;
      _ncDraw(el); return;
    }
    _ncLoadContest(el, _ncBody(true));
  } else if (a === "export") { _ncLoadContest(el, _ncBody(false)); }
  else if (a === "orig") { _ncLoadContest(el, _ncBody(!!(_NC.sent && _NC.sent.box))); }
}

function _ncChange(el, ev) {
  const t = ev.target.closest("[data-nc]");
  if (!t) return;
  if (t.dataset.nc === "pick") { _NC.cid = t.value; _NC.view = null; _NC.orig = {}; _ncLoadContest(el, null); }
  else if (t.dataset.nc === "range") { _NC.range = t.value; _ncDraw(el); }
}

function _ncInput(ev) {
  const t = ev.target.closest("[data-nc]");
  if (!t) return;
  const a = t.dataset.nc;
  if (a === "boxtext") _NC.box.text = t.value;
  else if (a === "boxsrc") _NC.box.source = t.value;
  else if (a === "boxat") _NC.box.at = t.value;
  else if (a === "origtext") _NC.orig[t.dataset.entry] = t.value;
}

// Whose numbers the card shows, in words (the route's `figures`).
function _ncWhose(v) {
  const f = v.figures || {};
  const exp = `export downloaded ${_ncMT(f.export_ts)}`;
  if (f.whose === "box") {
    return `<b>Figures shown: your pasted box</b>, source <b>${_ncEsc(f.source || "not given")}</b> at <b>${_ncEsc(f.source_ts || "no time given")}</b>`
      + ` (${_ncInt(f.matched)} player(s) matched), laid over the ${exp}. Shown once, stored nowhere.`;
  }
  return `<b>Figures shown: export as of ${_ncMT(f.export_ts)}</b> (DraftKings' own points at the download; nothing newer is read).`;
}

function _ncRankKind(st) {
  if (st.rank_kind === "EXACT") {
    return `<p class="small"><b class="nd-ok">EXACT rank</b>: every lineup in the export is visible and every player has a score, so the ranks are DraftKings' tie rule on these figures.</p>`;
  }
  const w = st.why_not_exact || {};
  const bits = [];
  if (w.entries_with_hidden_slots) bits.push(`${_ncInt(w.entries_with_hidden_slots)} entries with ${_ncInt(w.hidden_slots)} hidden slot(s)`);
  if (w.n_players_without_a_score) bits.push(`${_ncInt(w.n_players_without_a_score)} player(s) without a score`);
  if (w.unreadable_lineups) bits.push(`${_ncInt(w.unreadable_lineups)} unreadable lineup(s)`);
  if ((w.scores_off_the_quarter_lattice || []).length) bits.push(`${w.scores_off_the_quarter_lattice.length} score(s) off DraftKings' quarter-point scale`);
  return `<p class="small"><b class="nd-q">RECONSTRUCTED rank</b>, not DraftKings' final word. Assumption: ${_ncEsc(st.assumption)}.`
    + `${bits.length ? ` Why: ${bits.map(_ncEsc).join("; ")}.` : ""}</p>`;
}

function _ncGaps(m, st) {
  let h = `<div class="nd-scroll"><table class="nd-table nc-table"><thead><tr><th>To reach</th><th>Its points</th><th>You need</th></tr></thead><tbody>`;
  const marks = (st.field || {}).marks || {};
  for (const [k, lab] of _NC_MARKS) {
    const g = (m.gaps || {})[k];
    if (k === "cash" && !m.cash_line_known) {
      h += `<tr><td>${lab}</td><td colspan="2" class="nc-left">${_ncEsc((st.field || {}).cash_line || "unknown: no payout table")}</td></tr>`;
      continue;
    }
    h += `<tr><td>${lab}</td><td>${_ncNum(marks[k])}</td><td>${g == null ? "–" : g === 0 ? "there now" : "+" + _ncNum(g)}</td></tr>`;
  }
  return h + `</tbody></table></div>`;
}

// 3.6: each player's pre-lock projection beside the points in this answer. The live finishing column never holds a
// number: the route sends none and the cell is the route's own sentence.
function _ncProjection(pe, pr) {
  if (!pe) return "";
  const kinds = pr.kinds || {};
  let h = `<h4 class="nc-h">Original projection vs so far</h4>`;
  h += `<div class="nd-scroll"><table class="nd-table nc-table"><thead><tr><th>Slot</th><th>Player</th><th>Pregame</th><th>Made</th><th>Kind</th><th>Actual</th><th>Diff</th><th>Live finish</th></tr></thead><tbody>`;
  for (const r of pe.players || []) {
    const kind = kinds[r.kind] || r.kind || "";
    h += `<tr><td>${_ncEsc(r.slot)}</td><td>${r.player == null ? `<i>hidden</i>` : _ncEsc(r.player)}</td>`
      + `<td>${r.projected == null ? "–" : _ncNum(r.projected)}</td>`
      + `<td>${r.made_ts ? _ncMT(r.made_ts) : "–"}</td>`
      + `<td class="nc-left">${_ncEsc(kind)}${r.why && r.kind === "none" && r.why !== kind ? ` <span class="nd-muted">(${_ncEsc(r.why)})</span>` : ""}</td>`
      + `<td>${r.actual == null ? "–" : _ncNum(r.actual)}</td><td>${_ncSigned(r.diff)}</td>`
      + `<td class="nc-left nd-muted" data-nc-live="1">not modelled</td></tr>`;
  }
  h += `</tbody></table></div>`;
  if (pe.with_projection) {
    h += `<p class="small">Over the ${_ncInt(pe.with_projection)} player(s) with a pre-lock projection and a score here: projected <b>${_ncNum(pe.projected)}</b>, actual <b>${_ncNum(pe.actual)}</b>, difference <b>${_ncSigned(pe.diff)}</b>`
      + `${pe.without_projection ? ` · ${_ncInt(pe.without_projection)} player(s) have no frozen projection and are left out of these sums` : ""}`
      + `${pe.made_ts ? ` · projections made ${_ncMT(pe.made_ts[0])}${pe.made_ts[1] !== pe.made_ts[0] ? " to " + _ncMT(pe.made_ts[1]) : ""}` : ""}.</p>`;
    if ((pe.moved_most || []).length) {
      h += `<p class="small">Moved the gap most: ${pe.moved_most.map((x) => `${_ncEsc(x.player)} ${_ncSigned(x.diff)}`).join(" · ")}.</p>`;
    }
  } else {
    h += `<p class="small nd-muted">No frozen projection for this lineup${pr.note ? `: ${_ncEsc(pr.note)}` : ""}.</p>`;
  }
  h += `<p class="small nd-muted">Live finishing projection: ${_ncEsc(pr.live_finish_note || "not modelled")}. Nothing here extrapolates a game in progress.</p>`;
  return h;
}

function _ncHidden(g) {
  const hs = g.hidden_slots || {};
  const keys = Object.keys(hs);
  if (!keys.length) return "";
  return keys.map((k) => `${_ncInt(hs[k])} with ${k === "no lineup" ? "no lineup" : `${k} hidden`}`).join(", ");
}

function _ncGroup(g, title, behind) {
  if (!g) return "";
  let h = `<h4 class="nc-h">${title}: ${_ncInt(g.entries)} entr${g.entries === 1 ? "y" : "ies"}</h4>`;
  if (!g.entries) return h;
  const tr = g.time_remaining_vs_mine || {};
  h += `<p class="small">Players remaining (slots DraftKings still hides): ${_ncEsc(_ncHidden(g)) || "–"}. `
    + `DraftKings' time remaining against yours: ${["more", "equal", "fewer", "unknown"].filter((k) => tr[k]).map((k) => `${_ncInt(tr[k])} ${k}`).join(", ") || "–"}.</p>`;
  h += `<div class="nd-scroll"><table class="nd-table nc-table"><thead><tr><th>Points</th><th>Entries</th><th>${behind ? "Needs to tie" : "Leads you by"}</th><th>Hidden</th><th>Per hidden player</th><th>DK time left</th></tr></thead><tbody>`;
  for (const r of g.closest || []) {
    const need = behind ? r.to_tie : r.lead;
    h += `<tr><td>${_ncNum(r.points)}</td><td>${_ncInt(r.entries)}</td><td>${need == null ? "–" : _ncNum(need)}</td>`
      + `<td>${r.hidden_slots == null ? "no lineup" : r.hidden_slots}</td>`
      + `<td>${behind ? (r.no_hidden_players_left ? "none left hidden" : r.per_hidden_player == null ? "–" : _ncNum(r.per_hidden_player)) : "–"}</td>`
      + `<td>${r.time_remaining == null ? "–" : _ncEsc(r.time_remaining)}</td></tr>`;
  }
  h += `</tbody></table></div>`;
  if ((g.closest || []).length < g.entries) h += `<p class="small nd-muted">The ${_ncInt((g.closest || []).length)} distinct lineups nearest your score are listed.</p>`;
  if ((g.ownership || []).length) {
    h += `<p class="small">Held among these ${_ncInt(g.entries)}: ${g.ownership.map((o) => `${_ncEsc(o.player)} ${_ncNum(o.pct, 1)}%`).join(" · ")}.</p>`;
  }
  return h;
}

function _ncFinal(fe, v) {
  if (!fe) return "";
  let h = `<h4 class="nc-h">Final result</h4><p class="small">`;
  h += `Final points <b>${_ncNum(fe.points)}</b>, rank <b>${_ncInt(fe.rank)}</b> of ${_ncInt(fe.field)}${fe.tied_with ? ` (tied with ${_ncInt(fe.tied_with)})` : ""} · ${_ncEsc(fe.rank_kind)}. `;
  if (fe.prize == null) h += `Payout: <b>${_ncEsc(fe.payout_note || "unknown")}</b>. `;
  else {
    h += `Prize <b>${_ncMoney(fe.prize)}</b>${fe.tied_with ? " (the tied places' prizes split evenly)" : ""}`
      + `${fe.entry_fee != null ? `, entry fee ${_ncMoney(fe.entry_fee)}, net <b>${_ncMoney(fe.net)}</b>` : ", entry fee unknown"}. `;
  }
  h += `Exact duplicates of this lineup in the field: <b>${fe.duplicates == null ? "–" : _ncInt(fe.duplicates)}</b>.</p>`;
  h += `<p class="small nd-muted">${_ncEsc(fe.money || "")}</p>`;
  const p = fe.projection || {};
  h += p.points != null
    ? `<p class="small">Original projection ${_ncNum(p.points)} against the final ${_ncNum(fe.points)}: error <b>${_ncSigned(p.error)}</b>${p.made_ts ? ` (earliest projection made ${_ncMT(p.made_ts)})` : ""}.</p>`
    : `<p class="small nd-muted">Whole-lineup projection error: not given (${_ncEsc(p.why || "no projection")}); the per-player table above has what was kept.</p>`;
  const ls = fe.late_swap || {};
  h += ls.original_points != null
    ? `<p class="small">Late swap: your original lineup would have scored <b>${_ncNum(ls.original_points)}</b> (rank ${_ncInt(ls.original_rank)}); the swap changed your score by <b>${_ncSigned(ls.change)}</b>. ${_ncEsc(ls.note || "")}</p>`
    : `<p class="small nd-muted">Late swap: ${_ncEsc(ls.why || "not calculable")}.</p>`;
  const key = String(fe.entry);
  h += `<details class="nd-settings"><summary>Give this entry's original lineup (for the late-swap comparison)</summary>`
    + `<label class="nd-paste">One player a line, in slot order${v.snapshot && v.snapshot.kind === "showdown" ? " (captain first)" : ""}:`
    + `<textarea rows="4" data-nc="origtext" data-entry="${_ncEsc(key)}" spellcheck="false">${_ncEsc(_NC.orig[key] || "")}</textarea></label>`
    + `<button type="button" class="btn" data-nc="orig">Compare</button></details>`;
  return h;
}

function _ncEntry(m, i, v) {
  const st = v.standing;
  const pe = ((v.projection || {}).entries || [])[i];
  const fe = v.final_grade ? (v.final_grade.entries || [])[i] : null;
  let h = `<details class="nc-entry"${i === 0 ? " open" : ""}><summary><b>Entry ${_ncInt(m.entry)}${m.of ? "/" + _ncInt(m.of) : ""}</b> · ${_ncNum(m.points)} pts · rank ${_ncInt(m.rank)} of ${_ncInt(m.field)}`
    + `${m.tied_with ? ` (tied with ${_ncInt(m.tied_with)})` : ""}${m.beats_pct == null ? "" : ` · ahead of ${_ncNum(m.beats_pct, 2)}% of the field`}</summary>`;
  if (m.hidden_slots) h += `<p class="small nd-q">${_ncInt(m.hidden_slots)} of your own slots are still hidden in this export.</p>`;
  h += _ncGaps(m, st);
  h += _ncProjection(pe, v.projection || {});
  h += _ncFinal(fe, v);
  h += _ncGroup(m.ahead, "Ahead of you", false);
  h += `<label class="nc-range">Behind you, within <select data-nc="range">${_NC_RANGES.map((r) => `<option value="${r}"${r === _NC.range ? " selected" : ""}>${r} points</option>`).join("")}</select></label>`;
  h += _ncGroup((m.behind || {})[_NC.range], `Within ${_NC.range} points behind you`, true);
  return h + `</details>`;
}

function _ncPaste(v) {
  const usingBox = (v.figures || {}).whose === "box";
  const b = v.box;
  let h = `<details class="nd-settings nc-paste"${usingBox ? " open" : ""}><summary>Rescore with a box score you paste</summary>`;
  h += `<p class="small nd-muted">Paste lines such as <i>Player, 24 pts, 8 reb, 5 ast</i> or a table with a header row. It is laid over the export for this one answer and stored nowhere. Vigil reads no live score itself.</p>`;
  h += `<label class="nd-paste">The box score:<textarea rows="5" data-nc="boxtext" spellcheck="false">${_ncEsc(_NC.box.text)}</textarea></label>`;
  h += `<div class="nd-ctl"><label>Source <input type="text" data-nc="boxsrc" maxlength="40" placeholder="where you read it" value="${_ncEsc(_NC.box.source)}"></label>`
    + `<label>Source time <input type="text" data-nc="boxat" maxlength="40" placeholder="e.g. 8:42 PM MT" value="${_ncEsc(_NC.box.at)}"></label>`
    + `<button type="button" class="btn" data-nc="box">Rescore</button>`
    + `${usingBox ? `<button type="button" class="btn" data-nc="export">Back to the export's figures</button>` : ""}</div>`;
  if (b) {
    h += `<p class="small">Read ${_ncInt(b.read)} line(s); ${_ncInt(b.matched)} matched a player of this contest`
      + `${(b.unread || []).length ? ` · not read: ${b.unread.map(_ncEsc).join(" | ")}` : ""}`
      + `${(b.not_in_this_contest || []).length ? ` · not in this contest: ${b.not_in_this_contest.map(_ncEsc).join(", ")}` : ""}.</p>`;
  }
  return h + `</details>`;
}

function _ncOwnership(v) {
  const rows = v.ownership_table || [];
  if (!rows.length) return "";
  const n = (v.snapshot || {}).entries || 0;
  let h = `<details class="nd-settings"><summary>Field ownership (the export's own player table)</summary><div class="nd-scroll"><table class="nd-table nc-table"><thead><tr><th>Player</th><th>Slot</th><th>Drafted</th><th>DK points</th></tr></thead><tbody>`;
  for (const r of rows.slice(0, 60)) {
    for (const s of Object.keys(r.slots || {})) {
      const pct = r.slots[s];
      h += `<tr><td>${_ncEsc(r.player)}</td><td>${_ncEsc(s)}</td><td>${pct == null ? "–" : (100 * pct).toFixed(2) + "%"}</td><td>${r.fpts == null ? "–" : _ncNum(r.fpts)}</td></tr>`;
    }
  }
  return h + `</tbody></table></div><p class="small nd-muted">DraftKings' %Drafted column as exported, of ${_ncInt(n)} entries.</p></details>`;
}

function _ncContest(v) {
  if (!v) return "";
  if (!v.found) return `<p class="nd-msg neg">${_ncEsc(v.why || "No snapshot of that contest.")}</p>`;
  const st = v.standing || {};
  const sn = v.snapshot || {};
  const c = v.contest || {};
  let h = `<p class="nd-head small"><b>${_ncEsc(c.name || `Contest ${v.contest_id}`)}</b> · ${sn.final ? `<b>FINAL</b>` : `<b class="nd-q">LIVE</b>`} · ${_ncEsc(sn.kind || "")} · ${_ncInt(sn.entries)} entries · ${_ncInt((v.history || []).length)} snapshot(s) kept</p>`;
  h += `<p class="small nc-whose">${_ncWhose(v)}</p>`;
  h += _ncRankKind(st);
  if (!(st.mine || []).length) {
    h += `<p class="nd-msg">None of your entries were found in this export (your DraftKings username is matched on the PC only and is never sent here).</p>`;
  }
  (st.mine || []).forEach((m, i) => { h += _ncEntry(m, i, v); });
  if ((st.mine || []).length) {
    h += `<p class="small nd-muted">${_ncEsc(st.probability || "")}. ${_ncEsc(st.time_note || "")}</p>`;
    h += `<p class="small nd-muted">Process, not outcome: ${_ncEsc((v.projection || {}).process_note || "")}.</p>`;
  }
  h += _ncPaste(v);
  h += _ncOwnership(v);
  if ((v.history || []).length > 1) {
    h += `<details class="nd-settings"><summary>Snapshots of this contest</summary><ul class="small">`
      + v.history.map((x) => `<li>${_ncMT(x.file_ts)} · ${x.final ? "final" : "live"} · ${_ncInt(x.entries)} entries`
        + `${(x.mine || []).length ? ` · yours: ${x.mine.map((y) => `rank ${_ncInt(y.rank)} (${_ncNum(y.points)})`).join(", ")}` : ""}</li>`).join("")
      + `</ul></details>`;
  }
  return h;
}

function _ncDraw(el) {
  const body = el.querySelector(".nc-body");
  if (!body) return;
  const open = {};
  body.querySelectorAll("details").forEach((d, i) => { open[i] = d.open; });
  const had = !!body.querySelector("details");
  const focus = document.activeElement && body.contains(document.activeElement) ? document.activeElement.dataset.nc : null;
  const list = _NC.list || [];
  let h = `<div class="nd-ctl">`;
  if (list.length) {
    h += `<label class="nd-slate">Contest <select data-nc="pick">${list.map((c) => `<option value="${_ncEsc(c.contest_id)}"${String(c.contest_id) === _NC.cid ? " selected" : ""}>`
      + `${_ncEsc(c.name || `Contest ${c.contest_id}`)} · ${c.final ? "final" : "live"} · ${_ncInt(c.entries)} entries · ${_ncMT(c.file_ts)}</option>`).join("")}</select></label>`;
  }
  h += `<button type="button" class="btn" data-nc="refresh"${_NC.busy ? " disabled" : ""}>${_NC.busy ? "Reading…" : "Refresh"}</button></div>`;
  if (_NC.msg) h += `<p class="nd-msg${_NC.bad ? " neg" : ""}">${_ncEsc(_NC.msg)}</p>`;
  if (_NC.list && !list.length && !_NC.bad) {
    h += `<p class="nd-msg">No contest yet. Download a contest's standings from DraftKings (the ZIP or CSV, live or final) into <b>pc-standings-nba</b> on the PC; the PC keeps an anonymous snapshot and it appears here within about a minute.</p>`;
  }
  h += _ncContest(_NC.view);
  body.innerHTML = h;
  if (had) body.querySelectorAll("details").forEach((d, i) => { if (i in open) d.open = open[i]; });
  if (focus && focus !== "refresh") {
    const f = body.querySelector(`[data-nc="${focus}"]`);
    if (f && typeof f.focus === "function") f.focus();
  }
}
