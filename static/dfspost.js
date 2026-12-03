// Postgame (2026-12-02; dk_postgame.py). Inside the Real fields card, under a contest's summary: the board we
// served against the field that entered -- the winner, the best lineup the rules allowed, each board list and the
// 20-entry portfolio on the real points, duplication, and where the board's ownership missed. The server only
// hands over stored JSON; this only draws it. No inline handlers; every server string escaped. A postgame holds
// player names and counts -- never an entrant.
function _dpgEsc(x) {
  return String(x == null ? "" : x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function _dpgNum(x, d) { return x == null ? "-" : Number(x).toLocaleString(undefined, { maximumFractionDigits: d == null ? 2 : d }); }
function _dpgUsd(x) { return x == null ? "-" : "$" + Number(x).toLocaleString(undefined, { maximumFractionDigits: 0 }); }
// Every amount carries its kind (static/moneylabel.js): the contest's own fee and prizes HISTORICAL (real, not the
// owner's money), the board's lists entered on paper PAPER; a lineup's salary is DraftKings' cap units, not money.
function _dpgM(text, kind) { return typeof vigilMoney === "function" ? vigilMoney(text, kind) : _dpgEsc(text); }
function _dpgT(kind) { return typeof vigilMoneyTag === "function" ? vigilMoneyTag(kind) : ""; }
function _dpgSal(x) { return x == null ? "-" : (typeof vigilSalary === "function" ? vigilSalary(_dpgUsd(x)) : _dpgUsd(x)); }
function _dpgRank(f) {
  if (!f || f.rank == null) return "-";
  return `about ${_dpgNum(f.rank, 0)}${f.of ? " of " + _dpgNum(f.of, 0) : ""}`;
}
// The owner reads Mountain time. The server stamps starts_mt; the browser's own conversion is the fallback.
function _dpgWhen(pg) {
  if (pg.starts_mt) return pg.starts_mt;
  const t = Date.parse(pg.starts_utc || "");
  if (!t) return "";
  return new Date(t).toLocaleString("en-US", { timeZone: "America/Denver", weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) + " MT";
}
const _DPG_LISTS = { portfolio: "the 20-entry portfolio", top_money: "money list", top_win: "first-place list", top_top1: "top-1% list", top_top01: "top-0.1% list", top_ev: "EV list" };

function _dpgBest(pg) {
  const b = pg.best;
  if (!b) return `<div class="small" style="color:var(--muted)">The best lineup on the real points could not be built (no player pool or points).</div>`;
  const names = b.captain
    ? [`${_dpgEsc(b.captain.name)} (CPT, ${_dpgNum(b.captain.points)})`].concat((b.flex || []).map((p) => `${_dpgEsc(p.name)} (${_dpgNum(p.points)})`))
    : (b.players || []).map((p) => `${_dpgEsc(p.pos)} ${_dpgEsc(p.name)} (${_dpgNum(p.points)})`);
  return `<div class="small" style="margin-top:6px"><b>Best lineup on the real points: ${_dpgNum(b.points)}</b> for ${_dpgSal(b.salary)} salary · would have finished ${_dpgRank(b.finish)}<br>${names.join(" · ")}<br><span style="color:var(--faint)">${_dpgEsc(b.rules || "")}${b.unknown ? ` · ${_dpgNum(b.unknown, 0)} pool player(s) had no known points and could not be in it` : ""}</span></div>`;
}

function _dpgLists(pg) {
  const L = pg.lists || {};
  const keys = Object.keys(_DPG_LISTS).filter((k) => L[k]);
  if (!keys.length) return `<div class="small" style="color:var(--muted);margin-top:6px">${_dpgEsc(pg.why_no_board || "The board served for this slate did not price this contest, so there are no lists to score.")}</div>`;
  const rows = keys.map((k) => {
    const r = L[k];
    if (!r.scored) return `<tr><td>${_dpgEsc(_DPG_LISTS[k])}</td><td colspan="5" style="color:var(--muted)">not scored: ${_dpgNum(r.not_scored, 0)} lineup(s) hold a player with no known points</td></tr>`;
    const net = r.paid != null && r.fees != null ? r.paid - r.fees : null;
    return `<tr><td>${_dpgEsc(_DPG_LISTS[k])}</td><td style="text-align:right">${_dpgNum(r.best)} <span style="color:var(--faint)">(about ${_dpgNum(r.best_rank, 0)})</span></td><td style="text-align:right">${_dpgNum(r.median)}</td><td style="text-align:right">${r.cashed}/${r.scored}</td><td style="text-align:right">${r.fees == null ? "-" : _dpgM(_dpgUsd(r.fees), "paper")} → ${r.paid == null ? "-" : _dpgM(_dpgUsd(r.paid), "paper")}</td><td style="text-align:right">${net == null ? "-" : _dpgM((net >= 0 ? "+" : "−") + _dpgUsd(Math.abs(net)), "paper")}</td></tr>`;
  }).join("");
  const port = (L.portfolio || {}).entries || [];
  const portRows = port.map((e, i) => `<tr><td>${i + 1}</td><td>${(e.lineup || []).map(_dpgEsc).join(" · ")}</td><td style="text-align:right">${_dpgNum(e.points)}</td><td style="text-align:right">${_dpgNum(e.rank, 0)}${e.tied ? ` <span style="color:var(--faint)">(tied to ${_dpgNum(e.tied.to_at_least, 0)}+)</span>` : ""}</td><td style="text-align:right">${e.prize ? _dpgM(_dpgUsd(e.prize), "paper") : "-"}</td></tr>`).join("");
  const portFold = port.length ? `<details style="margin-top:4px"><summary class="small">The portfolio's ${port.length} entries on the real points</summary><div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th></th><th style="text-align:left">lineup</th><th>real pts</th><th>about rank</th><th>paid</th></tr></thead><tbody>${portRows}</tbody></table></div></details>` : "";
  return `<div class="scroller" style="overflow-x:auto;margin-top:8px"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">the board's</th><th>best (rank)</th><th>median</th><th>cashed</th><th>fees → paid</th><th>net</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="small" style="color:var(--faint)">${_dpgT("paper")} Paper only: ${_dpgEsc(pg.paper_note || "")}. The first ${_dpgNum((L[keys[0]] || {}).n, 0)} lineups of each list.</div>${portFold}`;
}

function _dpgDup(pg) {
  const d = pg.duplication || {};
  const mc = d.most_copied;
  let h = `<div class="small" style="margin-top:8px"><b>Duplication.</b> ${_dpgNum(d.distinct_lineups, 0)} different lineups among ${_dpgNum(d.entries, 0)} entries; ${d.unique_entries_pct == null ? "-" : d.unique_entries_pct + "%"} of entries held a lineup nobody else did.`;
  if (mc) h += ` Most copied: <b>${_dpgNum(mc.copies, 0)} copies</b> of ${(mc.lineup || []).map(_dpgEsc).join(" · ")}.`;
  h += `</div>`;
  const sf = d.served_field;
  const rows = sf && sf.rows ? sf.rows : (d.on_board || []);
  if (rows.length && rows.some((r) => r.expected_copies != null)) {
    const body = rows.map((r) => `<tr><td>${(r.lineup || []).map(_dpgEsc).join(" · ")}</td><td style="text-align:right">${_dpgNum(r.copies, 0)}</td><td style="text-align:right">${r.expected_copies == null ? "-" : _dpgNum(r.expected_copies, 1)}</td></tr>`).join("");
    const gm = sf && sf.geomean_expected_over_real ? ` On average (geometric mean) the board expected ${_dpgNum(sf.geomean_expected_over_real, 2)}x the real copies of these builds. They are the MOST copied builds, so this reads lower than an average lineup would.` : "";
    h += `<details style="margin-top:4px"><summary class="small">The public's most-copied builds: real copies against the board's expected copies</summary><div class="small" style="color:var(--faint)">Experimental: the showdown field model is not calibrated (research/reports/sd_field.md).${gm}</div><div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">build</th><th>real copies</th><th>board expected</th></tr></thead><tbody>${body}</tbody></table></div></details>`;
  } else if (d.real_builds_listed) {
    h += `<div class="small" style="color:var(--faint)">${(d.on_board || []).length} of the public's ${d.real_builds_listed} most-copied builds were on the board's lists. A classic board prints no expected copies (its field draws duplicates far too rarely to say).</div>`;
  }
  return h;
}

function _dpgOwnTable(t, title) {
  if (!t) return "";
  const row = (r) => `<tr><td>${_dpgEsc(r.name)}${r.on_board ? "" : ` <span style="color:var(--faint)">(not on the board)</span>`}</td><td style="text-align:right">${_dpgNum(r.real)}%</td><td style="text-align:right">${_dpgNum(r.field)}%</td><td style="text-align:right">${r.opt == null ? "-" : _dpgNum(r.opt) + "%"}</td><td style="text-align:right">${(r.field - r.real >= 0 ? "+" : "−") + _dpgNum(Math.abs(r.field - r.real))}</td></tr>`;
  const head = `<thead><tr><th style="text-align:left">player</th><th>real</th><th>board field</th><th>best-lineup share</th><th>miss</th></tr></thead>`;
  return `<details style="margin-top:4px"><summary class="small">${_dpgEsc(title)}: the board's field missed by ${_dpgNum(t.field_mae)} points a player on average${t.opt_mae == null ? "" : ` (the best-lineup share: ${_dpgNum(t.opt_mae)})`}</summary>
    <div class="small" style="margin-top:4px">The board had too MANY of:</div><div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%">${head}<tbody>${(t.board_over || []).map(row).join("")}</tbody></table></div>
    <div class="small" style="margin-top:4px">The board had too FEW of:</div><div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%">${head}<tbody>${(t.board_under || []).map(row).join("")}</tbody></table></div>
    <div class="small" style="color:var(--faint)">Over the ${_dpgNum(t.players, 0)} most-owned players of the real field.</div></details>`;
}

function dfsPostgameHtml(pg) {
  if (!pg) return `<div class="small" style="color:var(--muted);margin-top:8px">No postgame yet for this contest: the PC makes one right after it reads the standings export.</div>`;
  const r = pg.result || {}, b = pg.board;
  const win = r.winner ? `<br>Winner: ${(r.winner.lineup || []).map(_dpgEsc).join(" · ")}` : "";
  // A board built AFTER lock (the week-7 Millionaire's, 115 s after) is hindsight on lineups nobody could enter.
  const late = b && b.mins_before_lock != null && b.mins_before_lock < 0;
  const built = !b ? "" : late
    ? `The board scored here was built AFTER lock (${_dpgNum(-b.mins_before_lock, 0)} minute${-b.mins_before_lock === 1 ? "" : "s"} after)${b.requested_by ? " (" + _dpgEsc(b.requested_by) + ")" : ""}: nobody could have entered from it, and the learning record leaves it out.`
    : `The board scored here was built ${b.mins_before_lock == null ? "" : _dpgNum(b.mins_before_lock, 0) + " minutes "}before lock${b.requested_by ? " (" + _dpgEsc(b.requested_by) + ")" : ""}.`;
  const own = pg.ownership || {};
  const ownHtml = own.any ? _dpgOwnTable(own.any, "Ownership") : _dpgOwnTable(own.captain, "Captain ownership") + _dpgOwnTable(own.flex, "Flex ownership");
  return `<details class="matchup-card" style="margin-top:10px" id="dfsPostgame"><summary class="small">📋 Postgame · ${_dpgEsc(_dpgWhen(pg))}</summary>
    <div class="small" style="margin-top:6px">${_dpgT("historical")} First place scored <b>${_dpgNum(r.first)}</b>${r.first_prize ? " (" + _dpgM(_dpgUsd(r.first_prize), "historical") + ")" : ""} · cash line <b>${_dpgNum(r.cash_line)}</b>${r.places_paid ? " (" + _dpgNum(r.places_paid, 0) + " places paid)" : ""} · field median ${_dpgNum(r.median)}${pg.entry_fee ? " · " + _dpgM(_dpgUsd(pg.entry_fee), "historical") + " entry" : ""}${win}</div>
    ${_dpgBest(pg)}${_dpgLists(pg)}${_dpgDup(pg)}${ownHtml}
    <div class="small" style="color:var(--faint);margin-top:6px">${_dpgEsc(built)} Real points: ${_dpgEsc(pg.points_source || "")}. Hindsight only: nothing here changes a board.</div></details>`;
}
