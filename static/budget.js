// The owner's budget on the DFS view (2026-12-03; budget.py, the owner's section 18). A weekly and a per-slate limit
// he types, kept on the server; this week's REAL money the app has a record of (the bet log, and his DraftKings
// exports) summed against it; PAPER apart and never counted. DISPLAYED, never enforced: Vigil places nothing.
//
// The warning sits beside every Build and every entries count on this view: the lineup sheet's (its lineups and
// entry $ boxes, under Run), Build on the PC, and the tournament board's portfolio sizes. vigilBudgetCheck is
// budget.check line for line (a guard runs both on the same cases). Its lines state amounts only: nothing here
// suggests entering more, or less, or anything after a result. No inline handlers; every server string escaped;
// the week is the server's, in Mountain time.
let _vbState = null;
let _vbMsg = "", _vbBad = false, _vbWired = false, _vbOpen = false;

function _vbEsc(x) {
  return String(x == null ? "" : x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
// Whole cents, half up (budget._cents), and the server's own print of them (budget.usd).
function _vbCents(x) { return Math.floor(Number(x) * 100 + 0.5); }
function _vbUsd(c) { return (c < 0 ? "-$" : "$") + (Math.abs(c) / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
function _vbEntries(n) { return `${n} entr${n === 1 ? "y" : "ies"}`; }

// budget.check, line for line.
function vigilBudgetCheck(weekly, perSlate, spent, n, fee) {
  const w = weekly == null ? null : _vbCents(weekly);
  const ps = perSlate == null ? null : _vbCents(perSlate);
  const sp = _vbCents(spent || 0);
  const nn = n != null && parseInt(n, 10) > 0 ? parseInt(n, 10) : null;
  const fc = fee != null && Number(fee) > 0 ? _vbCents(fee) : null;
  const planned = nn && fc ? nn * fc : null;
  if (w == null && ps == null) return { level: "none", lines: [], planned: planned == null ? null : planned / 100 };
  let over = false;
  const lines = [];
  if (w != null && sp >= w) {
    over = true;
    lines.push(`This week's recorded real entries (${_vbUsd(sp)}) have reached your weekly budget (${_vbUsd(w)}).`);
  }
  if (planned != null && ps != null && planned > ps) {
    over = true;
    lines.push(`${_vbEntries(nn)} at ${_vbUsd(fc)} is ${_vbUsd(planned)}, over your per-slate budget (${_vbUsd(ps)}).`);
  }
  if (planned != null && w != null && sp < w && sp + planned > w) {
    over = true;
    lines.push(`${_vbEntries(nn)} at ${_vbUsd(fc)} is ${_vbUsd(planned)}; with this week's ${_vbUsd(sp)} that is ${_vbUsd(sp + planned)}, over your weekly budget (${_vbUsd(w)}).`);
  }
  if (!over) {
    const bits = [];
    if (planned != null) bits.push(`${_vbEntries(nn)} at ${_vbUsd(fc)} is ${_vbUsd(planned)}`);
    bits.push(w != null ? `this week ${_vbUsd(sp)} of ${_vbUsd(w)}` : `per-slate budget ${_vbUsd(ps)}`);
    const s = bits.join(" · ") + ".";
    lines.push(s[0].toUpperCase() + s.slice(1));
  }
  return { level: over ? "over" : "ok", lines, planned: planned == null ? null : planned / 100 };
}

function _vbM(x, kind) {
  const s = _vbUsd(_vbCents(x));
  return typeof vigilMoney === "function" ? vigilMoney(s, kind) : _vbEsc(s);
}
function _vbSigned(x, kind) {
  const c = _vbCents(x), s = (c > 0 ? "+" : "") + _vbUsd(c);
  return typeof vigilMoney === "function" ? vigilMoney(s, kind) : _vbEsc(s);
}
function _vbT(kind) { return typeof vigilMoneyTag === "function" ? vigilMoneyTag(kind) : ""; }

// One note beside a Build or an entries count: a warning in its own colour, else one muted line, and nothing at all
// while no budget is set.
function _vbSpotInner(n, fee) {
  const b = _vbState;
  if (!b || !b.settings || b.error) return "";
  const r = vigilBudgetCheck(b.settings.weekly, b.settings.per_slate, (b.real || {}).spent, n, fee);
  if (r.level === "none") return "";
  if (r.level === "over") return `<div class="vb-over">⚠ ${_vbT("real")} ${r.lines.map(_vbEsc).join(" ")} <span class="vb-faint">Your own limit, shown here; Vigil places nothing.</span></div>`;
  return `<div class="vb-ok">${_vbT("real")} ${_vbEsc(r.lines.join(" "))}</div>`;
}
// where: "sheet" (reads the lineups and entry $ boxes as they stand), "pc" (Build on the PC: no count), "portfolio".
function vigilBudgetSpot(n, fee, where) {
  const live = where === "sheet" ? _vbSheet() : [n, fee];
  return `<div class="vb-spot small" data-vb-where="${_vbEsc(where)}"${n != null ? ` data-vb-n="${_vbEsc(n)}"` : ""}${fee != null ? ` data-vb-fee="${_vbEsc(fee)}"` : ""}>${_vbSpotInner(live[0], live[1])}</div>`;
}
function _vbSheet() {
  const L = document.getElementById("dfsLineups"), E = document.getElementById("dfsEntry");
  return [L ? Number(L.value) : null, E ? Number(E.value) : null];
}
function vigilBudgetPaint() {
  document.querySelectorAll(".vb-spot").forEach((el) => {
    const v = el.dataset.vbWhere === "sheet" ? _vbSheet()
      : [el.dataset.vbN == null ? null : Number(el.dataset.vbN), el.dataset.vbFee == null ? null : Number(el.dataset.vbFee)];
    el.innerHTML = _vbSpotInner(v[0], v[1]);
  });
}

function _vbCard() {
  const b = _vbState;
  if (!b) return `<div class="small vb-faint">Budget: loading…</div>`;
  if (b.error) return `<div class="small vb-faint">Budget unavailable: ${_vbEsc(b.error)}</div>`;
  const s = b.settings || {}, r = b.real || {}, t = r.typed || {}, ex = r.exports || {}, W = b.what || {};
  const p = b.paper || {}, p6 = p.pick6 || {}, cx = p.crypto || {};
  const head = s.weekly != null ? `this week ${_vbM(r.spent, "real")} of ${_vbM(s.weekly, "real")}`
    : s.per_slate != null ? `per slate ${_vbM(s.per_slate, "real")} · this week ${_vbM(r.spent, "real")} recorded` : "no budget set";
  const inp = (f, label, v) => `<label class="small">${label} $<input type="number" inputmode="decimal" min="0" step="1" data-vb-f="${f}" value="${v == null ? "" : _vbEsc(v)}" style="width:84px"/></label>`;
  const form = `<div class="scan-controls ctl-row vb-form">${inp("weekly", "Weekly", s.weekly)}${inp("per_slate", "Per slate", s.per_slate)}<button type="button" class="track-mini" data-vb-act="save">Save</button><button type="button" class="track-mini" data-vb-act="clear">Clear</button></div>
    <div class="small${_vbBad ? " vb-over" : " vb-faint"}">${_vbEsc(_vbMsg)}</div>`;
  const won = ex.contests ? (ex.without_payouts ? `, winnings not known for ${_vbEsc(ex.without_payouts)} of them` : `, winnings ${_vbM(ex.won, "real")}`) : "";
  const net = r.net_settled == null ? `not known yet (a contest without DraftKings' payout table)` : _vbSigned(r.net_settled, "real");
  const left = r.left == null ? "" : ` · left ${_vbM(r.left, "real")}`;
  const unread = (r.unread || []).length ? `<div class="small vb-over">Could not read ${_vbEsc(r.unread.join(" or "))}: the figures above leave it out.</div>` : "";
  const real = `<div class="vb-sec">${_vbT("real")} <b>Spent this week: ${_vbM(r.spent, "real")}</b>${left}
    <div class="small">Bet log: ${_vbEsc(t.n || 0)} typed this week, ${_vbM(t.stake || 0, "real")}, of which DFS ${_vbM(t.dfs_stake || 0, "real")}${t.open ? ` (${_vbEsc(t.open)} still open)` : ""}. DraftKings exports: ${_vbEsc(ex.contests || 0)} contest${ex.contests === 1 ? "" : "s"} starting this week, ${_vbEsc(ex.entries || 0)} entries, fees ${_vbM(ex.fees || 0, "real")}${won}. DFS counted from ${r.dfs_source === "exports" ? "your exports" : "the bet log"} (${_vbM(r.dfs_spent || 0, "real")}).${ex.undated ? ` ${_vbEsc(ex.undated)} exported contest${ex.undated === 1 ? " has" : "s have"} no readable start and ${ex.undated === 1 ? "is" : "are"} counted in no week: what is left may read high.` : ""}</div>
    <div class="small">Settled so far this week: ${net}.</div>
    <div class="small vb-faint">${_vbEsc(W.rule || "")} ${_vbEsc(W.left || "")}</div>${unread}</div>`;
  const pnl = p6.settled_pnl ? `, settled ${_vbSigned(p6.settled_pnl, "paper")}` : "";
  const paper = `<div class="vb-sec">${_vbT("paper")} <span class="small">Not money and never counted: Pick 6, ${_vbEsc(p6.entries || 0)} paper entr${p6.entries === 1 ? "y" : "ies"} this week (${_vbM(p6.stake || 0, "paper")} staked${pnl}); crypto, ${_vbEsc(cx.positions || 0)} paper position${cx.positions === 1 ? "" : "s"} (${_vbM(cx.cost || 0, "paper")} bought).</span></div>`;
  return `${vigilBudgetSpot(null, null, "sheet")}
    <details class="matchup-card vb-card" id="dfsBudget"${_vbOpen ? " open" : ""}><summary class="small">💵 Budget · ${head}</summary>
    <div class="small vb-faint">${_vbEsc((b.week || {}).label || "")}</div>${form}${real}${paper}
    <div class="small vb-faint">${_vbEsc(W.per_slate || "")} ${_vbEsc(W.never || "")}</div></details>`;
}
function _vbDraw() {
  const box = document.getElementById("dfsBudgetBox");
  if (box) box.innerHTML = _vbCard();
}

async function _vbSave(clear) {
  const box = document.getElementById("dfsBudgetBox");
  const val = (f) => { const el = box ? box.querySelector(`input[data-vb-f="${f}"]`) : null; return el ? el.value : ""; };
  const body = clear ? { weekly: null, per_slate: null } : { weekly: val("weekly"), per_slate: val("per_slate") };
  try {
    const r = await fetch("/api/budget", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    let d = {};
    try { d = await r.json(); } catch (e) { d = { error: `HTTP ${r.status}` }; }
    if (!r.ok || d.error) { _vbMsg = d.error || `HTTP ${r.status}`; _vbBad = true; } else { _vbState = d; _vbMsg = clear ? "Cleared." : "Saved."; _vbBad = false; }
  } catch (e) { _vbMsg = "Not saved: the server did not answer."; _vbBad = true; }
  _vbDraw();
  vigilBudgetPaint();
}

function _vbWire() {
  if (_vbWired) return;
  const box = document.getElementById("dfsBudgetBox");
  if (!box) return;
  _vbWired = true;
  box.addEventListener("click", (ev) => {
    const b = ev.target.closest ? ev.target.closest("button[data-vb-act]") : null;
    if (b) _vbSave(b.dataset.vbAct === "clear");
  });
  box.addEventListener("toggle", (ev) => { if (ev.target && ev.target.id === "dfsBudget") _vbOpen = ev.target.open; }, true);
  // the sheet's count and fee as they are typed, or as a DraftKings contest fills them
  document.addEventListener("input", (ev) => { if (ev.target && (ev.target.id === "dfsLineups" || ev.target.id === "dfsEntry")) vigilBudgetPaint(); });
}

async function loadVigilBudget() {
  _vbWire();
  try {
    const r = await fetch("/api/budget");
    const d = await r.json();
    _vbState = r.ok && !d.error ? d : { error: d.error || `HTTP ${r.status}` };
  } catch (e) {
    _vbState = { error: "the server did not answer" };
  }
  _vbDraw();
  vigilBudgetPaint();
}
