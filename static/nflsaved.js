// The owner's saved NFL Classic lineups and their Late swap (2026-12-22; saved_lineups.py, nfl_lateswap.py). The owner,
// after the NBA page's: "Would this feature be useful in nfl for classic? I can save the lineup I do then hit late swap
// ... Yes go for it we need it". The box stands above the builder on the NFL page's DFS view: ☆ Save on any classic
// lineup below (the sheet's, the tournament board's, one he typed) keeps it on the site, so it is there after the phone
// drops the page and on the computer too. One tap brings it back with everyone's status, kickoff and projection as they
// stand, and what late swap would do. Vigil never touches the DraftKings entry. No inline handlers; every string escaped.
const _NS_SLOTS = ["QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "DST"];
const _NS = { el: null, list: null, listTs: 0, watch: null, open: false, lu: null, ans: null, opt: null, all: false, saving: {}, reg: {}, as: {}, seq: 0 };

function _nsEsc(x) {
  return String(x == null ? "" : x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function _nsMT(ts) {
  if (!ts) return "–";
  return new Date(ts * 1000).toLocaleString("en-US", { timeZone: "America/Denver", weekday: "short", hour: "numeric", minute: "2-digit" }) + " MT";
}
function _nsMoney(v) { return v == null || !isFinite(v) ? "–" : "$" + Number(v).toLocaleString("en-US"); }
function _nsPts(v) { return v == null || !isFinite(v) ? "–" : Number(v).toFixed(1); }
async function _nsJSON(url, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  try {
    const r = await fetch(url, opt);
    try { return await r.json(); } catch (e) { return { error: `the server answered ${Number(r.status)}` }; }
  } catch (e) { return { error: "could not reach the site" }; }
}

// ---- the list ------------------------------------------------------------------------------------------------------
function nflSavedShow(el) {
  if (!el) return;
  if (!_NS.el) {
    _NS.el = el;
    el.addEventListener("click", _nsClick);
    document.addEventListener("click", _nsSaveClick);          // ☆ Save sits on lineups all over the page
    setInterval(() => { if (!document.hidden && el.offsetParent && _ndWatchPast(_NS.watch)) _nsLoad(); }, 60000);
  }
  _nsDraw();
  if (!Array.isArray(_NS.list) || Date.now() - _NS.listTs > 60000) _nsLoad().then(_nsAsked); else _nsAsked();
}
// The link in a late-swap email (#nfl/dfs/<the lineup's id>): that lineup on the card, Late swap already asked.
function _nsAsked() {
  const ask = typeof _askedLineup === "undefined" ? null : _askedLineup;
  if (!ask || ask.page !== "nfl" || !Array.isArray(_NS.list)) return;
  _askedLineup = null;
  _nsOpen(ask.id);
}
async function _nsCall(body) {
  const d = await _nsJSON("/api/nfl/dfs/saved", body);
  if (!d.error && Array.isArray(d.lineups)) { _NS.list = d.lineups; _NS.listTs = Date.now(); _NS.watch = d.watch || null; }
  return d;
}
async function _nsLoad() {
  const d = await _nsCall();
  if (d.error) _NS.list = { error: d.error };
  _nsDraw(); _nsMarks();
}
function _nsRows() { return Array.isArray(_NS.list) ? _NS.list : []; }

// ---- ☆ Save on a lineup ----------------------------------------------------------------------------------------------
// `where` and `i` name the lineup's place on the page; its players are kept beside the button's own key, so a board
// redrawn under it never saves another lineup.
function _nsKey(dg, lineup) { return `${dg}|${(lineup || []).map((p) => p.name).sort().join("|")}`; }
// ... or the one it was just saved as: a board can spell a name another way than DraftKings, whose spelling the list keeps
function _nsSavedAs(key) { return _nsRows().find((r) => _nsKey(r.dg, r.players) === key || r.id === _NS.as[key]) || null; }
// What the button says. The sheet's own lineup beside one he saved off the same slate says it is not that one (on the NBA
// page a rebuilt lineup passed for the saved one, 2026-12-23); a board's rows are choices, not his.
function _nsWord(id, r) {
  if (_nsSavedAs(r.key)) return ["✓ Saved", " pk-on"];
  return id.startsWith("sheet:") && _nsRows().some((x) => String(x.dg) === String(r.dg)) ? ["Not saved · Save", " nd-unsaved"] : ["☆ Save", ""];
}
function nflSaveBtn(where, i, dg, lineup) {
  const slots = (lineup || []).map((p) => p.slot).sort().join();
  if (!dg || slots !== _NS_SLOTS.slice().sort().join()) return "";         // Classic only, and never a half lineup
  const id = `${where}:${i}`, key = _nsKey(dg, lineup);
  _NS.reg[id] = { dg, key, lineup: lineup.map((p) => ({ slot: p.slot, name: p.name, team: p.team || "" })) };
  return ` <button type="button" class="pk-btn ns-save${_nsWord(id, _NS.reg[id])[1]}" data-nsave="${_nsEsc(id)}" title="Keep this lineup in Saved lineups at the top of this page, for Late swap">${_nsWord(id, _NS.reg[id])[0]}</button><span class="small nd-q ns-err"></span>`;
}
function _nsMarks() {
  for (const b of document.querySelectorAll("[data-nsave]")) {
    const r = _NS.reg[b.dataset.nsave];
    if (!r || b.disabled) continue;
    const [word, cls] = _nsWord(b.dataset.nsave, r);
    for (const c of ["pk-on", "nd-unsaved"]) b.classList.toggle(c, cls === ` ${c}`);
    b.textContent = word;
  }
}
async function _nsSaveClick(ev) {
  const b = ev.target.closest && ev.target.closest("[data-nsave]");
  const r = b && _NS.reg[b.dataset.nsave];
  if (!r || b.disabled) return;
  const err = b.nextElementSibling && b.nextElementSibling.classList.contains("ns-err") ? b.nextElementSibling : null;
  b.disabled = true; b.textContent = "Saving…"; if (err) err.textContent = "";
  const d = await _nsCall({ action: "save", dg: r.dg, lineup: r.lineup });
  b.disabled = false;
  if (d.id) _NS.as[r.key] = d.id;
  if (d.error && err) err.textContent = ` Not saved: ${d.error}`;
  _nsMarks(); _nsDraw();
}

// ---- one saved lineup --------------------------------------------------------------------------------------------------
function _nsAsNow() {
  return _NS.lu.ids.map((id, i) => ({ slot: _NS_SLOTS[i], id, name: _NS.lu.names[i], team: "" }));
}
async function _nsAsk() {
  const seq = ++_NS.seq;
  _NS.ans = { busy: true, was: _NS.ans && _NS.ans.rows ? _NS.ans : (_NS.ans || {}).was }; _NS.opt = null; _nsDraw();
  const d = await _nsJSON("/api/nfl/dfs/lateswap", { dg: _NS.lu.dg, lineup: _nsAsNow() });
  if (seq !== _NS.seq) return;                       // another lineup, or a second tap, meanwhile
  _NS.ans = d;
  if (d.rows) _NS.lu.names = d.rows.map((r) => r.name);
  _nsDraw();
}
function _nsOpen(id) {
  const r = _nsRows().find((x) => x.id === id);
  if (!r) return;
  const names = r.players.map((p) => p.name);
  _NS.lu = { id: r.id, dg: r.dg, ids: r.ids.slice(), names, ts: r.ts, games: r.games, from: { ids: r.ids.slice(), names } };
  _NS.ans = null; _NS.open = false; _NS.saving = {};
  _nsAsk();
  const c = _NS.el.querySelector(".ns-card");
  if (c) c.scrollIntoView({ block: "start" });
}
// He takes a change: the lineup on the card is the new one, and its own answer is asked for on the newest statuses. What
// differs from the lineup he opened stays on the card until he closes it, because each is still his to do on DraftKings.
function _nsTake(ids, names) {
  _NS.lu.ids = ids.slice(); _NS.lu.names = names.slice();
  _nsAsk();
}
function _nsDiff() {
  const lu = _NS.lu;
  return lu.ids.map((id, i) => (id === lu.from.ids[i] ? null : { slot: _NS_SLOTS[i], out: lu.from.names[i], in: lu.names[i] })).filter(Boolean);
}
async function _nsSaveChange() {
  const lu = _NS.lu;
  _NS.saving = { busy: true }; _nsDraw();
  const d = await _nsCall({ action: "save", dg: lu.dg, lineup: _nsAsNow(), replace: lu.id });
  if (_NS.lu !== lu) return;
  _NS.saving = d.error ? { error: d.error } : {};
  if (!d.error) lu.id = d.id;
  _nsDraw(); _nsMarks();
}

// What late swap says, in this order: who is out and the best legal replacement; what more projection the open spots
// could hold, and whether that is worth a change; the FLEX before kickoff; and when to look again.
function _nsAnswer() {
  const a = _NS.ans, line = (cls, t) => `<p class="ns-line ${cls || ""}">${t}</p>`;
  const use = (k) => ` <button type="button" class="track-mini" data-ns="use" data-k="${k}">Use it</button>`;
  let h = "";
  const done = _nsDiff(), kept = _nsRows().find((r) => r.id === _NS.lu.id);
  if (done.length) {
    h += line("nd-ok", `Changed here: ${_ndMoves(done, "the same players in other spots")}. Now make the same change in your DraftKings entry: Vigil never touches it.${kept && JSON.stringify(kept.ids) !== JSON.stringify(_NS.lu.ids) ? " Tap Save change to keep this version." : ""}`);
  }
  if (!a) return h;
  if (a.busy) return h + line("nd-muted", "Late swap: reading DraftKings' statuses and the newest projections…");
  if (a.error) return h + line("nd-q", `Late swap: ${_nsEsc(a.error)}`);
  const open = a.rows.filter((r) => !r.locked), out = open.filter((r) => r.out);
  h += line("", `<b>Late swap</b> · ${a.locked ? `${a.locked} of 9 locked` : "no game in this lineup has started"}${open.length ? "" : ": every game has started, so nothing can be swapped"}.`);
  if (out.length) {
    const who = out.map((r) => `<b>${_nsEsc(r.name)}</b> is out (${_nsEsc(r.out)})`).join("; ");
    if (a.fix && !a.fix.none) {
      const lost = a.fix.stack[0] < a.stack[0] || a.fix.stack[1] < a.stack[1];
      h += line("nd-out", `${who}. Best replacement: ${_ndMoves(a.fix.changes)}.${use("fix")}${!a.fix.proven ? " The search ran out of time, so a better one may exist: check ⇄ too." : lost ? " No legal lineup keeps your whole stack." : ""}`);
    } else h += line("nd-out", a.fix && !a.fix.proven ? `${who}. The search ran out of time: pick a replacement with ⇄ below.` : `${who}, and no legal lineup fits a replacement under the cap.`);
  } else if (open.length) h += line("nd-ok", `Nobody in your open spots is listed out, as of ${_nsMT(a.read.status_ts)}.`);
  const old = Math.round((a.now - a.read.status_ts) / 60);
  if (open.length && old >= 10) h += line("nd-q", `DraftKings' statuses here are ${old} minutes old: DraftKings refused the site and your PC passed them on. Check your open players on DraftKings, or tap Late swap again in a minute.`);
  const b = a.better;
  if (b && !b.none && b.worth) {
    h += line("", `${out.length ? "Or go further" : "More projected points"}: <b>+${_nsPts(b.gain)}</b>. ${_ndMoves(b.changes)}.${use("better")}${a.stack[0] ? " Your quarterback and his stack stay." : ""}`);
  } else if (b && !b.none) {
    h += line("nd-muted", `The best other change adds only ${_nsPts(b.gain)} projected points. Leave it: projections miss by far more than that.`);
  } else if (b) h += line("nd-muted", "Your other open spots already hold the best projections left.");
  if (a.arrange) {
    h += line("", `Before kickoff, put <b>${_nsEsc(a.arrange.name)}</b> (${_nsMT(a.arrange.start_ts)}) in FLEX: a back or a receiver can replace whoever plays last there. ${_ndMoves(a.arrange.changes, "They trade spots")}.${use("arrange")}`);
  }
  const q = open.filter((r) => r.questionable && !r.out);
  const next = open.map((r) => r.start_ts - a.inactives_s).filter((t) => t > a.now).sort((x, y) => x - y)[0];
  if (q.length) h += line("nd-q", `Questionable: ${q.map((r) => `${_nsEsc(r.name)} (${_nsMT(r.start_ts)})`).join(", ")}.`);
  if (next) h += line("", `Look again after <b>${_nsMT(next)}</b>, when the inactive list for ${_nsEsc([...new Set(open.filter((r) => r.start_ts - a.inactives_s === next).map((r) => r.team))].join(" and "))}'s game comes out.`);
  const nop = open.filter((r) => r.no_proj && !r.out);
  if (nop.length) h += line("nd-q", `No projection found for ${nop.map((r) => _nsEsc(r.name)).join(", ")}: check on DraftKings that they are playing.`);
  if (a.read.gate !== "ok") h += line("nd-q", "The depth charts could not be read just now: check that anyone new is a starter.");
  return h + line("nd-muted", `DraftKings' statuses read ${_nsMT(a.read.status_ts)}${a.read.status_via === "pc-relay" ? " through your PC" : ""} · Sleeper's projections read ${_nsMT(a.read.lines_ts)}. Projections are not results.`);
}
function _nsTable() {
  const a = _NS.ans || {}, rows = a.rows || (a.was || {}).rows;
  if (!rows) return `<p class="small">${_NS.lu.names.map((n, i) => `${_NS_SLOTS[i]} ${_nsEsc(n)}`).join(" · ")}</p>`;
  const live = !!a.rows;
  return `<div class="nd-scroll"><table class="nd-table nd-lutable"><tbody>${rows.map((r, i) => {
    const st = r.locked ? " · 🔒 locked" : r.out ? ` · <span class="nd-out">OUT</span>` : r.questionable ? ` · <span class="nd-q">QUESTIONABLE</span>` : r.no_proj ? ` · <span class="nd-q">no projection</span>` : "";
    const btn = live && !r.locked && (r.options || []).length ? `<button type="button" class="pk-btn${_NS.opt === i ? " pk-on" : ""}" data-ns="opt" data-i="${i}" aria-expanded="${_NS.opt === i}" title="Other players for this spot">⇄</button>` : "";
    let h = `<tr><td>${_nsEsc(r.slot)}</td><td>${_nsEsc(r.name)}<span class="nd-pos">${_nsEsc(r.team)} · ${_nsMT(r.start_ts)}${st}</span></td><td>${_nsMoney(r.salary)}</td><td>${_nsPts(r.proj)}</td><td>${btn}</td></tr>`;
    if (live && _NS.opt === i) {
      const list = _NS.all ? r.options : r.options.slice(0, 8);
      h += `<tr class="ns-opts"><td colspan="5"><p class="small nd-muted">Up to ${_nsMoney(r.room)} for this spot, best projection first.</p>${list.map((o) => `<button type="button" class="ns-opt" data-ns="pick" data-i="${i}" data-id="${_nsEsc(o.id)}"><b>${_nsEsc(o.name)}</b> <span class="nd-pos">${_nsEsc(o.pos)} ${_nsEsc(o.team)} · ${_nsMT(o.start_ts)} · ${_nsMoney(o.salary)}${o.stack ? " · in your stack's game" : ""}${o.questionable ? ` · <span class="nd-q">QUESTIONABLE</span>` : ""}${o.deep ? ` · <span class="nd-q">not a starter on the depth chart</span>` : ""}</span><span class="ns-pts">${_nsPts(o.proj)}</span></button>`).join("")}${r.options.length > list.length ? `<button type="button" class="track-mini" data-ns="all">All ${r.options.length}</button>` : ""}</td></tr>`;
    }
    return h;
  }).join("")}<tr class="nd-lutot"><td>Total</td><td></td><td>${_nsMoney(rows.reduce((t, r) => t + r.salary, 0))}</td><td>${_nsPts(rows.reduce((t, r) => t + (r.proj || 0), 0))}</td><td></td></tr></tbody></table></div>`;
}
function _nsDraw() {
  const el = _NS.el, all = _NS.list;
  if (!el) return;
  let h = "";
  if (all && all.error) h += `<p class="small nd-q">Your saved lineups could not be read: ${_nsEsc(all.error)} <button type="button" class="track-mini" data-ns="reload">Try again</button></p>`;
  else if (all && !all.length) h += `<p class="small nd-muted">★ Saved lineups: none yet. Tap ☆ Save on a classic lineup below to keep it here for Late swap.</p>`;
  else if (all) {
    const open = !_NS.lu || _NS.open, head = `★ Saved lineups (${all.length})`, last = (n) => n.split(" ").slice(1).join(" ") || n;
    const rows = !open ? "" : `<ul>${all.map((r) => `<li><button type="button" class="nd-savopen" data-ns="open" data-id="${_nsEsc(r.id)}"><b>${_nsMT(r.ts)}</b> · ${Number(r.games)}-game classic · ${_nsMoney(r.salary)}${r.over ? ` <span class="nd-q">· every game has started</span>` : ` · first game ${_nsMT(r.first_ts)}${r.look && r.look.act ? ` <span class="nd-q">· Late swap found a change</span>` : ""}`}<span class="nd-pos">${r.players.map((p) => _nsEsc(last(p.name))).join(", ")}</span></button><button type="button" class="pk-btn" data-ns="del" data-id="${_nsEsc(r.id)}" title="Delete this saved lineup">✕</button></li>`).join("")}</ul>`;
    h += `<div class="nd-saved">${_NS.lu ? `<button type="button" class="track-mini" data-ns="toggle" aria-expanded="${open}">${head} ${open ? "▴" : "▾"}</button>` : `<b class="small">${head}</b>`}${open ? ` <span class="small nd-muted">Tap one to bring it back.</span>` : ""}${rows}${_ndWatchLine(_NS.watch, all)}</div>`;
  }
  if (_NS.lu) {
    const mine = _nsRows().find((r) => r.id === _NS.lu.id), same = !!mine && JSON.stringify(mine.ids) === JSON.stringify(_NS.lu.ids), sv = _NS.saving;
    h += `<div class="matchup-card nd-lu ns-card"><div class="nd-luhead"><b>Your lineup</b> saved ${_nsMT((mine || _NS.lu).ts)} · ${Number(_NS.lu.games)}-game classic
      <button type="button" class="track-mini" data-ns="ask"${(_NS.ans || {}).busy ? " disabled" : ""}>Late swap</button><button type="button" class="track-mini nd-save${same ? " pk-on" : mine ? " nd-unsaved" : ""}" data-ns="save"${sv.busy ? " disabled" : ""}>${sv.busy ? "Saving…" : same ? "✓ Saved" : mine ? "Save change" : "☆ Save"}</button><button type="button" class="track-mini" data-ns="close">Close</button></div>
      ${sv.error ? `<p class="ns-line nd-q" role="status">Not saved: ${_nsEsc(sv.error)}</p>` : ""}<div class="ns-ans" role="status">${_nsAnswer()}</div>${_nsTable()}</div>`;
  }
  el.innerHTML = h;
}
function _nsClick(ev) {
  const b = ev.target.closest("[data-ns]");
  if (!b) return;
  const act = b.dataset.ns, i = Number(b.dataset.i), a = _NS.ans || {};
  if (act === "open") _nsOpen(b.dataset.id);
  else if (act === "ask") _nsAsk();
  else if (act === "reload") _nsLoad();
  else if (act === "toggle") { _NS.open = !_NS.open; _nsDraw(); }
  else if (act === "close") { _NS.lu = null; _NS.ans = null; _NS.seq++; _nsDraw(); }
  else if (act === "save") _nsSaveChange();
  else if (act === "opt") { _NS.opt = _NS.opt === i ? null : i; _NS.all = false; _nsDraw(); }
  else if (act === "all") { _NS.all = true; _nsDraw(); }
  else if (act === "use" && a.rows && a[b.dataset.k]) _nsTake(a[b.dataset.k].ids, a[b.dataset.k].names);
  else if (act === "pick" && a.rows) {
    const o = (a.rows[i].options || []).find((x) => x.id === b.dataset.id);
    const nm = Object.fromEntries(a.rows.map((r) => [r.id, r.name]));
    if (o) _nsTake(a.rows[i].plans[o.pos].map((x) => (x === null ? o.id : x)), a.rows[i].plans[o.pos].map((x) => (x === null ? o.name : nm[x])));
  } else if (act === "del") {
    if (!confirm("Delete this saved lineup?")) return;
    _nsCall({ action: "delete", id: b.dataset.id }).then((d) => {
      if (d.error) _NS.list = { error: `it was not deleted: ${d.error}` };
      _nsDraw(); _nsMarks();
    });
  }
}
