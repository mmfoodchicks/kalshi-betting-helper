// The Pick 6 quick picker (2026-11-28; pick6_ledger.quote / add_single / singles, pick6_nba.py). The owner: pick a
// player who is playing, the prop, the line, whether DraftKings offers Higher, Lower or both; Vigil gives the
// modeled chance of each side offered and the call (the likelier side, or take / fade against the break-even a
// pick needs); Clear, or Save to the daily list, which grades itself off the box score. Mounted wherever a
// <div class="p6q" data-sport="nfl|nba"> sits (the NFL tab's Pick 6 view, the NBA tab). No inline handlers;
// every string escaped.
const _p6q = {};          // per mount id: state

function _p6qEsc(x) {
  return String(x == null ? "" : x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function _p6qToday() { return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Denver" }).format(new Date()); }
function _p6qPct(p) { return p == null ? "-" : `${(Math.round(p * 1000) / 10).toFixed(1)}%`; }
function _p6qWhen(ts) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString("en-US", { timeZone: "America/Denver", weekday: "short", hour: "numeric", minute: "2-digit" }) + " MT";
}
const _P6Q_LAB = { More: "Higher", Less: "Lower" };
const _P6Q_BE_KEY = "p6q_breakeven";
function _p6qBE() {
  try { const v = parseFloat(localStorage.getItem(_P6Q_BE_KEY)); return isFinite(v) && v >= 1 && v <= 99 ? v : null; } catch (e) { return null; }
}

// Opens (or refreshes) one mount.
function p6qShow(el) {
  if (!el) return;
  const id = el.id;
  if (!_p6q[id]) {
    _p6q[id] = { sport: el.dataset.sport || "nfl", canSwitch: el.dataset.switch === "1", date: _p6qToday(),
      players: [], why: null, player: "", stat: "", line: "", offered: "both", be: _p6qBE(),
      quote: null, msg: "", bad: false, days: [], stats: [], beDefault: 57.7, busy: false, opp: null, oppOpen: true,
      leans: null, leanStat: "" };
    el.addEventListener("click", (ev) => _p6qClick(id, ev));
    el.addEventListener("change", (ev) => _p6qChange(id, ev));
    el.addEventListener("input", (ev) => _p6qInput(id, ev));
  }
  _p6qSwap(id);
  _p6qDraw(id);
  _p6qLoadMeta(id);
  _p6qLoadPlayers(id);
  _p6qLoadList(id);
  _p6qLoadOpp(id);
  _p6qLoadLeans(id);
}
// His record this season on a list row's side of its line (the owner: "the number of games he's gotten under 4
// receptions if it's a point 5 number round up"): a .5 line reads as the whole number past it -- Lower 3.5 is
// "under 4", Higher 3.5 is "4+". app.js's NFL list calls it too.
function p6qRecText(side, line, rec) {
  if (!rec || !rec.n) return "";
  const L = Number(line), half = Math.abs(L - Math.round(L)) > 1e-9, k = half ? Math.ceil(L) : L;
  const what = side === "More" ? (half ? `${k}+` : `over ${k}`) : `under ${k}`;
  return `${what} in ${Number(rec.hit)} of ${Number(rec.n)} games`;
}
// Which sport a mount is on (app.js asks for the NFL tab's, to keep its NFL list hidden while this one says NBA).
function p6qSportOf(id) { return (_p6q[id] || {}).sport; }
// The NFL tab's mount: on NBA its card shows the NBA list and the NFL list below it hides (CSS .p6q-nba).
function _p6qSwap(id) {
  const s = _p6q[id], box = document.getElementById("nflSimBox");
  if (s && s.canSwitch && box) box.classList.toggle("p6q-nba", s.sport === "nba");
}

async function _p6qGet(url) {
  try { const r = await fetch(url); return await r.json(); } catch (e) { return { error: "unavailable" }; }
}
async function _p6qPost(url, body) {
  try {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
    if (!r.ok && !d.error) d.error = `HTTP ${r.status}`;
    return d;
  } catch (e) { return { error: "unavailable" }; }
}

async function _p6qLoadMeta(id) {
  const s = _p6q[id];
  if (s.stats.length) return;
  const d = await _p6qGet("/api/pick6/ledger?limit=1");
  const sp = (d.sports || []).find((x) => x.key === s.sport);
  s.allStats = {};
  for (const x of d.sports || []) s.allStats[x.key] = x.stats || [];
  s.stats = sp ? sp.stats : [];
  _p6qDraw(id);
}
async function _p6qLoadPlayers(id) {
  const s = _p6q[id];
  s.players = []; s.why = "loading who is playing...";
  _p6qDraw(id);
  const want = s.sport + "|" + s.date;
  const d = await _p6qGet(`/api/pick6/players?sport=${encodeURIComponent(s.sport)}&date=${encodeURIComponent(s.date)}`);
  if (s.sport + "|" + s.date !== want) return;          // a slower answer for the previous choice
  s.players = d.players || [];
  s.why = d.error || d.why || null;
  _p6qDraw(id);
}
async function _p6qLoadOpp(id) {
  const s = _p6q[id];
  s.opp = { loading: true, rows: [] };
  _p6qDraw(id);
  const want = s.sport + "|" + s.date;
  const d = await _p6qGet(`/api/opportunity?sport=${encodeURIComponent(s.sport)}&date=${encodeURIComponent(s.date)}`);
  if (s.sport + "|" + s.date !== want) return;          // an answer for a sport or date no longer shown
  s.opp = d.error ? { rows: [], why: d.error } : d;
  _p6qDraw(id);
}
// The NBA list (pick6_nba.leans; the owner, 2026-11-29: "have this list in pick6 change to NBA players"): each
// player's even-split line, the likelier side, Vigil's chance, highest first, games not started.
async function _p6qLoadLeans(id) {
  const s = _p6q[id];
  if (s.sport !== "nba") { s.leans = null; return; }
  s.leans = { loading: true, rows: [] };
  _p6qDraw(id);
  const want = s.sport + "|" + s.date;
  const d = await _p6qGet(`/api/pick6/leans?sport=nba&date=${encodeURIComponent(s.date)}`);
  if (s.sport + "|" + s.date !== want) return;          // an answer for a sport or date no longer shown
  s.leans = d.error ? { rows: [], why: d.error } : d;
  _p6qDraw(id);
}
async function _p6qLoadList(id) {
  const s = _p6q[id];
  const want = s.sport;
  const d = await _p6qGet(`/api/pick6/singles?sport=${encodeURIComponent(s.sport)}&days=14`);
  if (s.sport !== want) return;
  s.days = d.days || [];
  if (d.breakeven_default) s.beDefault = d.breakeven_default;
  _p6qDraw(id);
}

function _p6qPlayer(s) {
  const n = (s.player || "").trim().toLowerCase();
  return s.players.find((p) => (p.name || "").toLowerCase() === n) || null;
}
function _p6qStatsFor(s) {
  const p = _p6qPlayer(s);
  const all = (s.allStats && s.allStats[s.sport]) || s.stats || [];
  if (!p || !p.stats) return all.map((x) => Object.assign({ priced: null }, x));
  return all.map((x) => Object.assign({ priced: Object.prototype.hasOwnProperty.call(p.stats, x.key) }, x));
}

function _p6qForm(id, s) {
  const opts = s.players.map((p) => `<option value="${_p6qEsc(p.name)}">${_p6qEsc(p.pos || "")} ${_p6qEsc(p.team || "")} v ${_p6qEsc(p.opp || "")} · ${_p6qEsc(p.game || "")}${p.start_ts ? " · " + _p6qEsc(_p6qWhen(p.start_ts)) : ""}</option>`).join("");
  const stats = _p6qStatsFor(s);
  const statOpts = [`<option value="">prop type</option>`].concat(stats.map((x) =>
    `<option value="${_p6qEsc(x.key)}"${x.key === s.stat ? " selected" : ""}>${_p6qEsc(x.label)}${x.priced === false ? " (no Vigil figure)" : ""}</option>`)).join("");
  const off = [["both", "Both offered"], ["more", "Higher only"], ["less", "Lower only"]].map(([k, l]) =>
    `<option value="${k}"${s.offered === k ? " selected" : ""}>${l}</option>`).join("");
  const sportSel = s.canSwitch ? `<select data-p6q="sport" aria-label="sport">${["nfl", "nba"].map((k) =>
    `<option value="${k}"${s.sport === k ? " selected" : ""}>${k.toUpperCase()}</option>`).join("")}</select>` : "";
  return `<div class="p6q-form">
    ${sportSel}
    <input type="date" data-p6q="date" value="${_p6qEsc(s.date)}" aria-label="game date"/>
    <input list="${id}-pl" data-p6q="player" value="${_p6qEsc(s.player)}" placeholder="player (type to search)" aria-label="player" autocomplete="off"/>
    <datalist id="${id}-pl">${opts}</datalist>
    <select data-p6q="stat" aria-label="prop type">${statOpts}</select>
    <input type="number" step="0.5" min="0" inputmode="decimal" data-p6q="line" value="${_p6qEsc(s.line)}" placeholder="line, e.g. 15.5" aria-label="line"/>
    <select data-p6q="offered" aria-label="sides offered">${off}</select>
    <label class="small p6q-be">pick needs <input type="number" step="0.1" min="1" max="99" data-p6q="be" value="${_p6qEsc(s.be == null ? s.beDefault : s.be)}" aria-label="break-even percent"/>%</label>
    <button type="button" class="primary" data-p6qact="check"${s.busy ? " disabled" : ""}>Check</button>
    <button type="button" data-p6qact="clear">Clear</button>
  </div>
  <div class="small p6q-hint">${s.why ? _p6qEsc(s.why) : `${s.players.length} players with a Vigil figure on ${_p6qEsc(s.date)} (games not yet started). Anyone can be typed: a player Vigil does not price is saved without a figure and still graded.`}
    The break-even is the chance each pick needs: (1 / the all-correct payout)^(1 / picks), e.g. 2 picks paying 3x needs 57.7%.</div>`;
}

function _p6qResult(id, s) {
  const q = s.quote;
  if (!q) return "";
  const v = q.verdict || {};
  const cls = v.call === "take" ? "pos" : (v.call === "fade" || v.call === "pass") ? "neg" : "";
  const sideRows = ["More", "Less"].filter((k) => q.sides[k]).map((k) => {
    const x = q.sides[k];
    const tie = x.p_tie != null ? ` <span class="small">(exactly the line: ${_p6qPct(x.p_tie)}, a void; ${_p6qEsc(_P6Q_LAB[k])} outright ${_p6qPct(x.p_outright)})</span>` : "";
    const best = v.side === k && v.call === "take" ? " p6q-best" : "";     // green means "take" only
    return `<div class="p6q-side${best}"><b>${_p6qEsc(_P6Q_LAB[k])} ${_p6qEsc(q.line)}</b> <span class="p6q-p">${_p6qPct(x.p)}</span>${tie}
      <button type="button" class="${v.side === k && v.call === "take" ? "primary" : ""}" data-p6qact="save" data-side="${k}">Save ${_p6qEsc(_P6Q_LAB[k])}</button></div>`;
  }).join("");
  const src = Object.values(q.sides).map((x) => x.src).filter(Boolean)[0] || "";
  return `<div class="p6q-result">
    <div class="p6q-head">${_p6qEsc(q.player)} · ${_p6qEsc(q.stat_label)}${q.historical ? " · <i>a past date: no pre-game figure</i>" : ""}</div>
    ${sideRows}
    <div class="p6q-call ${cls}">${_p6qEsc(v.text || "")}</div>
    ${_p6qDeep(q)}
    ${_p6qRecord(q)}
    <div class="small" style="color:var(--muted)">${_p6qEsc(src)}</div>
    ${typeof nflProjLine === "function" ? nflProjLine(q) : ""}
    ${q.caveat ? `<div class="small p6q-caveat">${_p6qEsc(q.caveat)}</div>` : ""}
  </div>`;
}

// The injury-opportunity screen (opportunity.py): who gains from a teammate ruled out, by what the models already
// apply -- NBA the Matchups engine's teammates-out term, NFL Sleeper's projected share against his own recent share.
// "Check" fills the picker with the player and the prop that moved; the owner types DraftKings' line.
const _P6Q_OPP_SHOW = 12;
const _P6Q_OPP_STAT = { pts: "pts", reb: "reb", ast: "ast", fg3m: "tpm", targets: "rec", carries: "rush_yd" };
// A player's status flag (nba_availability.classify via the server: DOUBTFUL, QUESTIONABLE, PROBABLE, STATUS
// UNKNOWN, and stale over an hour old) -- a figure for him assumes he plays.
function _p6qFlag(flag, stale, text) {
  if (!flag && !stale) return "";
  return ` <span class="p6q-flag" title="${_p6qEsc(text || "")}">${_p6qEsc(flag || "STATUS")}${stale ? " · stale" : ""}</span>`;
}
// A projection to one decimal on every NBA screen (the Matchups card prints one; the engine publishes two).
function _p6qProj(x) { return x == null || !isFinite(Number(x)) ? "-" : Number(x).toFixed(1); }
function _p6qOppRow(s, r, i) {
  const what = s.sport === "nba"
    ? (r.boosts || []).map((b) => `+${_p6qEsc(b.delta)} ${_p6qEsc(b.label)}${b.projected != null ? ` (proj ${_p6qEsc(_p6qProj(b.projected))})` : ""}`).join(" · ")
    : (r.moves || []).map((m) => `${_p6qEsc(m.what)} ${_p6qEsc(m.proj)} projected: ${_p6qEsc(m.proj_share)}% of the team's vs ${_p6qEsc(m.recent_share)}% his last ${_p6qEsc(m.window)} games (+${_p6qEsc(m.jump)})`).join(" · ");
  // NBA: which teammates the term COUNTED (in the boost above) and which it did not, with why -- the 2026-12-01
  // Minnesota row named four out beside a boost one of them made. A board built before it said keeps the plain list.
  let outs;
  if (s.sport === "nba" && Array.isArray(r.teammates_counted)) {
    const nc = (r.teammates_not_counted || []).map((c) => `${_p6qEsc(c.name)} <span class="small">(${_p6qEsc(c.status || "")}: ${_p6qEsc(c.why || "")})</span>`).join("; ");
    outs = `Out, counted in this boost: ${r.teammates_counted.length ? r.teammates_counted.map((n) => _p6qEsc(n)).join(", ") : "none"}`
      + (nc ? `</div><div class="small p6q-oppout">Not counted: ${nc}` : "");
  } else {
    outs = "Out: " + (s.sport === "nba"
      ? (r.teammates_out || []).map((n) => _p6qEsc(n)).join(", ")
      : (r.out || []).map((o) => `${_p6qEsc(o.name)} <span class="small">(${_p6qEsc(o.why || "")}${o.recent_tgt_share != null ? `, ${_p6qEsc(o.recent_tgt_share)}% of targets` : ""}${o.recent_car_share != null && o.recent_car_share >= 5 ? `, ${_p6qEsc(o.recent_car_share)}% of carries` : ""})</span>`).join(", "));
  }
  const opp = (r.opp_out || []).length ? `<div class="small p6q-oppout">${_p6qEsc(r.opp)} missing (not modelled): ${(r.opp_out || []).map((n) => _p6qEsc(n)).join(", ")}</div>` : "";
  // a row from a game piece built at another time than the board's list says so (two builds, two figures)
  const b = (s.opp || {}).board || {};
  const other = r.built_ts && b.built_ts && Math.abs(r.built_ts - b.built_ts) > 1
    ? `<div class="small p6q-oppout">This game's detail was built ${_p6qEsc(_p6qWhen(r.built_ts))}, the list ${_p6qEsc(_p6qWhen(b.built_ts))}.</div>` : "";
  const st = r.status || {};
  return `<div class="p6q-opprow">
    <div class="p6q-oppname"><b>${_p6qEsc(r.player)}</b>${_p6qFlag(st.flag, st.stale, st.text)} <span class="small">${_p6qEsc(r.pos || "")} ${_p6qEsc(r.team || "")} v ${_p6qEsc(r.opp || "")}${r.start_ts ? " · " + _p6qEsc(_p6qWhen(r.start_ts)) : ""}</span>
      <button type="button" data-p6qact="oppcheck" data-i="${Number(i)}">Check</button></div>
    <div class="small">${what}</div>
    <div class="small">${outs}</div>${opp}${other}
  </div>`;
}
// The build an NBA list read (the board's build time, its data, the injury report's read): two screens that disagree
// are two builds, and this line says which one this is.
function _p6qBoardLine(o) {
  const b = o.board;
  if (!b) return "";
  return `<div class="small p6q-hint">Board built ${_p6qEsc(_p6qWhen(b.built_ts))} · games through ${_p6qEsc(b.data_through || "?")} · injury report read ${b.status_read_ts ? _p6qEsc(_p6qWhen(b.status_read_ts)) : "-"}${b.payload_version && b.payload_version < 2 ? " · built before it named which teammates it counted" : ""}</div>`;
}
function _p6qOpp(id, s) {
  const o = s.opp;
  if (!o) return "";
  const head = `<h3 class="p6q-h3"><button type="button" class="p6q-fold" data-p6qact="oppfold" aria-expanded="${s.oppOpen ? "true" : "false"}">${s.oppOpen ? "▾" : "▸"}</button> Injury opportunities <span class="small">${o.rows ? o.rows.length : 0}</span></h3>`;
  if (!s.oppOpen) return head;
  if (o.loading) return head + `<div class="small p6q-hint">reading who is out...</div>`;
  // the strongest OPP_SHOW first (a Sunday lists ~40: a phone scroll of 8,600 px), the rest one tap away
  const all = o.rows || [];
  const rows = all.slice(0, s.oppAll ? all.length : _P6Q_OPP_SHOW).map((r, i) => _p6qOppRow(s, r, i)).join("")
    + (all.length > _P6Q_OPP_SHOW ? `<button type="button" class="p6q-more" data-p6qact="oppall">${s.oppAll ? "Show the top " + _P6Q_OPP_SHOW : "Show all " + all.length}</button>` : "");
  return head + _p6qBoardLine(o) + `<div class="small p6q-hint">${_p6qEsc(o.source || "")}</div>` + (typeof nflProjLine === "function" ? nflProjLine(o) : "")
    + (o.caveat ? `<div class="small p6q-caveat">${_p6qEsc(o.caveat)}</div>` : "")
    + (rows || `<div class="small p6q-hint">${_p6qEsc(o.why || "nothing to list")}</div>`);
}

const _P6Q_LEAN_SHOW = 50;
const _P6Q_LEAN_STAT = { pts: "points", reb: "rebounds", ast: "assists", tpm: "threes", pra: "PRA" };
// Pick6 takes one pick a player (the owner, 2026-11-29): his best row only (the rows come highest first)
function _p6qLeanRows(s) {
  const seen = new Set();
  return ((s.leans || {}).rows || []).filter((r) => !s.leanStat || r.stat === s.leanStat)
    .filter((r) => { const k = r.player + "|" + r.team; if (seen.has(k)) return false; seen.add(k); return true; })
    .slice(0, _P6Q_LEAN_SHOW);
}
function _p6qLeans(id, s) {
  const o = s.leans;
  if (s.sport !== "nba" || !o) return "";
  const head = `<h3 class="p6q-h3">NBA prop leans <span class="small">${o.rows ? o.rows.length : 0}</span></h3>`;
  if (o.loading) return head + `<div class="small p6q-hint">reading the NBA board...</div>`;
  const stats = [...new Set((o.rows || []).map((r) => r.stat))];
  const pick = `<select data-p6q="leanstat" aria-label="prop type"><option value="">Every prop</option>${stats.map((k) =>
    `<option value="${_p6qEsc(k)}"${k === s.leanStat ? " selected" : ""}>${_p6qEsc(_P6Q_LEAN_STAT[k] || k)}</option>`).join("")}</select>`;
  const rows = _p6qLeanRows(s).map((r, i) => `<div class="p6row p6row-nfl p6row-lean" style="cursor:default">
      <span class="p6side ${r.side === "More" ? "more" : "less"}">${_p6qEsc(_P6Q_LAB[r.side] || r.side)} ${_p6qEsc(r.line)}</span>
      <span class="p6name">${_p6qEsc(r.player)}${_p6qFlag(r.status_flag, r.status_stale, r.status_text)} <span class="p6stat">${_p6qEsc(_P6Q_LEAN_STAT[r.stat] || r.stat)} · ${_p6qEsc(r.team)}${r.status && !r.status_flag ? " · " + _p6qEsc(r.status) : ""}${r.rec && r.rec.n ? ` · <span class="p6rec">${_p6qEsc(p6qRecText(r.side, r.line, r.rec))}</span>` : ""}</span></span>
      <span class="p6game">${_p6qEsc(r.game)}${r.start_ts ? " · " + _p6qEsc(_p6qWhen(r.start_ts)) : ""}</span>
      <span class="p6prob"><b>${Number(r.prob).toFixed(1)}%</b><span class="p6proj">proj ${_p6qEsc(r.proj)}</span></span>
      <button type="button" data-p6qact="leancheck" data-i="${Number(i)}">Check</button></div>`).join("");
  const gone = o.started_games ? ` · ${Number(o.started_games)} of ${Number(o.games)} games already started are left off` : "";
  return head + `<div class="row p6q-leanbar">${pick}<span class="small">Highest modeled chance first, one pick a player (his best: Pick6 takes one), the top ${_p6qLeanRows(s).length}${gone}</span></div>`
    + `<div class="small p6q-hint">${_p6qEsc(o.line_rule || "")}. Threes lean hardest: a shooter's count is small, so no line splits him evenly.</div>`
    + (o.caveat ? `<div class="small p6q-caveat">${_p6qEsc(o.caveat)}</div>` : "")
    + (rows ? `<div class="p6list">${rows}</div>` : `<div class="small p6q-hint">${_p6qEsc(o.why || "nothing to list")}</div>`);
}

// The deep sim at the owner's line (NFL; 2026-12-07, the owner: "Show me what the simulator says"): the play-by-play
// engine's 5,000 pre-game games of his matchup -- each side's share at this line, the median and the mean. Shown
// beside Vigil's figure, never in it, and labelled untested: its player numbers have no test against real games.
function _p6qDeep(q) {
  if (q.sport !== "nfl" || q.historical) return "";
  const dp = q.deep;
  if (!dp) return q.deep_why ? `<div class="small p6q-deep p6q-muted">Deep sim: ${_p6qEsc(q.deep_why)}</div>` : "";
  const hi = Number(dp.p_more), lo = Number(dp.p_less);
  const side = (k, p, other) => (p > other ? `<b>${_p6qEsc(k)} ${p.toFixed(1)}%</b>` : `${_p6qEsc(k)} ${p.toFixed(1)}%`);
  const built = dp.built_ts && typeof mtStamp === "function" ? mtStamp(dp.built_ts) : "";
  // a whole-number line: the games exactly on it are a void at DraftKings, so the two sides need not reach 100
  const at = dp.p_at != null && Number(dp.p_at) >= 0.05 ? ` · exactly ${_p6qEsc(q.line)}: ${Number(dp.p_at).toFixed(1)}% (a void)` : "";
  return `<div class="small p6q-deep" title="the deep engine's ${Number(dp.n || 0).toLocaleString()} pre-game simulations of ${_p6qEsc(dp.game || "the game")}, read at ${_p6qEsc(q.line)}: a second opinion, its player numbers never tested against real games">Deep sim (${Number(dp.n || 0).toLocaleString()} games of ${_p6qEsc(dp.game || "his game")}): ${side("Higher", hi, lo)} · ${side("Lower", lo, hi)}${at} · median ${_p6qEsc(dp.median)} · mean ${_p6qEsc(dp.mean)}${built ? ` · sim built ${_p6qEsc(built)}` : ""} <span class="p6q-muted">(untested second opinion)</span></div>`;
}

// His own record at this line this season (the owner's "proven" stat): information beside the figure, never in it.
function _p6qRecord(q) {
  const r = q.record || {};
  if (!r.n) return `<div class="small p6q-rec">His record at ${_p6qEsc(q.line)}: ${_p6qEsc(r.why || "no games yet")}</div>`;
  const pct = (k) => Math.round(100 * k / r.n);
  const parts = [`Higher in <b>${Number(r.over)} of ${Number(r.n)}</b> (${pct(r.over)}%)`, `Lower in <b>${Number(r.under)} of ${Number(r.n)}</b> (${pct(r.under)}%)`];
  if (r.at) parts.push(`exactly ${_p6qEsc(q.line)} in ${Number(r.at)}`);
  const last = (r.recent || []).map((x) => _p6qEsc(x)).join(", ");
  return `<div class="small p6q-rec">His record at ${_p6qEsc(q.line)} this season: ${parts.join(" · ")}${last ? ` · last ${(r.recent || []).length}: ${last}` : ""}${r.why ? ` <span class="p6q-muted">(${_p6qEsc(r.why)})</span>` : ""}</div>`;
}

function _p6qChip(p) {
  const r = p.result || "pending";
  const t = { hit: "✓ hit", miss: "✗ miss", void: "void", tie: "tie (void)", review: "needs your review", pending: "pending" }[r] || r;
  return `<span class="p6q-chip p6q-${_p6qEsc(r)}">${_p6qEsc(t)}</span>`;
}
function _p6qList(id, s) {
  if (!s.days.length) return `<div class="small" style="color:var(--muted);margin-top:8px">Your daily list is empty: saved picks show here and grade themselves after the game (NBA off ESPN's box score, NFL off Sleeper's official weekly box).</div>`;
  return `<h3 class="p6q-h3">Your daily list</h3>` + s.days.map((d) => {
    const tally = `${d.hits} hit · ${d.misses} miss${d.voids ? ` · ${d.voids} void` : ""}${d.open ? ` · ${d.open} open` : ""}`;
    const rows = d.picks.map((p) => `<div class="p6q-row">
        <span class="p6q-who">${_p6qEsc(p.player)} <span class="small">${_p6qEsc(p.stat_label)}</span></span>
        <span class="p6q-pick">${_p6qEsc(_P6Q_LAB[p.side] || p.side)} ${_p6qEsc(p.line)}</span>
        <span class="p6q-vig" title="${_p6qEsc(p.model_src || "")}">${p.p_model == null ? "no figure" : _p6qPct(p.p_model)}</span>
        ${_p6qChip(p)}${p.actual != null ? ` <span class="small">actual ${_p6qEsc(p.actual)}</span>` : ""}
        ${p.result === "pending" ? `<button type="button" class="p6q-del" data-p6qact="del" data-entry="${Number(p.entry_id)}" aria-label="remove">×</button>` : ""}
      </div>`).join("");
    return `<div class="p6q-day"><div class="p6q-dayhead"><b>${_p6qEsc(d.date)}</b> <span class="small">${_p6qEsc(tally)}</span></div>${rows}</div>`;
  }).join("") + `<div class="small" style="color:var(--muted)">A pick in review needs your answer in the ledger below the NFL tab's Pick 6 view (it carries the evidence). The record there counts these picks too.</div>`;
}

function _p6qDraw(id) {
  const el = document.getElementById(id), s = _p6q[id];
  if (!el || !s) return;
  // keep focus and caret on the field being typed in
  const act = document.activeElement, key = act && el.contains(act) ? act.getAttribute("data-p6q") : null;
  const pos = key && act.selectionStart != null ? act.selectionStart : null;
  el.innerHTML = `<h2>🎯 Pick 6 quick picker</h2>${_p6qForm(id, s)}
    ${s.msg ? `<div class="small p6q-msg${s.bad ? " neg" : ""}">${_p6qEsc(s.msg)}</div>` : ""}
    ${_p6qResult(id, s)}${_p6qOpp(id, s)}${_p6qList(id, s)}${_p6qLeans(id, s)}`;
  if (key) {
    const f = el.querySelector(`[data-p6q="${key}"]`);
    if (f) { f.focus(); if (pos != null && f.setSelectionRange && f.type !== "number" && f.type !== "date") { try { f.setSelectionRange(pos, pos); } catch (e) { /* not a text field */ } } }
  }
}

function _p6qInput(id, ev) {
  const s = _p6q[id], k = ev.target.getAttribute("data-p6q");
  if (!k) return;
  if (k === "player") { s.player = ev.target.value; s.quote = null; }
  else if (k === "line") { s.line = ev.target.value; s.quote = null; }
  else if (k === "be") {
    const v = parseFloat(ev.target.value);
    if (isFinite(v) && v >= 1 && v <= 99) { s.be = v; try { localStorage.setItem(_P6Q_BE_KEY, String(v)); } catch (e) { /* private window */ } }
    return;
  }
}
function _p6qChange(id, ev) {
  const s = _p6q[id], k = ev.target.getAttribute("data-p6q");
  if (!k) return;
  if (k === "sport") { s.sport = ev.target.value; s.player = ""; s.stat = ""; s.quote = null; s.stats = (s.allStats || {})[s.sport] || []; _p6qSwap(id); _p6qLoadPlayers(id); _p6qLoadList(id); _p6qLoadOpp(id); _p6qLoadLeans(id); return; }
  if (k === "date") { s.date = ev.target.value || _p6qToday(); s.quote = null; _p6qLoadPlayers(id); _p6qLoadOpp(id); _p6qLoadLeans(id); return; }
  if (k === "leanstat") { s.leanStat = ev.target.value; _p6qDraw(id); return; }
  if (k === "player") { s.player = ev.target.value; s.quote = null; _p6qDraw(id); return; }
  if (k === "stat") { s.stat = ev.target.value; s.quote = null; _p6qDraw(id); return; }
  if (k === "offered") { s.offered = ev.target.value; s.quote = null; _p6qDraw(id); return; }
}
function _p6qBody(s, extra) {
  return Object.assign({ sport: s.sport, game_date: s.date, player: (s.player || "").trim(), stat: s.stat, line: s.line,
    offered: s.offered, breakeven: s.be == null ? s.beDefault : s.be }, extra || {});
}
async function _p6qCheck(id) {
  const s = _p6q[id];
  s.busy = true; _p6qDraw(id);
  const d = await _p6qPost("/api/pick6/quote", _p6qBody(s));
  s.busy = false;
  if (d.error) { s.msg = d.error; s.bad = true; s.quote = null; } else { s.quote = d; s.bad = false; }
  _p6qDraw(id);
}
async function _p6qClick(id, ev) {
  const b = ev.target.closest("[data-p6qact]");
  if (!b) return;
  const s = _p6q[id], act = b.getAttribute("data-p6qact");
  if (act === "oppfold") { s.oppOpen = !s.oppOpen; _p6qDraw(id); return; }
  if (act === "oppall") { s.oppAll = !s.oppAll; _p6qDraw(id); return; }
  if (act === "oppcheck") {
    const r = ((s.opp || {}).rows || [])[Number(b.getAttribute("data-i"))];
    if (!r) return;
    const top = s.sport === "nba" ? ((r.boosts || [])[0] || {}).stat : ((r.moves || [])[0] || {}).what;
    s.player = r.player || ""; s.stat = _P6Q_OPP_STAT[top] || ""; s.line = ""; s.quote = null;
    s.msg = "Type DraftKings' line for " + (r.player || "him") + ", then Check."; s.bad = false;
    _p6qDraw(id);
    const f = document.querySelector(`#${id} [data-p6q="line"]`);
    if (f) { f.scrollIntoView({ block: "center" }); f.focus(); }
    return;
  }
  if (act === "leancheck") {
    const r = _p6qLeanRows(s)[Number(b.getAttribute("data-i"))];
    if (!r) return;
    s.player = r.player || ""; s.stat = r.stat || ""; s.line = String(r.line); s.offered = "both"; s.quote = null;
    s.msg = "Vigil's line is filled in: change it to DraftKings' line if theirs differs, then Check again."; s.bad = false;
    await _p6qCheck(id);
    const f = document.querySelector(`#${id} [data-p6q="line"]`);
    if (f) f.scrollIntoView({ block: "center" });
    return;
  }
  if (act === "clear") { s.player = ""; s.stat = ""; s.line = ""; s.offered = "both"; s.quote = null; s.msg = ""; _p6qDraw(id); return; }
  if (act === "check") { s.msg = ""; await _p6qCheck(id); return; }
  if (act === "save") {
    const d = await _p6qPost("/api/pick6/single", _p6qBody(s, { side: b.getAttribute("data-side") }));
    if (d.error) { s.msg = d.error; s.bad = true; _p6qDraw(id); return; }
    s.msg = "Saved: " + s.player + " " + _P6Q_LAB[b.getAttribute("data-side")] + " " + s.line + "."; s.bad = false;   // escaped where drawn
    s.player = ""; s.line = ""; s.quote = null;
    _p6qLoadList(id); return;
  }
  if (act === "del") {
    const eid = Number(b.getAttribute("data-entry"));
    if (!eid || !confirm("Remove this pick from your list?")) return;
    try { await fetch(`/api/pick6/ledger/${eid}`, { method: "DELETE" }); } catch (e) { /* the list reload says */ }
    _p6qLoadList(id);
  }
}
