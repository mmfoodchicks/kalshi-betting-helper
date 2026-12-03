// The learning record (2026-12-02; dfs_learn.py). Under the Real fields card on the DFS tab: what the tournament
// boards CLAIMED before lock (cash, top 1%, top 0.1%, first place, EV, expected copies) against what happened, pooled
// across every graded contest, and -- apart, labelled REAL -- the owner's own DraftKings entries and money. The server
// hands over stored JSON (/api/dfs/learn, /api/dfs/learn/mine); this only draws it. No inline handlers; every server
// string escaped.
function _dlEsc(x) {
  return String(x == null ? "" : x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function _dlNum(x, d) { return x == null ? "-" : Number(x).toLocaleString(undefined, { maximumFractionDigits: d == null ? 2 : d }); }
function _dlPct(p, d) { return p == null ? "-" : `${(100 * p).toFixed(d == null ? 1 : d)}%`; }
function _dlUsd(x) { return x == null ? "-" : (x < 0 ? "−$" : "$") + Math.abs(Number(x)).toLocaleString(undefined, { maximumFractionDigits: 2 }); }
// Every amount this card draws carries its kind (static/moneylabel.js): the boards' claims SIMULATED, the graded
// lineups' fees and payouts PAPER, the owner's own entries REAL MONEY.
function _dlM(x, kind) { return x == null || typeof vigilMoney !== "function" ? _dlUsd(x) : vigilMoney(_dlUsd(x), kind); }
function _dlT(kind) { return typeof vigilMoneyTag === "function" ? vigilMoneyTag(kind) : ""; }
// The owner reads Mountain time.
function _dlMt(ts) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString("en-US", { timeZone: "America/Denver", weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) + " MT";
}
const _DL_CLAIMS = { cash: "Cash", top1: "Top 1%", top01: "Top 0.1%", win_any: "First place (ties included)", win: "Outright first place" };
const _DL_LISTS = { top_money: "money list", top_top1: "top-1% list", top_top01: "top-0.1% list", top_win: "first-place list", top_ev: "EV list", chalk: "the field's chalk", probes: "your probes" };
function _dlListName(k) {
  if (_DL_LISTS[k]) return _DL_LISTS[k];
  if (k.indexOf("portfolio_") === 0) return `${k.slice(10)}-entry portfolio`;
  if (k.indexOf("sheet:") === 0) return `lineup sheet (${k.slice(6)})`;
  return k;
}
const _DL_TABLE = 'class="small" style="border-collapse:collapse;min-width:100%"';
function _dlTable(head, body) {
  return `<div class="scroller" style="overflow-x:auto;margin-top:4px"><table ${_DL_TABLE}><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

// Observed over claimed, with its by-contest standard error: a claim "ran high" only when real hits sit 2 SE under it.
function _dlVerdict(c) {
  if (!c.judged) return `<span style="color:var(--muted)">cannot be judged yet</span>`;
  const r = c.observed_over_claimed, se = c.ratio_se_by_contest;
  if (r == null || se == null) return "-";
  if (r + 2 * se < 1) return `<b>claims ran high</b>`;
  if (r - 2 * se > 1) return `<b>claims ran low</b>`;
  return "within 2 SE of the claims";
}

function _dlClaims(rec) {
  const C = rec.claims || {};
  const keys = Object.keys(_DL_CLAIMS).filter((k) => C[k] && C[k].rows);
  const body = keys.map((k) => {
    const c = C[k];
    const ratio = c.observed_over_claimed == null ? "-" : `${_dlNum(c.observed_over_claimed, 2)}${c.ratio_se_by_contest == null ? "" : ` ± ${_dlNum(c.ratio_se_by_contest, 2)}`}`;
    return `<tr><td>${_dlEsc(_DL_CLAIMS[k])}</td><td style="text-align:right">${_dlNum(c.contests, 0)}</td><td style="text-align:right">${_dlNum(c.rows, 0)}</td><td style="text-align:right">${_dlNum(c.claimed_hits, 1)}</td><td style="text-align:right">${_dlNum(c.hits, 0)}</td><td style="text-align:right">${ratio}</td><td style="text-align:right">${_dlNum(c.brier, 4)} <span style="color:var(--faint)">(${_dlNum(c.brier_flat, 4)})</span></td><td>${_dlVerdict(c)}</td></tr>`;
  }).join("");
  const bins = keys.map((k) => {
    const c = C[k];
    const rows = (c.bins || []).map((b) => `<tr><td>${_dlPct(b.from, 2)}–${_dlPct(b.to, 2)}</td><td style="text-align:right">${_dlNum(b.n, 0)}</td><td style="text-align:right">${_dlPct(b.claimed, 2)}</td><td style="text-align:right">${_dlPct(b.observed, 2)}</td><td style="text-align:right">${_dlPct(b.wilson95[0], 2)}–${_dlPct(b.wilson95[1], 2)}</td><td>${b.claim_inside ? "inside" : "<b>outside</b>"}</td></tr>`).join("");
    const kinds = Object.keys(c.by_kind || {}).map((kd) => {
      const x = c.by_kind[kd];
      return `${_dlEsc(kd)}: ${_dlNum(x.hits, 0)} real of ${_dlNum(x.claimed_hits, 1)} claimed over ${_dlNum(x.contests, 0)} contest${x.contests === 1 ? "" : "s"} (${x.observed_over_claimed == null ? "-" : _dlNum(x.observed_over_claimed, 2)}${x.ratio_se_by_contest == null ? "" : " ± " + _dlNum(x.ratio_se_by_contest, 2)}${x.judged ? "" : ", cannot be judged yet"})`;
    }).join(" · ");
    return `<details style="margin-top:4px"><summary class="small">${_dlEsc(_DL_CLAIMS[k])}: ${_dlEsc(c.what || "")}</summary>${kinds ? `<div class="small" style="color:var(--faint)">${kinds}</div>` : ""}${_dlTable('<th style="text-align:left">claimed</th><th>lineups</th><th>mean claim</th><th>real rate</th><th>Wilson 95%</th><th></th>', rows)}</details>`;
  }).join("");
  return `<div class="small" style="margin-top:8px"><b>What the boards claimed, against what happened</b></div>
    ${_dlTable('<th style="text-align:left">claim</th><th>contests</th><th>lineups</th><th>claimed hits</th><th>real hits</th><th>real ÷ claimed</th><th>Brier (flat)</th><th style="text-align:left">verdict</th>', body)}
    <div class="small" style="color:var(--faint)">Real ÷ claimed is the real hits over the sum of the claimed chances; ± is its standard error by contest. Brier in brackets: the same lineups all given their average claim -- a lower Brier than that means the boards told their lineups apart. ${_dlEsc(rec.judge_rule || "")}.</div>${bins}`;
}

function _dlEv(rec) {
  const e = rec.ev || {};
  if (!e.rows) return "";
  return `<div class="small" style="margin-top:8px"><b>EV.</b> ${_dlT("paper")} ${_dlNum(e.rows, 0)} lineups, each entered once on paper: the boards claimed ${_dlT("simulated")} ${_dlM(e.claimed, "simulated")} back on ${_dlM(e.fees, "paper")} of fees (ROI ${_dlNum(e.claimed_roi_pct, 1)}%); the real results paid ${_dlM(e.paid, "paper")} (ROI ${_dlNum(e.paper_roi_pct, 1)}%) -- ${_dlNum(e.paid_over_claimed, 3)} of the claim (± ${_dlNum(e.ratio_se_by_contest, 3)} by contest).
    <span style="color:var(--faint)">Most of a claimed EV is first-place and top-0.1% money, which none of these lineups reached and whose chances cannot be judged yet, so that ± understates the doubt: read it as "the money below the top came nowhere near the claim", not as a measured multiple.</span></div>`;
}

function _dlCopies(rec) {
  const cp = rec.copies || {};
  if (!cp.rows) return "";
  const g = (cp.groups || []).map((r) => `<tr><td>${_dlEsc(r.kind)} · ${_dlEsc(r.size)}</td><td style="text-align:right">${_dlNum(r.contests, 0)}</td><td style="text-align:right">${_dlNum(r.rows, 0)}</td><td style="text-align:right">${_dlNum(r.expected, 1)}</td><td style="text-align:right">${_dlNum(r.real, 0)}</td><td style="text-align:right">${_dlNum(r.ratio, 2)}x</td><td style="text-align:right">${_dlNum(r.log_ratio, 2)}</td><td style="text-align:right">${_dlNum(r.claimed_zero, 0)}</td></tr>`).join("");
  const b = (cp.bins || []).map((r) => `<tr><td>${_dlNum(r.from, 1)}${r.to == null ? "+" : "–" + _dlNum(r.to, 1)}</td><td style="text-align:right">${_dlNum(r.n, 0)}</td><td style="text-align:right">${_dlNum(r.mean_expected, 2)}</td><td style="text-align:right">${_dlNum(r.mean_real, 2)}</td></tr>`).join("");
  const own = (cp.groups || []).reduce((s, r) => s + (r.rows_incl_ours || 0), 0);
  return `<div class="small" style="margin-top:8px"><b>Expected against real copies</b> of the boards' own lineups (exact counts from your exports)</div>
    ${_dlTable('<th style="text-align:left">slate</th><th>contests</th><th>lineups</th><th>expected</th><th>real</th><th>real ÷ expected</th><th>ln</th><th>claimed 0</th>', g)}
    <details style="margin-top:4px"><summary class="small">By expected copies</summary>${_dlTable('<th style="text-align:left">expected</th><th>lineups</th><th>mean expected</th><th>mean real</th>', b)}</details>
    <div class="small" style="color:var(--faint)">Showdown expected copies are exact under the board's field model (entries x its share); the classic board's come from its sampled field, so "0" there means "not drawn", not none. ${own ? `${_dlNum(own, 0)} lineups' real counts include any entries of our own (graded from away, or before the PC read our entries).` : ""}</div>`;
}

function _dlCards(rec) {
  const cards = rec.contest_cards || [];
  if (!cards.length) return "";
  const one = (c) => {
    if (c.excluded) return `<div class="small" style="margin-top:6px;color:var(--muted)">${_dlEsc(c.name || c.contest_id)} · ${_dlMt(c.lock_ts)} · <b>not graded</b>: ${_dlEsc(c.excluded)}</div>`;
    const L = c.lists || {};
    const rows = Object.keys(L).filter((k) => L[k].scored).map((k) => {
      const r = L[k];
      const net = r.paid != null && r.fees != null ? r.paid - r.fees : null;
      return `<tr><td>${_dlEsc(_dlListName(k))}</td><td style="text-align:right">${r.cashed}/${r.scored}</td><td style="text-align:right">${r.top1}</td><td style="text-align:right">${_dlNum(r.best)} <span style="color:var(--faint)">(${_dlNum(r.best_rank, 0)})</span></td><td style="text-align:right">${_dlM(r.fees, "paper")} → ${_dlM(r.paid, "paper")}</td><td style="text-align:right">${net == null ? "-" : _dlM(net, "paper")}</td></tr>`;
    }).join("");
    const how = `${c.source === "board_pick" ? "your picked board · " : c.source === "sheet" ? "the lineup sheet · " : ""}${_dlEsc(c.capture || "")} · built ${_dlNum(c.mins_before_lock, 0)} min before lock · graded ${c.tier === "exact" ? "exactly on your export" : "on the summary (cash and first place exact; the rest approximate)"}`;
    return `<details style="margin-top:4px"><summary class="small">${_dlEsc(c.name || c.contest_id)} · ${_dlMt(c.lock_ts)}</summary><div class="small" style="color:var(--faint)">${how}</div>${_dlTable('<th style="text-align:left">list</th><th>cashed</th><th>top 1%</th><th>best (rank)</th><th>fees → paid</th><th>net</th>', rows)}</details>`;
  };
  return `<div class="small" style="margin-top:8px"><b>Each graded contest</b> ${_dlT("paper")} (every lineup entered once)</div>${cards.map(one).join("")}`;
}

// The regression case: one lineup the LV @ CLE board printed, its expected copies against the export's count.
function _dlRegression(reg) {
  if (!reg || !reg.lineup) return "";
  return `<div class="small" style="margin-top:6px"><b>One board lineup, LV @ CLE</b> (the top-1% list's #2, ${_dlEsc(reg.lineup.captain)} captain): the board expected <b>${_dlNum(reg.board_printed_expected_copies, 1)}</b> identical entries; the export held <b>${_dlNum(reg.real.copies, 0)}</b> -- ${_dlNum(reg.ratio, 1)}x. The 6.4 is ${_dlNum(reg.inputs.C, 0)} entries x a ${_dlPct(reg.f, 4)} field share, rebuilt exactly from the served board; the arithmetic is right and the field model is what missed (its top build held 0.2% of the field, the real one ${reg.real.most_copied ? _dlNum(reg.real.most_copied.share_pct, 2) + "%" : "-"}).</div>`;
}

// The same grading for snapshots whose pre-lock status rests on the PC's clock alone: reported apart, never a verdict.
function _dlPcTier(pc) {
  if (!pc || !pc.contests) return "";
  return `<details style="margin-top:8px"><summary class="small">📎 On the PC's clock alone · ${_dlNum(pc.contests, 0)} contest${pc.contests === 1 ? "" : "s"} (no verdict)</summary>
    <div class="small" style="color:var(--faint)">${_dlEsc(pc.what || "")}</div>${_dlClaims(pc)}${_dlEv(pc)}${_dlCopies(pc)}</details>`;
}

// REAL: the owner's own entries. Kept and drawn apart from every hypothetical figure above.
function _dlMine(m) {
  const head = `<details class="matchup-card" style="margin-top:10px;border-left:3px solid #e0a656" id="dfsLearnMine"><summary class="small">💵 REAL entries · your DraftKings money ${_dlT("real")}</summary>`;
  if (!m || !(m.contests || []).length) {
    return `${head}<div class="small" style="color:var(--muted);margin-top:6px">No real entries yet. The PC reads every standings export dropped in pc-standings/ for your own entries, under your DraftKings username (set in pc_worker.py; a <b>"dk_username"</b> in vigil-pc.cfg overrides it). Your entries stay in the PC's private store, never in git.</div></details>`;
  }
  const tot = `<div class="small" style="margin-top:6px"><b>REAL:</b> ${_dlNum(m.entries, 0)} entries · fees <b>${_dlM(m.fees, "real")}</b> · winnings <b>${_dlM(m.won, "real")}</b> · net <b>${_dlM(m.net, "real")}</b>${m.contests_without_payouts ? ` <span style="color:var(--muted)">(${_dlNum(m.contests_without_payouts, 0)} contest(s) without a payout table: not in the winnings)</span>` : ""}</div>`;
  const one = (c) => {
    const rows = (c.entries || []).map((e) => {
      const b = e.board;
      const lu = (e.lineup || []).map((x) => `${_dlEsc(x[1])}${x[0] === "CPT" ? " (CPT)" : ""}`).join(" · ");
      const vs = b ? `${b.source === "board_pick" ? "picked board" : "board"}: ${_dlNum(b.expected_copies, 1)} copies expected, cash ${_dlNum(b.cash_pct, 1)}%` : `<span style="color:var(--faint)">not on the board</span>`;
      return `<tr><td>${lu}</td><td style="text-align:right">${_dlNum(e.points)}</td><td style="text-align:right">${_dlNum(e.rank, 0)}${e.tied_with ? ` <span style="color:var(--faint)">(tied with ${_dlNum(e.tied_with, 0)})</span>` : ""}</td><td style="text-align:right">${e.payout ? _dlM(e.payout, "real") : "-"}</td><td style="text-align:right">${_dlNum(e.copies, 0)}</td><td>${vs}</td></tr>`;
    }).join("");
    const net = c.won != null ? c.won - (c.fees || 0) : null;
    return `<details style="margin-top:4px"><summary class="small">${_dlEsc(c.name || c.contest_id)} · ${_dlEsc(_dlMtIso(c.starts))} · ${_dlNum(c.n, 0)} entries, ${_dlM(c.fees, "real")} → ${_dlM(c.won, "real")}${net == null ? "" : ` (${_dlM(net, "real")})`}</summary>${_dlTable('<th style="text-align:left">your lineup</th><th>pts</th><th>rank</th><th>won</th><th>copies</th><th style="text-align:left">Vigil before lock</th>', rows)}</details>`;
  };
  return `${head}${tot}${(m.contests || []).map(one).join("")}<div class="small" style="color:var(--faint);margin-top:6px">REAL money, summed apart from every paper figure above. Winnings are DraftKings' payout table at your rank, a tie's prizes split as DraftKings splits them (the export carries no winnings column). Copies count every identical entry, yours included.</div></details>`;
}
function _dlMtIso(s) {
  const t = Date.parse(s || "");
  return t ? _dlMt(t / 1000) : "";
}

function dfsLearnHtml(rec, mine) {
  if (!rec) return `<details class="matchup-card" style="margin-top:10px"><summary class="small">📈 Learning record</summary><div class="small" style="color:var(--muted);margin-top:6px">No graded contest yet.</div></details>${_dlMine(mine)}`;
  const cannot = (rec.cannot_judge_yet || []).map((k) => _DL_CLAIMS[k] || k);
  const warn = `<div class="small" style="margin-top:6px;color:#e0a656">Small sample: ${_dlEsc(rec.small_sample || "")}${cannot.length ? ` Cannot be judged yet: ${_dlEsc(cannot.join(", "))}.` : ""}</div>`;
  const built = `<div class="small" style="color:var(--faint);margin-top:6px">${_dlEsc(rec.built || "")}. Hypothetical: each lineup entered once on paper, added to the real field at its score, a tie's prizes split. Every recommendation is frozen at lock and never rewritten; nothing here changes a board.</div>`;
  return `<details class="matchup-card" style="margin-top:10px" id="dfsLearn"><summary class="small">📈 Learning record · ${_dlNum(rec.contests, 0)} contest${rec.contests === 1 ? "" : "s"} graded · hypothetical ${_dlT("paper")}</summary>
    ${warn}<div class="small" style="margin-top:4px">Verified: the server saw each of these builds before lock.</div>${_dlClaims(rec)}${_dlEv(rec)}${_dlCopies(rec)}${_dlPcTier(rec.pc_clock_only)}${_dlRegression(rec.regression)}${_dlCards(rec)}${built}</details>${_dlMine(mine)}`;
}

async function loadDfsLearn() {
  const box = document.getElementById("dfsLearnBox");
  if (!box) return;
  if (((document.getElementById("dfsSport") || {}).value || "") !== "nfl") { box.innerHTML = ""; return; }
  let rec = null, mine = null;
  try { rec = ((await (await fetch("/api/dfs/learn")).json()) || {}).record || null; } catch (e) { rec = null; }
  try { mine = ((await (await fetch("/api/dfs/learn/mine")).json()) || {}).mine || null; } catch (e) { mine = null; }
  box.innerHTML = dfsLearnHtml(rec, mine);
  // the board's columns read the same record: draw the board again now that it is here (its own data, unchanged)
  _dlRec = rec;
  if (rec && typeof renderDfsTourney === "function" && typeof _dfsTourneyData !== "undefined" && _dfsTourneyData
      && String(_dfsTourneyData.draft_group_id) === String(_dfsTourneyDg)) renderDfsTourney(_dfsTourneyData);
}

// ---- Beside the board's own figures (2026-12-02; the owner: "do not present a lineup as having high tournament
// expected value if its projected payout ignores realistic duplication" and "display uncertainty and confidence
// intervals; do not imply more simulations make an inaccurate model accurate"). DISPLAY ONLY: every word comes from
// the record's notes (dfs_learn.claim_notes, written off its own numbers on the server); nothing here touches,
// scales or recomputes a figure the board printed. The verdict is the VERIFIED tier's (the server saw the builds
// before lock); the PC-clock tier is said beside it and decides nothing.
let _dlRec = null;
const _DL_COL = { cash: "cash", money: "win-money", top1: "top-1%", top01: "top-0.1%", win: "outright-first-place", win_any: "first-place", ev: "EV", copies: "expected-copies", portfolio_top1: "any-entry-top-1%" };
function _dlNote(kind, claim) { return ((((_dlRec || {}).notes || {})[kind]) || {})[claim] || null; }
// The full sentence for a cell's title: "board claims X; boards' top-1% claims (showdown) -- verified: ...".
function dfsClaimTitle(kind, claim, shown) {
  const n = _dlNote(kind, claim);
  if (!n) return "";
  return _dlEsc(`board claims ${shown}; boards' ${_DL_COL[claim]} claims (${kind}) -- verified before lock: ${n.verified.text}; on the PC's clock alone: ${n.pc_clock.text}${n.example ? "; " + n.example : ""}`);
}
// The history row under a board table's header: one cell under each claimed column, the verified tier above the
// PC-clock tier. Small type; the table already scrolls sideways on a phone.
function dfsCalRow(kind, list) {
  if (!_dlNote(kind, "top1")) return "";
  const cell = (claim) => {
    const n = _dlNote(kind, claim);
    if (!n) return "<td></td>";
    return `<td style="font-size:0.68rem;line-height:1.25;color:var(--muted);text-align:right;white-space:normal" title="${dfsClaimTitle(kind, claim, "the figure above")}"><div>${_dlEsc(n.verified.short)}</div><div style="color:var(--faint)">${_dlEsc(n.pc_clock.short)}</div></td>`;
  };
  const cols = [cell("top1")].concat(kind === "classic" ? [cell("top01")] : [], [cell("win"), cell(list === "top_money" ? "money" : "cash"), cell("ev"), cell("copies"), "<td></td>"]);
  return `<tr class="dl-cal"><td colspan="4" style="text-align:left;font-size:0.68rem;line-height:1.25;color:var(--muted);white-space:normal">📏 how claims like these have done (real ÷ claimed, ± SE, contests): verified before lock, then on the PC's clock alone</td>${cols.join("")}</tr>`;
}
// A board figure of expected copies, with its note in the title.
function dfsCopiesCell(kind, copies) {
  const t = dfsClaimTitle(kind, "copies", `${copies} copies`);
  return t ? `<span title="${t}">${_dlEsc(copies)}</span>` : _dlEsc(copies);
}
// Beside an EV whose lineup the board expects to share: real duplication has run higher than the board's, so a
// split prize is likely smaller than shown. Two or more expected copies is where a top finish is likely shared.
const DL_DUP_COPIES = 2;
function dfsDupFlag(kind, copies) {
  if (copies == null || Number(copies) < DL_DUP_COPIES) return "";
  const n = (((_dlRec || {}).notes || {})[kind] || {}).dup_note;
  if (!n) return "";
  return ` <span style="color:#e0a656;cursor:help" title="${_dlEsc(`The board expects ~${copies} identical entries. ${n}`)}">⚠ dup</span>`;
}
// Under the portfolio's coverage figures: how "any entry in the top 1%" claims have done.
function dfsPortCal(kind) {
  const n = _dlNote(kind, "portfolio_top1");
  if (!n) return "";
  return `<div class="small" style="color:var(--muted);margin-top:2px;white-space:normal">📏 the boards' any-entry-top-1% claims (${_dlEsc(kind)}, the largest portfolio): verified before lock: ${_dlEsc(n.verified.text)}; on the PC's clock alone: ${_dlEsc(n.pc_clock.text)}.</div>`;
}
// The one line under the board's head, and the fold that says what every number on the board is.
function dfsCalSummary(kind) {
  const N = (((_dlRec || {}).notes || {})[kind]) || null;
  if (!N) return "";
  const part = (claim, label) => `${label} ${_dlEsc(N[claim].verified.short)} · ${_dlEsc(N[claim].pc_clock.short)}`;
  return `<div class="small" style="margin-top:4px;white-space:normal">📏 <b>Claims vs real results (${_dlEsc(kind)}):</b> ${[part("cash", "cash"), part("top1", "top 1%"), part("top01", "top 0.1%"), part("win", "first"), part("ev", "EV"), part("copies", "copies")].join(" · ")}. ${_dlEsc(N.dup_note || "")}</div>${dfsMeaningHtml(kind)}`;
}
function dfsMeaningHtml(kind) {
  const r = _dlRec || {}, pc = r.pc_clock_only || {};
  const vk = (r.kinds || {})[kind] || 0, pk = (pc.kinds || {})[kind] || 0;
  return `<details style="margin-top:4px"><summary class="small">What these numbers mean</summary><div class="small" style="margin-top:4px;line-height:1.4;white-space:normal">
    <p style="margin:4px 0">${_dlT("simulated")} <b>Simulated.</b> Every percentage, dollar and copies figure on this board comes from simulated games scored against a MODELLED field of opponents. They are what the model expects if the model is right.</p>
    <p style="margin:4px 0">${_dlT("historical")} <b>Historical.</b> The 📏 lines are the learning record: what boards like this one claimed before lock, graded on DraftKings' real results. "0.65x" means claims of that kind came true about two thirds as often as claimed; the ± is a standard error over contests (the lineups of one contest share one game, so contests are the sample). "Verified" boards were seen by the server before lock; "PC clock" boards only carry the PC's own time stamp, so they inform but decide nothing. The ratio is never applied to the board's figures: they are shown as the board computed them.</p>
    <p style="margin:4px 0">${_dlT("real")} <b>Real money.</b> Only the 💵 REAL entries card below is money: your own DraftKings entries, fees and winnings. Everything else here is paper (${_dlT("paper")}: as if entered, no money moved).</p>
    <p style="margin:4px 0"><b>Calibration.</b> A well-calibrated 30% comes true about 30 times in 100. A claim is judged only once boards have expected 10+ hits of it over 5+ contests; first place and the top 0.1% are far too rare to judge yet.</p>
    <p style="margin:4px 0"><b>More simulations do not fix the model.</b> More worlds shrink sampling noise around the model's own answer; they cannot correct a field model that is wrong. Measured on week 1 (research/reports/cl_worlds.md): 160,000 worlds instead of 40,000 moved the top-1% list by +0.004 points and the money list by +0.010 (1.47 SE with production's spread: nothing proven), a 1.2M-lineup field bought nothing, and a board's own top first-place and EV figures read 2-4x high in-sample. The real field duplicates the boards' lineups 2-3x more than the field model expects, at any number of worlds.</p>
    <p style="margin:4px 0"><b>Sample sizes.</b> ${_dlNum(vk, 0)} verified and ${_dlNum(pk, 0)} PC-clock ${_dlEsc(kind)} contest${vk + pk === 1 ? "" : "s"} graded so far. Small: read every ratio with its ±.</p></div></details>`;
}
