"use strict";

const $ = (id) => document.getElementById(id);

// True while the user is typing in a field or has an inline form open, so
// auto-refresh can skip a beat instead of wiping what they're entering.
function uiBusy() {
  const a = document.activeElement;
  if (a && ["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName)) return true;
  if (document.querySelector(".buyform:not(.hidden)")) return true;
  if (comboBuilding) return true;  // don't re-render the maker mid-build
  return false;
}

// Kalshi's combo payout ceiling, used only to LABEL the max-bet buttons. The
// server owns the real value (combo_engine.MAX_PAYOUT_X, overridable by env), so
// every max-bet response carries cap_x and this is updated from it - the default
// here just has to be right often enough to render a sensible button before the
// first build.
let MAX_BET_X = 435;
function noteMaxBetCap(d) {
  const c = (d && (d.cap_x || (d.parlay && d.parlay.cap_x) || (d.combo && d.combo.cap_x)));
  if (c && c > 1) MAX_BET_X = c;
}

// ---- Subscription tiers ---------------------------------------------------
let TIERMATRIX = null;
const TIER_RANK = { free: 0, pro: 1, edge: 2, owner: 3 };
// The server is the source of truth (it returns 'owner' until gating is enforced).
function getTier() { return (TIERMATRIX && TIERMATRIX.current) || localStorage.getItem("tier") || "owner"; }
function setTier(t) {
  localStorage.setItem("tier", t);
  document.cookie = "tier=" + t + ";path=/;max-age=31536000;samesite=lax";
}
// The tier the user has SELECTED (lets the owner preview the customer view).
function selectedTier() {
  const s = $("tierSel");
  return (s && s.value) || localStorage.getItem("tier") || "owner";
}
// God mode: only the owner sees the data/diagnostics panels (track records,
// recorder logs, backtests). Everyone else just gets the service - no fluff.
// True only when the server resolves us to owner AND owner is selected, so a
// previewed (or, once enforced, a real) lower tier hides the data.
function isOwner() {
  const resolved = (TIERMATRIX && TIERMATRIX.current) || "owner";
  return resolved === "owner" && selectedTier() === "owner";
}
function tierHasFeature(feature) {
  const min = TIERMATRIX && TIERMATRIX.feature_min ? TIERMATRIX.feature_min[feature] : null;
  if (!min) return true;
  return TIER_RANK[getTier()] >= TIER_RANK[min];
}
function tierMaxSims() {
  const t = TIERMATRIX && TIERMATRIX.tiers[getTier()];
  return t ? t.max_sims : 1000;
}
function tierLabel(t) {
  return (TIERMATRIX && TIERMATRIX.tiers[t] && TIERMATRIX.tiers[t].label) || t;
}
// A small 🔒 badge for a feature the current tier can't use.
function lockTag(feature) {
  if (tierHasFeature(feature)) return "";
  const min = TIERMATRIX.feature_min[feature];
  return `<span class="locktag" style="color:var(--accent);font-size:.78rem" title="Requires ${tierLabel(min)}">🔒 ${tierLabel(min)}</span>`;
}
// Inline upgrade prompt from a 402 response body.
function upgradeNote(d) {
  const t = d.required_tier;
  return `<div class="note" style="border:1px solid var(--accent);color:var(--accent)">🔒 ${d.message || "Upgrade required."}
    <button class="track-mini primary-mini" onclick="window.bumpTier('${t}')">Switch to ${tierLabel(t)}</button></div>`;
}
window.bumpTier = (t) => { setTier(t); const s = $("tierSel"); if (s) s.value = t; location.reload(); };
function simRunsValue() { const s = $("simRuns"); return s ? parseInt(s.value, 10) || 1000 : 1000; }
function gateSimRuns() {
  const sel = $("simRuns"); if (!sel) return;
  const max = tierMaxSims();
  [...sel.options].forEach((o) => {
    const v = parseInt(o.value, 10);
    o.disabled = v > max;
    o.textContent = o.value.replace(/(\d)(?=(\d{3})+$)/g, "$1,") + (v > max ? " 🔒" : "");
  });
  if (parseInt(sel.value, 10) > max) sel.value = String(Math.min(max, 1000));
}
function applyTierUI() {
  const t = getTier();
  const info = TIERMATRIX && TIERMATRIX.tiers[t];
  if ($("tierHint") && info) {
    $("tierHint").textContent = t === "owner"
      ? "👑 God mode - full access (tiers not enforced)"
      : `${info.price} · up to ${info.max_sims.toLocaleString()} sim runs`;
  }
  if ($("dfsLock")) $("dfsLock").innerHTML = lockTag("dfs");
  gateSimRuns();
  // Hide all owner-only data/diagnostics panels for non-owner tiers.
  document.body.classList.toggle("tier-locked", !isOwner());
}

// ---- Kelly bet sizing -----------------------------------------------------
function getBankroll() { return parseFloat(localStorage.getItem("bankroll")) || 0; }
function getKellyMult() { const v = localStorage.getItem("kellyMult"); return v == null ? 0.5 : parseFloat(v); }
function kellyFraction(prob, costCents) {
  if (prob == null || costCents == null || costCents <= 0 || costCents >= 100) return 0;
  // Size against the EFFECTIVE cost: price + Kalshi's taker fee (~7¢·p·(1−p)),
  // so a thin gross edge that the fee eats sizes to zero instead of a real bet.
  const eff = costCents + 7 * (costCents / 100) * (1 - costCents / 100);
  if (eff >= 100) return 0;
  return Math.max(0, (100 * prob - eff) / (100 - eff));
}
// Returns a sizing string for a bet, or "" if there's no edge / no bankroll set.
function stakeText(prob, costCents) {
  const bank = getBankroll(), mult = getKellyMult();
  if (!bank || !mult) return "";
  const f = kellyFraction(prob, costCents) * mult;
  if (f <= 0) return "";
  const dollars = bank * f;
  const contracts = Math.floor(dollars / (costCents / 100));
  if (contracts < 1) return "";
  const label = mult === 1 ? "full" : mult === 0.25 ? "¼" : "½";
  return `💰 Stake <b>$${dollars.toFixed(2)}</b> (~${contracts} @ ${costCents}¢, ${label}-Kelly)`;
}

function fmtCountdown(secs) {
  if (secs <= 0) return "closed";
  const m = Math.floor(secs / 60);
  const s = Math.floor(secs % 60);
  if (m >= 60) {
    const h = Math.floor(m / 60);
    return `${h}h ${m % 60}m`;
  }
  return `${m}m ${s}s`;
}
function badge(rec, strength) {
  const cls = rec === "BUY YES" ? "yes" : rec === "BUY NO" ? "no" : "hold";
  const lean = strength === "lean" ? " lean" : "";
  const tag = strength === "lean" ? " (lean)" : strength === "strong" ? " ★" : "";
  return `<span class="badge ${cls}${lean}">${rec}${tag}</span>`;
}

// Site-wide calibration audit, fetched once and cached. Returns a small note for
// a given model, or "" when it's a no-op / no data.
let _calReport = null;
async function calNote(model, label) {
  try {
    if (_calReport === null) _calReport = await (await fetch("/api/calibration")).json();
    const c = _calReport && _calReport[model];
    if (!c) return "";
    if (c.n >= 40 && Math.abs(c.t - 1) >= 0.03) {
      const verb = c.t > 1 ? "reining in overconfidence" : "sharpening (was underconfident)";
      return `<div class="small calnote" style="color:var(--muted);margin:2px 0 8px">🎯 Calibrated ${label}: <b>${(+c.t).toFixed(2)}×</b> - ${verb}, fit on ${c.n} settled markets.</div>`;
    }
    if ((c.logged || 0) > 0)
      return `<div class="small calnote" style="color:var(--muted);margin:2px 0 8px">🎯 Calibration for ${label}: <b>accruing</b> - ${c.logged} prediction${c.logged > 1 ? "s" : ""} logged, ${c.n} graded so far. Auto-activates once enough markets settle.</div>`;
    return "";
  } catch (e) { return ""; }
}
// Append the calibration note to a summary box, replacing any prior one. The
// note fetch is async and its render function reruns on every poll/refresh, so
// without this de-dup the banners stack up (one per refresh).
function appendCalNote(elId, model, label) {
  calNote(model, label).then((h) => {
    const el = $(elId);
    if (!el) return;
    el.querySelectorAll(".calnote").forEach((n) => n.remove());
    if (h) el.insertAdjacentHTML("beforeend", h);
  });
}

// ---- Baseball insights ----------------------------------------------------
// Format an ISO start time for a tile in MOUNTAIN TIME, regardless of the
// viewer's device zone (e.g. "5:15 PM MT"). "" if there's no usable time.
function fmtStartTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  const opt = { hour: "numeric", minute: "2-digit" };
  try {
    return `${d.toLocaleTimeString("en-US", { ...opt, timeZone: "America/Denver" })} MT`;
  } catch (e) {
    return d.toLocaleTimeString([], opt);
  }
}

// Kickoff DAY and clock in MOUNTAIN TIME from ESPN's UTC stamp. Never slice the
// string: "2026-12-07T01:20Z" is Sunday 6:20 PM MT, and its first ten characters
// say Monday (the NFL cards printed the UTC date, so every night game sat a day
// late -- Thursday's 6:15 PM MT kickoff read Friday).
function mtDayLabel(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  try {
    return d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "America/Denver" });
  } catch (e) { return ""; }
}
function mtWhen(iso) {
  const day = mtDayLabel(iso), t = fmtStartTime(iso);
  return day && t ? `${day}, ${t}` : (day || t);
}
// An epoch (seconds) as "Sun 6:12 PM MT" -- a "last updated" stamp.
function mtStamp(epoch) {
  if (!epoch) return "";
  const d = new Date(epoch * 1000);
  if (isNaN(d.getTime())) return "";
  try {
    return `${d.toLocaleDateString("en-US", { weekday: "short", timeZone: "America/Denver" })} ${d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/Denver" })} MT`;
  } catch (e) { return ""; }
}
// A game's when-line: MT day + clock, or just the day for a schedule derived
// from Kalshi's ticker (date_approx: the stamp is a placeholder, not a kickoff).
function nflGameWhen(g) {
  if (!g || !g.date) return "";
  if (g.date_approx) {
    const d = new Date(`${g.date.slice(0, 10)}T12:00:00Z`);
    return isNaN(d.getTime()) ? "" : d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" }) + " (day only)";
  }
  return mtWhen(g.date);
}
// W-L or W-L-T (a tie only when there is one, as ESPN writes it).
function nflRec(r) {
  return `${r.wins}-${r.losses}${r.ties ? `-${r.ties}` : ""}`;
}
// Final / live / pre-game, from the schedule state the server read most recently.
function nflStatusChip(g) {
  const sc = g.away_score != null && g.home_score != null ? `${g.away} ${g.away_score}–${g.home_score} ${g.home}` : "";
  if (g.state === "post") return `<b>${escapeHtml(g.status_detail || "Final")}${sc ? `: ${sc}` : ""}</b>`;
  if (g.state === "in") return `<span style="color:#e0566a">🔴 ${escapeHtml(g.status_detail || "live")}${sc ? ` · ${sc}` : ""}</span>`;
  return "";
}
// The futures board's record column is ESPN's standings (read at records_asof);
// the sim's own figures are as of its run -- say so, and name the clubs the
// standings have moved past.
function nflRecsNote(d) {
  const bits = [];
  if (d.records_asof) bits.push(`records: ESPN standings ${mtStamp(d.records_asof)}`);
  const nb = (d.sim_behind || []).length;
  if (nb) bits.push(`<span title="${escapeHtml((d.sim_behind || []).join(", "))}" style="color:#e0a040">the simulation predates a finished game for ${nb} team${nb === 1 ? "" : "s"} - it refreshes at its next run</span>`);
  return bits.join(" · ");
}
function nflAsofLine(a) {
  if (!a) return "";
  const bits = [];
  if (a.board) bits.push(`simulated ${mtStamp(a.board)}`);
  if (a.schedule) bits.push(`schedule &amp; scores ${mtStamp(a.schedule)}`);
  if (a.records) bits.push(`records ${mtStamp(a.records)}`);
  return bits.length ? `updated: ${bits.join(" · ")}` : "";
}

function liveHeader(g) {
  const lv = g.live || {};
  const aR = lv.away_runs, hR = lv.home_runs;
  if (lv.is_live) {
    const half = lv.inning_state ? `${lv.inning_state} ${lv.inning}` : "";
    return `<div class="livebox live">🔴 LIVE · ${half}<span class="score">${g.away_abbr} ${aR ?? 0} – ${hR ?? 0} ${g.home_abbr}</span></div>`;
  }
  if (lv.is_final) {
    return `<div class="livebox final">FINAL<span class="score">${g.away_abbr} ${aR ?? 0} – ${hR ?? 0} ${g.home_abbr}</span></div>`;
  }
  const t = fmtStartTime(g.start);
  return `<div class="livebox sched">${t ? `🕒 ${t}` : (g.status || "Scheduled")}</div>`;
}

function renderProps(g) {
  const p = g.props;
  if (!p) return "";
  const rl = p.run_line;
  const totals = p.totals.map((t) =>
    `${t.line} <b>O ${t.over_pct}%</b> / U ${t.under_pct}%`).join(" &nbsp;·&nbsp; ");
  const hitCols = (side, label) => {
    const h = side;
    if (!h) return `<div><div class="teamhdr">${label}</div><div class="small">lineup not posted yet</div></div>`;
    const tt = h.team_total_hits;
    const rows = h.batters.map((b) =>
      `<div class="hitrow"><span>${b.name}</span><span>1+ <b>${b.hit1_pct}%</b> · 2+ ${b.hit2_pct}%</span></div>`).join("");
    return `<div>
      <div class="teamhdr">${label}</div>
      <div class="small">Team hits o/u <b>${tt.line}</b>: over <b>${tt.over_pct}%</b></div>
      ${rows}
    </div>`;
  };
  const liveTag = p.props_live
    ? ` <span class="ev pos" style="font-size:.8em">● LIVE - updates with the score</span>` : "";
  return `<details class="props">
    <summary>📊 Props &amp; odds - run line, totals, hit props${liveTag}</summary>
    <div class="propgrid">
      <div class="propcard">
        <div class="teamhdr">Run line - Kalshi "wins by over X" (adjustable)</div>
        ${[[rl.home, rl.home_by], [rl.away, rl.away_by]].map(([tm, by]) => by
          ? `<div class="small"><b>${tm} by over</b> ` + Object.entries(by).map(([m, p]) => `${(+m - 0.5)} <b>${p}%</b>`).join(" · ") + `</div>`
          : `<div class="small"><b>${tm} by over 1.5</b>: <b>${tm === rl.home ? rl.home_by2_pct : rl.away_by2_pct}%</b></div>`).join("")}
        <div class="small" style="color:var(--muted)">Pre-game Kalshi books 1.5 / 2.5 / 3.5; once a game is live and the runs are in it adds 4.5 or drops back to 2.5, and this follows whatever it lists.</div>
        <div class="teamhdr" style="margin-top:8px">Total runs (model ${p.model_total})</div>
        <div class="small">${totals}</div>
      </div>
      <div class="propcard">
        <div class="teamhdr">Hit props (1+ / 2+ hits)</div>
        <div class="hitgrid">
          ${hitCols(p.hits_away, g.away_abbr)}
          ${hitCols(p.hits_home, g.home_abbr)}
        </div>
      </div>
    </div>
  </details>`;
}

function spLine(sp) {
  if (!sp || sp.era == null) return `${sp && sp.name ? sp.name : "TBD"} <span style="color:var(--border)">(no stats)</span>`;
  const hand = sp.hand ? `${sp.hand}HP` : "";
  const recent = sp.recent_era != null ? ` · last5 <b>${sp.recent_era}</b> ERA` : "";
  const fip = sp.fip != null ? `, <b>${sp.fip}</b> FIP` : "";
  const wl = sp.exp_ip != null ? ` · <span title="expected innings this start, from his workload history - sizes the K ladder">~${sp.exp_ip} IP tonight</span>` : "";
  const ip = sp.ip != null && isFinite(+sp.ip) ? Math.round(+sp.ip * 10) / 10 : sp.ip;
  // Fastball-velocity fatigue flag: velocity moves BEFORE results do. A last
  // start 1+ mph under his season average = dead arm / injury risk the ERA
  // hasn't priced; the model already docked him for it.
  let velo = "";
  const v = sp.velo;
  if (v && v.delta != null) {
    if (v.delta <= -1.0) velo = ` · <b style="color:var(--no)" title="${v.type} averaged ${v.recent} mph in his last start (${v.date}, ${v.n} thrown) vs ${v.season} season avg - velocity drops predict blowups before ERA does; the model docks him ~3% runs allowed per mph">🔻 velo ${v.delta} mph</b>`;
    else if (v.delta >= 1.0) velo = ` · <b style="color:var(--yes)" title="${v.type} averaged ${v.recent} mph in his last start vs ${v.season} season avg - the arm is live">▲ velo +${v.delta}</b>`;
  }
  return `${sp.name} (${hand}) - <b>${sp.era}</b> ERA${fip}, <b>${sp.whip}</b> WHIP, ${ip} IP${recent}${wl}${velo}`;
}

// Tonight's simulated strikeouts against what he has actually done all year.
// The sim number leads because it is the one that knows his pitch budget; the
// season average and high say whether that projection is a normal night for him
// or a reach.
function spKs(k) {
  if (!k) return "";
  const shown = k.sim_k != null ? k.sim_k : k.proj;
  if (shown == null) return "";
  const src = k.sim_k != null
    ? `title="Mean strikeouts across the game simulations - pitch-count aware, so an arm that burns its budget early is capped rather than projected forward. Poisson model says ${k.proj != null ? k.proj : "-"}."`
    : `title="Closed-form projection (regressed K/9 × expected innings). The simulation hasn't run for this game yet."`;
  // Thin season: an average and a "high" off one or two starts is a stat line,
  // not a tendency. Say the sample instead of implying a trend.
  const thin = k.gs != null && k.gs < 5;
  let season = "";
  if (k.avg != null) {
    const v = k.vs_avg;
    const tag = (v != null && Math.abs(v) >= 1.0)
      ? ` <span class="${v > 0 ? "ev pos" : "ev neg"}" title="tonight's projection vs his own season average">${v > 0 ? "+" : ""}${v}</span>` : "";
    season = ` · season <b>${k.avg}</b> avg${tag}, high <b>${k.high}</b>`
      + `<span style="color:var(--muted)" title="${thin ? "Only " : ""}${k.gs} start${k.gs === 1 ? "" : "s"} behind these numbers${thin ? " - treat the average and the high as a sample, not a tendency" : ""}"> (${k.gs} GS${thin ? " ⚠" : ""})</span>`;
  }
  const ipTag = k.sim_ip != null
    ? `<span style="color:var(--muted)" title="simulated innings / pitches"> · ~${k.sim_ip} IP, ${k.sim_pitches}p</span>` : "";
  const last5 = (k.recent && k.recent.length)
    ? `<span style="color:var(--muted)" title="strikeouts in his last ${k.recent.length} starts, oldest first"> · last${k.recent.length}: ${k.recent.join("·")}</span>` : "";
  return `<div class="small" ${src}>⚾ Ks tonight <b>${shown}</b>${season}${ipTag}${last5}${dawgTag(k)}</div>`;
}

// "He was an absolute dawg that night" - his best start of the year, when it
// clears both bars (a big number AND well clear of his own average). Only shown
// when it's real, so it keeps meaning something.
function dawgTag(k) {
  const d = k && k.dawg;
  if (!d) return "";
  const where = d.home ? "vs" : "at";
  return `<div class="small" style="color:#f0b429" title="His ceiling game this season: ${d.k} K in ${d.ip} IP, ${d.over_avg} above his season average. The K ladder's top rungs are priced off nights like this being possible.">🐕 <b>DAWG GAME</b> - ${d.k} K in ${d.ip} IP ${where} ${d.opp} on ${d.date} <span style="color:var(--muted)">(+${d.over_avg} over his avg)</span></div>`;
}

// ---- Live game feedback feed (pitch counts, AB-by-AB, live model odds) -----
const _liveFeedTimers = {};
window.toggleLiveFeed = (pk) => {
  const box = $(`lf-${pk}`);
  if (!box) return;
  if (box.dataset.open === "1") {
    box.dataset.open = ""; box.innerHTML = "";
    clearInterval(_liveFeedTimers[pk]); delete _liveFeedTimers[pk];
    return;
  }
  box.dataset.open = "1";
  box.innerHTML = `<div class="small" style="padding:8px">Loading live feed…</div>`;
  const load = async () => {
    // RE-LOOK UP by id every tick (the sim bar's lesson): the slate
    // auto-refresh REPLACES this element every ~20s, so a held node is soon
    // a detached ghost. The old closure read `open` off the ghost, returned
    // early forever, and the interval became IMMORTAL -- one more permanent
    // 20s fetch plus a retained DOM subtree for every feed ever opened,
    // which is how an evening of watching games ate the tab's memory. If
    // the current element is gone or closed, the timer cleans itself up.
    const cur = $(`lf-${pk}`);
    if (!cur || cur.dataset.open !== "1") {
      clearInterval(_liveFeedTimers[pk]);
      delete _liveFeedTimers[pk];
      return;
    }
    if (document.hidden) return;          // backgrounded: idle, don't fetch
    try {
      const d = await (await fetch(`/api/baseball/live/${pk}`)).json();
      const now = $(`lf-${pk}`);
      if (!now || now.dataset.open !== "1") return;
      now.innerHTML = d.error ? `<div class="small">${d.error}</div>` : renderLiveFeed(d);
    } catch (e) {
      const now = $(`lf-${pk}`);
      if (now && now.dataset.open === "1") now.innerHTML = `<div class="small">Live feed unavailable.</div>`;
    }
  };
  clearInterval(_liveFeedTimers[pk]);     // re-opening must never stack timers
  load();
  _liveFeedTimers[pk] = setInterval(load, 20000);   // refresh while open
};

function renderLiveFeed(d) {
  const s = d.state || {};
  const head = `<div class="lf-state"><b>${d.away}</b> ${s.away_runs ?? 0} – ${s.home_runs ?? 0} <b>${d.home}</b>
    · ${s.half || ""} ${s.inning || ""} · ${s.outs ?? 0} out · ${s.status || ""}</div>`;
  const pit = (d.pitchers || []).map((p) => {
    // Our projected outing for the starter: expected innings + pitch budget
    // (walk-aware - a wild arm gets pulled sooner) alongside the K/9 read.
    const proj = (p.starter && (p.model_k9 || p.est_ip))
      ? `<div class="small lf-proj">📊 proj: ${[
          p.model_k9 ? `${p.model_k9} K/9` : null,
          p.est_ip ? `est ${p.est_ip} IP` : null,
          p.est_pitches ? `~${p.est_pitches} pit` : null,
        ].filter(Boolean).join(" · ")}</div>`
      : "";
    return `<div class="lf-pcard">
      <div class="lf-pname">${p.name} <span class="small">${p.team}</span></div>
      <div class="lf-pline"><b>${p.pitches}</b> pitches · ${p.ip} IP · <b>${p.k}</b> K · ${p.bb} BB · ${p.h} H · ${p.er} ER</div>
      <div class="small">season ERA <b>${p.season_era ?? "-"}</b> · WHIP <b>${p.season_whip ?? "-"}</b></div>
      ${proj}
    </div>`;
  }).join("");
  const abBadge = (ev) => {
    const hit = ["Single", "Double", "Triple", "Home Run"].includes(ev);
    const k = ev === "Strikeout";
    return `<span class="lf-ab ${hit ? "hit" : k ? "k" : "out"}" title="${ev}">${ev === "Home Run" ? "HR" : ev === "Strikeout" ? "K" : ev[0]}</span>`;
  };
  const bvpCell = (h) => {
    const s = h.sim_bvp, b = h.bvp;
    if (s) {   // our pitch-by-pitch sim vs the starter - large sample, pure model
      const cls = s.avg >= 0.290 ? "hit" : (s.avg <= 0.215 ? "k" : "");
      const career = b ? ` · real career ${b.h}-${b.ab} (${b.pa} PA)` : "";
      return `<span class="lf-bvp ${cls}" title="Our pitch-by-pitch sim - ${s.pa} simulated matchups vs ${h.vs_pitcher || "the starter"}: AVG ${s.avg} · ${s.k_pct}% K · ${s.hr_pct}% HR · ${s.bb_pct}% BB${career}">${s.avg}<span class="small" style="opacity:.7"> ${s.k_pct}%K</span></span>`;
    }
    if (b) {   // fall back to the real (small-sample) career line while the sim warms
      const avg = b.ab > 0 ? b.h / b.ab : 0;
      const cls = b.ab >= 3 && avg >= 0.35 ? "hit" : (b.ab >= 5 && avg <= 0.12 ? "k" : "");
      const extra = (b.hr ? ` ${b.hr}HR` : "") + (b.so ? ` ${b.so}K` : "");
      return `<span class="lf-bvp ${cls}" title="Real career vs ${h.vs_pitcher || "the starter"}: ${b.h}-for-${b.ab}${extra}, ${b.bb} BB · OPS ${b.ops || "-"} (${b.pa} PA - small sample)">${b.h}-${b.ab}${b.hr ? ` ${b.hr}HR` : ""}</span>`;
    }
    return `<span class="small" style="color:var(--muted)" title="Simulating this matchup pitch-by-pitch… refresh in a moment">…</span>`;
  };
  const rows = (d.hitters || []).map((h) => `<tr>
    <td>${h.order}. ${h.name}</td>
    <td><b>${h.hits}</b>/${h.ab}</td>
    <td>${bvpCell(h)}</td>
    <td class="lf-log">${(h.ab_log || []).map(abBadge).join("")}</td>
    <td>${h.model_hit_pct != null ? h.model_hit_pct + "%" : "-"}</td>
    <td>${h.second_given_first != null ? h.second_given_first + "%" : "-"}</td>
    <td>${h.live_next_hit_pct != null ? h.live_next_hit_pct + "%" : "-"}</td>
  </tr>`).join("");
  return `<div class="lf-wrap">
    ${head}
    <div class="lf-pgrid">${pit}</div>
    <table class="lf-table"><thead><tr>
      <th>Hitter</th><th>H/AB</th>
      <th title="Our pitch-by-pitch sim's read on this hitter vs today's starter - AVG / K% over hundreds of simulated matchups (real career line in the tooltip)">vs SP (sim)</th>
      <th>AB results</th>
      <th title="Model: chance of 1+ hit this game">Hit%</th>
      <th title="Given a hit, chance of a 2nd">2nd</th>
      <th title="Model chance of a hit in his remaining ABs">Next AB</th>
    </tr></thead><tbody>${rows}</tbody></table>
  </div>`;
}

// Scratch / confirmation guard badge: red when a listed starter has been
// scratched (don't bet the stale read), yellow when the read is provisional
// (starter TBD or lineups not posted), green once the lineups are confirmed.
function confirmBadge(g) {
  const c = g.confirm;
  if (!c || c.level === "final") return "";
  if (c.level === "scratch") return `<div class="cfbadge cf-scratch">🔴 ${c.note}</div>`;
  if (c.level === "provisional") return `<div class="cfbadge cf-prov">🟡 ${c.note}</div>`;
  if (c.home_lineup === "confirmed" && c.away_lineup === "confirmed")
    return `<div class="cfbadge cf-ok">🟢 Lineups confirmed · starters set</div>`;
  return "";
}

function renderGame(g) {
  const pct = Math.round(g.pick_prob * 100);
  const edge = g.edge_cents;
  const cls = edge != null && edge >= 5 ? "bbgame edge" : "bbgame";
  const ht = g.home_team, at = g.away_team;
  const netTxt = g.net_edge_cents != null
    ? ` <span class="small" style="color:var(--muted)" title="Kalshi taker fee ~${g.fee_cents}¢">(net ${g.net_edge_cents >= 0 ? "+" : ""}${g.net_edge_cents}¢ after fee)</span>` : "";
  let market = g.pick_price_cents != null
    ? `Kalshi ${g.pick_price_cents}¢ · <b class="${edge >= 0 ? "ev pos" : "ev neg"}">${edge >= 0 ? "+" : ""}${edge}¢ edge</b>${netTxt}`
    : `<span style="color:var(--muted)">no Kalshi price matched</span>`;
  // De-vig: the ask you pay includes the overround (both teams' asks sum to >100).
  // edge-vs-fair strips it out, so you can tell a genuine model disagreement from
  // just the vig - a small negative vs the ASK but ~0 vs FAIR means the model
  // agrees with Kalshi and you're only seeing the house margin.
  if (g.fair_prob != null && g.edge_vs_fair != null) {
    const ef = g.edge_vs_fair;
    market += ` <span class="small" style="color:var(--muted)" title="Kalshi's two team asks sum to ${(100 + (g.vig_cents || 0)).toFixed(0)}¢ - the ${g.vig_cents}¢ over 100 is the vig. Fair strips it out.">· vs fair ${g.fair_prob}¢ <b class="${ef >= 0 ? "ev pos" : "ev neg"}">${ef >= 0 ? "+" : ""}${ef}</b> <span style="opacity:.7">(vig ${g.vig_cents}¢)</span></span>`;
  }
  if (g.pick_price_cents != null) {
    const st = stakeText(g.pick_prob, g.pick_price_cents);
    if (st) market += ` · ${st}`;
  }
  const rec = (t) => (t.wins != null ? `${t.wins}-${t.losses} (${t.run_diff >= 0 ? "+" : ""}${t.run_diff})` : "");
  // platoon: away offense faces the home starter's hand, and vice-versa
  const plat = (off, oppSp) => off.ops_vs_opp_hand
    ? ` (vs ${oppSp.hand}HP <b>${off.ops_vs_opp_hand}</b>)` : "";
  const lf = (t) => {
    if (t.lineup_factor == null) return "";
    const arrow = t.lineup_factor > 1.02 ? " ▲" : t.lineup_factor < 0.98 ? " ▼" : "";
    return ` · lineup OPS <b>${t.lineup_ops}</b>${arrow}`;
  };
  // Bullpen fatigue: arms scored on recent PITCH LOAD, not on having appeared.
  // Those over the line sit out tonight's sim, so the pen loses those specific
  // pitchers and keeps the rest of its pecking order.
  const bpf = (t) => {
    const f = t.bullpen_fatigue;
    if (!f || !f.count) return "";
    const arms = (f.arms || []).join(", ");
    const pct = Math.round((f.factor - 1) * 100);
    const tip = `Sitting tonight: ${arms || "none named"}. Scored on pitches thrown over the last 3 days, weighted toward yesterday, so a short outing on back-to-back days is not treated as a heavy workload.`;
    return `<div class="small" style="color:var(--no)" title="${tip}">🔋 Bullpen fatigue: <b>${f.count}</b> arm${f.count > 1 ? "s" : ""} gassed (+${pct}% pen RA9 → leans OVER)</div>`;
  };
  // Home-plate umpire. Shown whenever the crew is posted, even at a neutral
  // zone - "who is calling it" is the question, and "this one is average" is a
  // real answer. The effects are the measured whole-game slopes, already shrunk
  // toward league by his sample and already net of ABS challenges.
  const u = g.umpire;
  let umpLine = "";
  if (u && u.name) {
    if (!u.known) {
      umpLine = `<div class="small" style="color:var(--muted)">⚖️ HP umpire <b>${escapeHtml(u.name)}</b> - no tracked sample yet, treated as neutral</div>`;
    } else {
      const b = u.bias || 0;
      const lean = b > 0.008 ? "big zone" : b < -0.008 ? "tight zone" : "neutral zone";
      const cls = Math.abs(b) < 0.008 ? "" : (b > 0 ? "ev neg" : "ev pos");  // big zone = fewer runs
      const eff = [];
      if (u.k_effect) eff.push(`${u.k_effect > 0 ? "+" : ""}${u.k_effect} K`);
      if (u.r_effect) eff.push(`${u.r_effect > 0 ? "+" : ""}${u.r_effect} runs`);
      const effTxt = eff.length ? ` → <b class="${cls}">${eff.join(", ")}</b> on the game` : "";
      umpLine = `<div class="small" title="Called-strike rate on borderline pitches vs league, shrunk toward average by his own sample (${u.n || 0} tracked borderline calls; raw ${u.raw != null ? (u.raw > 0 ? "+" : "") + (100 * u.raw).toFixed(1) + "pp" : "-"}). Built from POST-REVIEW call codes, so ABS challenges are already netted out. A big zone means more strikeouts and fewer runs; it hits both offenses, so it moves the total and the K ladder but cancels in the moneyline.">⚖️ HP umpire <b>${escapeHtml(u.name)}</b> - ${lean} (${b > 0 ? "+" : ""}${(100 * b).toFixed(1)}pp)${effTxt}</div>`;
    }
  }
  const w = g.weather;
  let wxLine = "";
  if (w && w.roof === "fixed") {
    // Fixed dome: weather has zero effect - say so instead of a misleading wx line.
    wxLine = `<div class="small">🏟️ ${w.stadium || "Indoor"}: <b>dome</b> - weather neutral (no wind/temp effect on runs)</div>`;
  } else if (w && w.available) {
    const rp = w.run_pct;
    const runTag = (rp != null && Math.abs(rp) >= 0.3)
      ? ` → <b class="${rp > 0 ? "ev pos" : "ev neg"}">${rp > 0 ? "+" : ""}${rp}% runs</b>` : "";
    // Retractable roof: say what the PREDICTED state is (measured per-park
    // policy vs outdoor temp), not a vague "half weight". A closed roof means
    // indoor 72° and calm — the outdoor numbers on this line mostly don't reach
    // the game.
    let roofTag = "";
    if (w.roof === "retractable") {
      const rc = w.roof_closed_pct;
      roofTag = rc == null ? ` · <b>retractable roof</b> (state unknown - weather at half weight)`
        : rc >= 60 ? ` · <b title="each park's real closure policy, measured from a season of observed roof states vs outdoor temperature">roof likely CLOSED (${rc}%)</b> - weather mostly neutralized`
        : rc <= 25 ? ` · <b title="each park's real closure policy, measured from a season of observed roof states vs outdoor temperature">roof likely open (${100 - rc}%)</b> - weather applies`
        : ` · <b>roof ~${rc}% to be closed</b> - weather partially applied`;
    }
    wxLine = `<div class="small">🌤️ ${w.stadium}: <b>${w.temp_f}°F</b>, wind ${w.wind_mph}mph ${w.wind_dir} - ${w.wind_effect}${runTag}${w.precip_pct ? ` · ${w.precip_pct}% precip` : ""}${w.summary ? ` · ${w.summary}` : ""}${roofTag} <span style="color:var(--border)">[${w.source}]</span></div>`;
  }
  return `<div class="${cls}" data-pk="${g.game_pk}">
    <div class="top">
      <div>
        <div class="matchup">${g.matchup}</div>
        <div class="pick">Pick: ${g.pick} &nbsp;(${g.pick_pct}%) · conf ${g.confidence}%</div>
      </div>
      ${liveHeader(g)}
    </div>
    <div class="winbar"><div class="fill" style="width:${pct}%"></div>
      <div class="lbl">${g.away_name.split(" ").pop()} ${Math.round(g.p_away*100)}% - ${Math.round(g.p_home*100)}% ${g.home_name.split(" ").pop()}</div>
    </div>
    ${g.p_home_deep != null ? `<div class="small" style="color:var(--muted)" title="The win% above blends two models: the factor model (team OPS/pitching/platoon/defense/bullpen-fatigue Pythagorean) and the deep player engine (per-player Statcast rates, arsenal matchups, platoon splits, TTO, real bullpen chains, pinch hitters, steals) at 65/35.">🧬 factor model ${Math.round(g.p_home_model*100)}% · deep player engine ${Math.round(g.p_home_deep*100)}% home</div>` : ""}
    ${confirmBadge(g)}
    ${g.in_game ? `<div class="small" style="color:var(--no)">📈 Live in-game win probability - ${g.in_game.state} ${g.in_game.inning}, ${g.in_game.outs} out${g.in_game.on_base.length ? `, runners on ${g.in_game.on_base.join("/")}` : ", bases empty"}</div>
    <button class="track-mini" style="margin-top:6px" onclick="toggleLiveFeed(${g.game_pk})">📡 Live feed - pitches · AB results · model odds</button>
    <div id="lf-${g.game_pk}" class="livefeed"></div>` : ""}
    <div class="small">Expected runs: <b>${g.exp_runs_away}</b> ${g.away_abbr} - <b>${g.exp_runs_home}</b> ${g.home_abbr} · total <b>${g.exp_total}</b> (park ${g.park_factor})</div>
    ${wxLine}
    ${umpLine}
    <div class="matchgrid">
      <div>
        <div class="teamhdr">${g.away_abbr} ${rec(at)} · away</div>
        <div class="small">SP: ${spLine(g.away_sp)}</div>
        ${spKs(g.away_sp_ks)}
        <div class="small">Team OPS <b>${at.ops}</b>${plat(at, g.home_sp)} · ${at.rpg} R/G · bullpen <b>${at.bullpen_era}</b> ERA, ${at.bullpen_whip} WHIP${lf(at)}</div>
        ${bpf(at)}
      </div>
      <div>
        <div class="teamhdr">${g.home_abbr} ${rec(ht)} · home</div>
        <div class="small">SP: ${spLine(g.home_sp)}</div>
        ${spKs(g.home_sp_ks)}
        <div class="small">Team OPS <b>${ht.ops}</b>${plat(ht, g.away_sp)} · ${ht.rpg} R/G · bullpen <b>${ht.bullpen_era}</b> ERA, ${ht.bullpen_whip} WHIP${lf(ht)}</div>
        ${bpf(ht)}
      </div>
    </div>
    <div class="small" style="margin-top:8px">${market}</div>
    ${renderProps(g)}
  </div>`;
}

// Combo maker state + builder.
let bbCombosData = null;
let bbSlateGames = [];
let bbSlateSort = "confidence";

// Sort the slate for display. Live/soon games always float when sorting by start.
function sortSlateGames(games) {
  const g = games.slice();
  const isLive = (x) => (x.live && (x.live.is_live || x.live.state === "Live")) ? 0 : 1;
  // Strikeout sorts read BOTH starters and take the bigger - the card is a game,
  // and a game is interesting for a K angle if either arm is.
  const kOf = (x, field) => Math.max(
    ((x.home_sp_ks || {})[field] ?? -1),
    ((x.away_sp_ks || {})[field] ?? -1));
  const simK = (x) => Math.max(
    ((x.home_sp_ks || {}).sim_k ?? (x.home_sp_ks || {}).proj ?? -1),
    ((x.away_sp_ks || {}).sim_k ?? (x.away_sp_ks || {}).proj ?? -1));
  // "Dawg" ranks by how far a starter's best night sits above his own average,
  // not by the raw high - a 10-K game from someone who fans 9 a start is his
  // Tuesday, and the point of the sort is finding the arms with a real ceiling.
  const dawgOf = (x) => Math.max(
    (((x.home_sp_ks || {}).dawg || {}).over_avg ?? -1),
    (((x.away_sp_ks || {}).dawg || {}).over_avg ?? -1));
  const cmp = {
    confidence: (a, b) => (b.pick_prob || 0) - (a.pick_prob || 0),
    total:      (a, b) => (b.exp_total || 0) - (a.exp_total || 0),
    edge:       (a, b) => (b.edge_cents ?? -999) - (a.edge_cents ?? -999),
    ks:         (a, b) => simK(b) - simK(a),
    kshigh:     (a, b) => kOf(b, "high") - kOf(a, "high"),
    kdawg:      (a, b) => dawgOf(b) - dawgOf(a) || simK(b) - simK(a),
    start:      (a, b) => isLive(a) - isLive(b)
                          || (Date.parse(a.start || 0) || 0) - (Date.parse(b.start || 0) || 0),
  }[bbSlateSort] || null;
  return cmp ? g.sort(cmp) : g;
}

// Re-render just the game cards in the current sort order (preserves open props).
function renderSlateGames() {
  const box = $("bbGames");
  if (!box || !bbSlateGames.length) return;
  const open = new Set();
  box.querySelectorAll(".bbgame[data-pk] details.props[open]").forEach((el) =>
    open.add(el.closest(".bbgame").dataset.pk));
  box.innerHTML = sortSlateGames(bbSlateGames).map(renderGame).join("");
  open.forEach((pk) => {
    const el = box.querySelector(`.bbgame[data-pk="${pk}"] details.props`);
    if (el) el.open = true;
  });
}

window.setSlateSort = (v) => { bbSlateSort = v; renderSlateGames(); };
let parlayLegs = 3;
let parlayTarget = 65;
let parlayCap = 0;          // 0 = no ceiling; >0 turns the floor into a band
let parlayPayout = 0;
// What the user has TYPED into the combo makers, keyed by control id. The
// board re-renders itself while warming ("refreshing the board"), and the
// maker's inputs used to be rebuilt from globals that only update when Build
// is pressed -- so typing 55 into the payout box and watching a refresh put
// it back was the reported bug, verbatim. One delegated listener catches
// every keystroke; the renderers read this map first, defaults second.
const comboFormVals = {};
for (const evName of ["input", "change"]) {
  document.addEventListener(evName, (ev) => {
    const t = ev.target;
    if (t && t.id && /^(combo|nflCombo)(Target|Cap|N|Payout|Objective|LegsMode|Conn|PayoutMode|SameGame|Sides|MinEdge)$/.test(t.id)) {
      comboFormVals[t.id] = t.type === "checkbox" ? t.checked : t.value;
      if (t.id === "comboSides" || t.id === "comboTarget" || t.id === "comboMinEdge") updateComboSidesHint();
    }
  });
}

// YES-only asks for a DIRECTION; the confidence floor asks for a probability,
// and the two silently contradict each other for rare events: a home run is a
// ~12% shot, so a 55% floor leaves the YES pool empty and the maker can only
// answer with fades. Say so the moment the combination is set, not after a
// two-minute build comes back with nothing.
function updateComboSidesHint() {
  const el = $("comboSidesHint");
  if (!el) return;
  const side = ($("comboSides") || {}).value || comboSidesPref;
  const floor = parseFloat(($("comboTarget") || {}).value);
  if (side === "yes" && floor > 25) {
    el.innerHTML = `⚠️ <b>YES only</b> with <b>each leg ≥ ${floor}%</b>: home runs (8-20%) and steals (5-25%) never clear that, so the pool will be empty or all favorites. Drop it to about <b>5%</b> to rank the likeliest longshots.`;
  } else if (side === "yes") {
    el.innerHTML = `✅ YES only - every leg is something HAPPENING, ranked likeliest first within your floor.`;
  } else if (side === "no") {
    el.innerHTML = `🚫 NO only - every leg is a fade (the event NOT happening).`;
  } else {
    el.innerHTML = "";
  }
  const me = ($("comboMinEdge") || {}).value;
  if (me !== "" && me != null) {
    el.innerHTML += `${el.innerHTML ? "<br/>" : ""}🎯 <b>Edge mode</b>: only legs where our model beats Kalshi's price by ≥ <b>${me}¢</b> (the pre-blend number - the maker's shown odds stay market-blended). Real edges that big are rare: 3-8¢ finds bets, 10¢+ may find nothing. The confidence floor above keeps them likely - "each leg ≥ 55%" is what rules out a 16%-vs-9¢ longshot. Overpriced YES markets come in automatically as their <b>NO</b> side (a 59¢ "9+ Ks" our sim puts at 6% shows up as NO with its own edge) - no need for a negative number here; YES-only turns fades off.`;
  }
}
const cfv = (id, dflt) => (comboFormVals[id] !== undefined ? comboFormVals[id] : dflt);

// The DAY, in the app's timezone. new Date().toISOString() is UTC, which
// flips to "tomorrow" at 8pm ET / 7pm CT -- so the baseball page quietly
// rolled a day early every evening while the backend (all ET) still meant
// today: the warmer chased tomorrow's cold slate on the shared core and the
// PC, honestly on today, saw nothing to do.
function todayET(offsetDays = 0) {
  return new Date(Date.now() + offsetDays * 86400000)
    .toLocaleDateString("en-CA", { timeZone: "America/New_York" });
}

// ---- Locked daily slips (presets) -------------------------------------------
// The recipes live server-side as constants (presets.py); these labels are
// display only. Custom = the ordinary maker, untouched.
const _PRESET_TABS = [["custom", "⚙️ Custom"], ["hits5", "🖐️ 5 Hits"],
  ["hr3", "💣 3 HR"], ["ks80", "🔥 Ks 80%+"], ["ml58", "💰 ML 58%+"],
  ["rl80", "📏 RL 80%+"], ["tot80", "📊 Totals 80%+"],
  ["targets", "⚡ 1.5-200×"]];
// The ⚡ tab is ONE tab with four sections - each rung is its own preset
// server-side (own tag, own ledger record, own wall column), but the owner
// asked for one tab, so the tab id maps to these four.
// x15 is the -200 bankroll rung: on the tab, in the ledger, OFF the wall
// (by request -- "practically always hits" makes a dull highlight reel).
const _TARGET_IDS = ["x15", "x2", "x3", "x5", "x10", "x100", "x200"];
// Wall columns are LOGGED TAGS, not tabs: "custom" logs nothing and
// "targets" is four tags wearing one tab, so the wall lists them itself.
const _WALL_COLS = [["hits5", "🖐️ 5 Hits"], ["hr3", "💣 3 HR"],
  ["ks80", "🔥 Ks 80%+"], ["ml58", "💰 ML 58%+"], ["rl80", "📏 RL 80%+"],
  ["tot80", "📊 Totals 80%+"], ["x2", "⚡ Pays 2×"], ["x3", "⚡ Pays 3×"],
  ["x5", "⚡ Pays 5×"], ["x10", "⚡ Pays 10×"], ["x100", "⚡ Pays 100×"],
  ["x200", "⚡ Pays 200×"]];
let _presetSel = "custom";
let _presetData = null, _presetFetchTs = 0, _presetPoll = null;

function showPreset(pid) { _presetSel = pid; applyPresetTab(); }

// Shared fetch (60s cache) for the preset tabs, the wall, and the crown.
async function _fetchPresets() {
  if (_presetData && Date.now() - _presetFetchTs < 60000) return _presetData;
  const r = await fetch("/api/baseball/presets");
  _presetData = await r.json();
  _presetFetchTs = Date.now();
  return _presetData;
}

// The daily crown: the server scores every recipe's CURRENT slip -- fee-aware
// EV, adjusted by the recipe's own graded record once it has one -- and names
// the day's best bet. Decorates the tab row so the verdict is visible without
// opening a single preset.
async function decorateBestBet() {
  try {
    const d = await _fetchPresets();
    const b = d && d.best;
    const line = $("presetBestLine");
    const tabs = $("presetTabs");
    if (!b || !tabs) { if (line) line.innerHTML = ""; return; }
    // A crowned ⚡ rung highlights the tab all four rungs share.
    const crownPid = _TARGET_IDS.includes(b.id) ? "targets" : b.id;
    tabs.querySelectorAll(".preset-tab").forEach((btn) => {
      const crowned = btn.dataset.pid === crownPid;
      btn.style.boxShadow = crowned ? "0 0 0 1px var(--yes)" : "";
      if (crowned && !btn.textContent.startsWith("👑")) btn.textContent = "👑 " + btn.textContent;
      if (!crowned) btn.textContent = btn.textContent.replace(/^👑 /, "");
    });
    if (line) {
      const neg = (b.ev_pct != null && b.ev_pct < 0);
      line.innerHTML = `👑 <b>${neg ? "Least-bad today" : "Best bet today"}: ${b.emoji || ""} ${b.label}</b> - EV <span class="ev ${b.ev_pct >= 0 ? "pos" : "neg"}">${b.ev_pct >= 0 ? "+" : ""}${b.ev_pct}%</span> · ${b.prob_pct}% to cash · pays ${b.payout_x}×${b.record_note ? ` · ${b.record_note}` : ""}${neg ? ` · <span style="color:var(--muted)">even the best recipe is -EV right now; passing is a position too</span>` : ""}`;
    }
  } catch (e) { /* the crown is decoration - never break the slate over it */ }
}

function applyPresetTab() {
  const tabs = $("presetTabs");
  if (!tabs) return;
  decorateBestBet();       // the crown survives the 20s re-render too
  tabs.querySelectorAll(".preset-tab").forEach((b) =>
    b.style.opacity = b.dataset.pid === _presetSel ? "1" : "0.55");
  // BY ID, never by class: renderPresetBox puts its OWN .combomaker inside
  // presetBox, which sits EARLIER in the DOM -- so once any preset had
  // rendered, querySelector(".combomaker") grabbed that inner div and
  // "back to Custom" un-hid the wrong one. The real maker stayed hidden,
  // the in-flight build ticked on invisibly, and the owner rebuilt a slip
  // that was never lost ("go back to custom and it doesn't build").
  const mk = $("comboMaker");
  const box = $("presetBox");
  if (_presetSel === "custom") {
    if (mk) mk.classList.remove("hidden");
    if (box) box.classList.add("hidden");
    if (_presetPoll) { clearInterval(_presetPoll); _presetPoll = null; }
    return;
  }
  if (mk) mk.classList.add("hidden");
  if (box) box.classList.remove("hidden");
  renderPresetBox();
}

async function renderPresetBox() {
  const box = $("presetBox");
  if (!box) return;
  try {
    await _fetchPresets();
  } catch (e) { box.innerHTML = `<div class="small">Couldn't load presets - retrying…</div>`; }
  const d = _presetData;
  if (!d) return;
  if (d.status === "building" || d.error) {
    box.innerHTML = `<div class="small">${d.error || "Building today's preset slips (first run after a deploy)…"}</div>`;
    if (!_presetPoll) _presetPoll = setInterval(() => { _presetFetchTs = 0; renderPresetBox(); }, 8000);
    return;
  }
  if (_presetPoll) { clearInterval(_presetPoll); _presetPoll = null; }
  // The ⚡ tab is four presets wearing one tab - render each rung as its own
  // section through the same renderer every other preset uses.
  const pids = _presetSel === "targets" ? _TARGET_IDS : [_presetSel];
  const sections = [];
  for (const pid of pids) {
    const p = (d.presets || {})[pid];
    if (!p) continue;
    sections.push(_presetSectionHtml(p, (d.records || {})[pid],
                                     d.built_ts, (d.first_starts || {})[pid],
                                     (d.quoting || {})[pid]));
  }
  if (!sections.length) { box.innerHTML = `<div class="small">No such preset.</div>`; return; }
  box.innerHTML = `<div class="combomaker">
    ${sections.join(`<hr style="border:none;border-top:1px solid var(--line,#333);margin:10px 0">`)}
    <div class="small" style="margin-top:6px;color:var(--muted)">Auto-rebuilds when lineups post or starters change · built ${d.age_s != null ? Math.round(d.age_s / 60) + "m ago" : ""} for ${d.date || "today"}</div>
  </div>`;
}

// One preset's section: header, recipe text, slip, ledger badge, record.
// Shared by the single-recipe tabs and the ⚡ tab's four rungs.
// "Built 3:42pm ET, 4.0h before first pitch." The lead is the same quantity
// the slip ledger buckets its graded record by (store._slip_timing), so the
// line on the card and the table under 'Does the timing matter?' are the same
// number -- read one, then the other tells you how that lead has cashed.
function _slipBuiltLine(builtTs, firstStart) {
  if (!builtTs) return "";
  let when;
  try {
    when = new Date(builtTs * 1000).toLocaleTimeString([], {
      hour: "numeric", minute: "2-digit", timeZone: "America/New_York" });
  } catch (e) { return ""; }
  let lead = "";
  if (firstStart) {
    const h = (firstStart - builtTs) / 3600;
    lead = h < 0 ? " · first pitch has passed"
      : ` · <b>${h < 1 ? Math.round(h * 60) + "m" : h.toFixed(1) + "h"}</b> before first pitch`;
  }
  return `<div class="small" style="color:var(--muted)">🕒 built ${when} ET${lead}</div>`;
}
function _presetSectionHtml(p, rec, builtTs, firstStart, quoting) {
  const recLine = rec && rec.graded
    ? `📒 record: <b>${rec.won}-${rec.graded - rec.won}</b> graded (expected ${rec.expected} wins from the claimed odds) · legs ${rec.legs_hit}/${rec.legs}${rec.void ? ` · ${rec.void} void` : ""} · ${rec.logged} logged`
    : `📒 ${rec ? rec.logged : 0} logged, none graded yet - the record builds itself from here`;
  let bodyHtml;
  const it = p.item;
  if (!it) {
    // `wait` (UFC today): the recipe is early, not empty -- its legs sit on
    // books Kalshi has listed but nobody has priced yet.
    bodyHtml = p.wait
      ? `<div class="small" style="margin-top:6px">⏳ ${escapeHtml(p.wait)}</div>`
      : `<div class="small" style="margin-top:6px">Nothing qualifies today - that's the recipe being honest, not broken. (Thin slate, no priced legs above the bar, or lineups not in yet.)</div>`;
  } else {
    const legs = (it.groups || []).map((grp) => (grp.legs || []).map((l) => `
      <li><span class="legtag">${l.type}</span> <span class="legtag" style="${l.side === "no" ? "color:var(--no);border-color:var(--no)" : "color:var(--yes);border-color:var(--yes)"}">${(l.side || "yes").toUpperCase()}</span>
        <b>${l.pick}</b> <span style="color:var(--muted)">${grp.matchup || ""}</span>
        - <b>${l.prob_pct}%</b>${l.market_cents != null ? ` · Kalshi ${l.market_cents}¢${l.market_payout_x ? ` (${l.market_payout_x}×)` : ""}` : " · no market"}</li>`).join("")).join("");
    // An ⚡ rung that couldn't reach its number says so - "closest today"
    // is a different claim from "pays 10×" and the tab must not blur them.
    const missLine = (it.target_payout_x && it.payout_reached === false)
      ? `<div class="small" style="color:var(--muted)">⚠️ nothing reaches ${it.target_payout_x}× today - this is the closest the slate offers.</div>` : "";
    // A top-N recipe on a slate that books fewer: the slip is the likeliest
    // of what exists, and the card says so rather than implying five.
    const shortLine = it.short_slate
      ? `<div class="small" style="color:var(--muted)">⚠️ the slate books fewer than ${it.short_slate} of these at the recipe's rung - this is the likeliest ${it.n_legs}-leg version.</div>` : "";
    // A rung: the target is what KALSHI pays for this exact combo - the
    // legs' asks multiplied, held above the promise by the room a maker's
    // quote needs - and the edge is the sim's odds above what that price
    // implies. Kalshi quotes a combo through a market maker (an RFQ), so the
    // product is the expectation for INDEPENDENT legs; a same-game stack is
    // quoted on its correlation and lands far under it (a 200× rung whose
    // asks multiplied to ~1,600× was quoted 133× on 2026-09-08).
    const basisLine = it.payout_basis === "market"
      ? `<div class="small" style="color:var(--muted)">🎯 built to pay <b>${it.target_payout_x}×</b> on Kalshi: the legs' asks multiply to ${it.kalshi_payout_net_x || "-"}× after the combo fee, against a ${it.target_market_x || it.target_payout_x}× bar${it.quote_room_x ? ` (${it.quote_room_x}× room for the maker's cut)` : ""}, one leg per game so a maker's quote lands near it. The price implies ${it.kalshi_payout_x ? (100 / it.kalshi_payout_x).toFixed(2) : "-"}%; the sim's ${it.combined_prob_pct}% is the edge you're taking.</div>` : "";
    const stacked = (it.groups || []).some((g) => (g.size || (g.legs || []).length) > 1);
    const stackLine = stacked
      ? `<div class="small" style="color:#e0566a">⚠️ same-game stack: Kalshi quotes a combo through a market maker who prices the correlation himself - expect a quote well under what the asks multiply to.</div>` : "";
    const quoteLine = quoting
      ? (quoting.quoted >= quoting.events
          ? `<div class="small" style="color:var(--muted)">🟢 a maker is quoting all ${quoting.events} of this slip's events right now.</div>`
          : `<div class="small" style="color:var(--muted)">⚪ no maker is quoting ${quoting.events - quoting.quoted} of this slip's ${quoting.events} events right now - Kalshi shows "payout unavailable" until one does (quotes tend to appear closer to game time).</div>`)
      : "";
    bodyHtml = `<ul style="margin:6px 0 4px;padding-left:18px">${legs}</ul>
      <div class="small"><b>Combined ${it.combined_prob_pct}%</b> · Kalshi's asks multiply to ${it.kalshi_payout_net_x ? `<b>${it.kalshi_payout_net_x}×</b> after the combo fee` : "-"}${it.ev_pct != null ? ` · EV <span class="ev ${it.ev_pct >= 0 ? "pos" : "neg"}">${it.ev_pct >= 0 ? "+" : ""}${it.ev_pct}%</span>` : ""}${it.n_pool ? ` · <span style="color:var(--muted)" title="priced markets scanned vs how many cleared the recipe's bar - the gap is markets below the floor or without probables, not missing games">${it.n_legs}/${it.n_pool} cleared the bar</span>` : ""}</div>
      ${missLine}${shortLine}${basisLine}${stackLine}${quoteLine}
      ${_slipBuiltLine(builtTs, firstStart)}
      <div class="small" style="color:var(--muted)">${p.logged ? "✅ logged to the slip ledger - it grades itself when the games settle" : `⚠️ ${p.log_note || "not logged"}`}</div>`;
  }
  return `<div>
    <div><b>${p.emoji || ""} ${p.label}</b> <span class="small" style="color:var(--muted)">🔒 locked recipe - no knobs. Want different? That's what Custom is for.</span></div>
    <div class="small" style="color:var(--muted)">${p.desc || ""}</div>
    ${bodyHtml}
    <div class="small" style="margin-top:6px;color:var(--muted)">${recLine}</div>
  </div>`;
}
// Combo-maker controls persist across the 20s auto-refresh (the refresh re-renders
// the maker, so without this the selects snap back to defaults - which used to
// revert AND→OR and detach the in-flight result. See comboBuilding guard below.)
let comboLegsModePref = "prefer";
let comboPayoutModePref = "off";
let comboConnPref = "or";
// Which point on the price/probability frontier the maker returns.
let comboObjectivePref = "balanced";
let comboSidesPref = "both";   // "both" | "yes" | "no" -- which side of a market may be picked
let comboMinEdgePref = "";     // edge mode: min pre-blend model edge in cents ("" = off)
let comboSameGamePref = false;
let comboIncludeLive = false;
let comboGameSel = null;   // null/empty = ALL games; else {pk: true|teamName} selection
let comboBuilding = false; // true while a build is in flight -> pauses auto-refresh

// Prop-type filter for the combo/edge builders. Empty set = all types allowed.
let _mlbTypes = new Set();
const _MLB_TYPES = [["ML", "Moneyline"], ["Total", "Totals"], ["Run line", "Run line"],
  ["Hit", "Hits"], ["HR", "Home runs"], ["Bases", "Total bases"], ["Ks", "Strikeouts"],
  ["RFI", "1st-inn run"], ["HRR", "H+R+RBI"], ["SB", "Stolen bases"], ["RBI", "RBIs"],
  ["Extras", "Extra innings"]];
function mlbTypeChipsHTML() {
  return `<span class="ptchips">` + _MLB_TYPES.map(([v, l]) =>
    `<span class="ptchip${_mlbTypes.has(v) ? " on" : ""}" onclick="toggleMlbType(this,'${v}')">${l}</span>`).join("") + `</span>`;
}
function mlbTypeChipRow() {
  return `<div class="small" style="margin-top:8px">Prop types <span style="color:var(--muted)">(none selected = all)</span>: ${mlbTypeChipsHTML()}</div>`;
}
window.toggleMlbType = (el, t) => {
  if (_mlbTypes.has(t)) { _mlbTypes.delete(t); el.classList.remove("on"); }
  else { _mlbTypes.add(t); el.classList.add("on"); }
};
function mlbTypesParam() {
  return _mlbTypes.size ? "&types=" + [..._mlbTypes].map(encodeURIComponent).join(",") : "";
}

// How many games on the loaded slate are actually under way right now.
function liveGameCount() {
  const gs = (bbCombosData && bbCombosData.games) || [];
  return gs.filter((g) => g.live).length;
}

// Shown whenever live pricing is switched on. Two separate cautions: the board
// is a snapshot that can be stale within a pitch, and a live leg inside a
// multi-game slip drags the whole slip's timing with it.
function liveWarnHtml() {
  if (!comboIncludeLive) return "";
  const n = liveGameCount();
  const multi = (bbCombosData && bbCombosData.games || []).length > 1;
  return `<div class="livewarn">
    <b>⚠️ Live pricing is on</b> - ${n ? `${n} game${n === 1 ? " is" : "s are"}` : "games"} in progress will be
    simulated forward from the current score, count and base-out state, with whatever each
    player has already banked counted toward his line. Prices come from the live Kalshi market.
    <div style="margin-top:4px">This board is a <b>snapshot</b>: one pitch can move it. Re-build right before you place.</div>
    ${multi ? `<div style="margin-top:4px">In a <b>multi-game parlay</b>, a live leg can settle long before the rest - the slip is only decided when every game finishes.</div>` : ""}
  </div>`;
}

window.renderLiveWarn = () => {
  const el = $("liveWarn");
  if (el) el.innerHTML = liveWarnHtml();
};

// Unified combo maker: one box, routes to the same-game-aware (mixed) builder
// when the checkbox is on, else the one-leg-per-game parlay builder.
window.buildCombo = async (maxBet, optimal) => {
  window._comboResume = null;   // a fresh click supersedes any pending reattach
  const out = $("comboOut");
  if (!out) return;
  let n = parseInt(($("comboN") || {}).value, 10); if (isNaN(n) || n < 2) n = 2;
  let t = parseInt(($("comboTarget") || {}).value, 10); if (isNaN(t)) t = 65;
  let c = parseInt(($("comboCap") || {}).value, 10); if (isNaN(c) || c <= 0) c = 0;
  // A ceiling below the floor is meaningless - treat it as "no ceiling" rather
  // than silently building nothing.
  if (c && c < t) c = 0;
  let p = parseFloat(($("comboPayout") || {}).value) || 0;
  if (optimal && !(p > 1)) {
    out.innerHTML = `<div class="small">⚡ Optimal mode needs the one thing it optimizes for: type the payout you want in the <b>×</b> box (e.g. <b>10</b>), then hit the button again. Legs, confidence and games are chosen for you.</div>`;
    return;
  }
  parlayLegs = n; parlayTarget = t; parlayPayout = p; parlayCap = c;
  // Persist the control choices so the auto-refresh re-renders them as-set.
  comboSameGamePref = !!($("comboSameGame") && $("comboSameGame").checked);
  comboLegsModePref = ($("comboLegsMode") || {}).value || "prefer";
  comboPayoutModePref = ($("comboPayoutMode") || {}).value || "off";
  comboConnPref = ($("comboConn") || {}).value || "or";
  comboObjectivePref = ($("comboObjective") || {}).value || "balanced";
  comboSidesPref = ($("comboSides") || {}).value || "both";
  comboMinEdgePref = ($("comboMinEdge") || {}).value ?? "";
  const date = $("bbDate").value;
  // Both modes run through the simulator now, so every leg shows model vs sim.
  // same_game on may stack correlated legs from one game; off = one leg per game.
  comboBuilding = true;
  // Each mode is timed separately -- "optimal" sweeps three per-leg floors and a
  // plain build does one, so pacing them off a shared average would mis-time both.
  const ptok = "c" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  const _stopLoader = simLoader(out,
    maxBet ? `Searching for the likeliest slip that pays ${MAX_BET_X}×…`
    : optimal ? `Solving for the likeliest slip that pays ${p}×…`
    : comboSameGamePref ? "Simulating games (correlated same-game odds)…" : "Simulating every game…",
    maxBet ? "combo:maxbet" : optimal ? "combo:optimal" : "combo:build", ptok);
  try {
    let q = `legs=${n}&target=${t}&payout=${p}&same_game=${comboSameGamePref ? 1 : 0}`
      + `&legs_mode=${comboLegsModePref}&payout_mode=${comboPayoutModePref}&conn=${comboConnPref}`
      + `&include_live=${comboIncludeLive ? 1 : 0}&objective=${comboObjectivePref}`
      + (comboSidesPref !== "both" ? `&sides=${comboSidesPref}` : "")
      + (comboMinEdgePref !== "" ? `&min_edge=${encodeURIComponent(comboMinEdgePref)}` : "")
      + (c ? `&cap=${c}` : "")
      + (maxBet ? "&max_bet=1" : "")
      + (optimal ? "&optimal=1" : "")
      + `&ptok=${ptok}`;
    const selParam = comboSelParam();
    if (selParam) q += `&sel=${encodeURIComponent(selParam)}`;
    q += mlbTypesParam();
    // The build runs in the BACKGROUND: a full slate is minutes of simulation
    // and no HTTP request may live that long (the worker gets killed, which is
    // what took the whole instance down). The server answers 202 immediately and
    // we re-ask until the job is finished, while the progress bar polls the
    // game count. Up to 20 minutes, since a fully cold slate genuinely takes it.
    // A blinked poll must not abort the whole build. The job keeps running
    // server-side and its result is idempotent, so a poll after recovery still
    // collects it. THREE failure shapes have to be survived, and the third was
    // the one that got through: a thrown fetch (counted, up to 8), a response
    // carrying the service worker's offline marker (the SW converts a dead
    // fetch into clean JSON, so it LOOKS like a result and used to end the
    // build with "network unavailable" on the first blink), and the phone
    // suspending the tab entirely -- timers freeze, and whatever half-state the
    // resume lands in must not count against the miss budget, because it is
    // not a verdict on the network.
    const poll = () => fetch(`/api/baseball/mixed?date=${date}&${q}`)
      .then((r) => r.json());
    let d = null;
    const attach = async () => {
      let misses = 0;
      for (let i = 0; i < 800; i++) {
        try {
          d = await poll();
          if (d && d.offline) {
            if (!document.hidden && ++misses > 8) return false;
          } else {
            misses = 0;
            if (!(d && d.status === "building")) return true;
          }
        } catch (e) {
          if (!document.hidden && ++misses > 8) return false;
        }
        await new Promise((r) => setTimeout(r, 1500));
      }
      return d && d.status !== "building";
    };
    if (!await attach()) {
      // The connection is genuinely down (or 20 minutes passed). The build
      // keeps running server-side and the finished slip waits in the job file
      // for an hour -- so reattach to it, never restart it.
      const resume = async () => {
        out.innerHTML = `<div class="small">Reattaching to the build…</div>`;
        comboBuilding = true;
        try {
          if (await attach() && d) { _renderComboResult(d, out, t, c); }
          else {
            window._comboResume = resume;   // the link (and the next tab-return) can try again
            out.innerHTML = `<div class="small">Still can't reach the server - <a href="#" onclick="event.preventDefault();_comboResume && _comboResume()">try again</a>.</div>`;
          }
        } finally { comboBuilding = false; }
      };
      window._comboResume = resume;
      out.innerHTML = `<div class="small">${(d && d.offline)
        ? "Connection dropped mid-build. The build keeps running on the server - "
        : "Still simulating after 20 minutes - "}<a href="#" onclick="event.preventDefault();_comboResume()">tap to reattach</a>${(d && d.offline) ? " when you're back online" : ""}.</div>`;
      return;
    }
    _renderComboResult(d, out, t, c);
  } catch (e) {
    out.innerHTML = `<div class="small">Build failed - try again.</div>`;
  } finally {
    comboBuilding = false;
    _stopLoader();      // records how long this actually took, to pace the next bar
  }
};

// The finished-build renderer, shared by the normal path and the reattach path
// (a build that outlived a dropped connection is collected, not rebuilt).
function _renderComboResult(d, out, t, c) {
  noteMaxBetCap(d);
  if (d.error === "upgrade_required") { out.innerHTML = upgradeNote(d); return; }
  if (d.error) { out.innerHTML = `<div class="small">${d.error}</div>`; return; }
  if (!d.parlay) {
    if (d.hint === "kalshi_unpriced") {
      out.innerHTML = `<div class="small">No Kalshi prices on the slate yet - <b>${d.n_pregame}</b> game${d.n_pregame === 1 ? "" : "s"} are listed but none is quoted. The maker only builds legs you can actually place, so there is nothing to pick from. MLB lines usually post closer to first pitch; try again nearer game time.</div>`;
      return;
    }
    if (d.hint === "edge_empty") {
      out.innerHTML = `<div class="small">No leg clears a <b>+${d.min_edge_c}¢</b> model edge under your filters right now. Genuine disagreements that big are rare - try <b>3-5¢</b>, add more prop types, lower <b>each leg ≥</b>, or wait for lines to post (edges are widest when books first open).</div>`;
      return;
    }
    if (d.hint === "sides_empty") {
      const sideWord = d.sides === "yes" ? "YES" : "NO";
      out.innerHTML = `<div class="small">No <b>${sideWord}</b> leg on the slate is at least <b>${d.target_pct}%</b> likely, so there was nothing to build from.${
        d.sides === "yes"
          ? ` YES legs for rare events sit low - a home run is about 8-20%, a stolen base 5-25% - so drop <b>each leg ≥</b> to around <b>5%</b> and the maker will rank the likeliest ones for you.`
          : ` Raise the ceiling or lower <b>each leg ≥</b>.`}</div>`;
      return;
    }
    out.innerHTML = (d.hint === "max_bet_unreachable")
      ? `<div class="small">No slip on today's slate can pay <b>${d.cap_x || MAX_BET_X}×</b>. Every leg needs a real Kalshi quote behind it, so a short or thin slate runs out before the ceiling. Try again with more games selected, or once more of the board opens.</div>`
      : (d.hint === "optimal_unbuildable")
      ? `<div class="small">Couldn't build anything toward <b>${d.target_payout_x}×</b> - the priced pool is too thin (lines post near game time, and only pregame games count unless live is on). Try again closer to first pitch or with more games selected.</div>`
      : `<div class="small">Couldn't build - no eligible games for that selection.${c ? ` No market on the slate lands between <b>${t}%</b> and <b>${c}%</b>; try widening the band.` : ""} Try ALL GAMES, allow live, or loosen a target.</div>`;
    return;
  }
  out.innerHTML = renderMixed(d.parlay);
}

// Serialize the game grid selection as "pk" (whole game) or "pk:Team" (one team)
// entries joined by commas. Empty -> all games.
function comboSelParam() {
  if (!comboGameSel) return "";
  const parts = [];
  for (const pk in comboGameSel) {
    const v = comboGameSel[pk];
    parts.push(v === true ? String(pk) : `${pk}:${v}`);
  }
  return parts.join(",");
}

// Short label for a full MLB team name ("New York Yankees" -> "Yankees",
// "Boston Red Sox" -> "Red Sox" so the two Sox don't collide).
function teamShort(name) {
  if (!name) return "";
  const t = name.split(" ");
  return ["Sox", "Jays"].includes(t[t.length - 1]) ? t.slice(-2).join(" ") : t[t.length - 1];
}

// The game-selection grid: ALL GAMES + one card per eligible game, each with two
// clickable team chips. Click a team = only that team's legs (auto-selects the
// game); click the card = the whole game; click ALL GAMES = clear to all.
function renderGameGrid(games) {
  // Chronological, earliest on the left, ALWAYS -- independent of the slate's
  // sort control. The grid scrolls sideways, so "the first few games" has to be
  // the first few cards or it means walking the whole strip to find them.
  // Games already under way sort first, which is where they belong in time.
  // A game with no usable time sorts last rather than to 1970 -- and note
  // Date.parse(0) is year 2000, not the epoch, so the fallback parses `start`
  // only when there is a string to parse.
  const at = (g) => {
    if (g.start_epoch) return g.start_epoch;
    const t = g.start ? Date.parse(g.start) : NaN;
    return isNaN(t) ? Infinity : t / 1000;
  };
  const elig = games.filter((g) => ((g.live || {}).state) !== "Final")
    .slice()
    .sort((a, b) => at(a) - at(b));
  const allOn = !comboGameSel || !Object.keys(comboGameSel).length;
  const esc = (s) => (s || "").replace(/'/g, "\\'");
  let cards = `<div class="gg-card gg-all${allOn ? " on" : ""}" onclick="comboSelectAll()">ALL<br>GAMES</div>`;
  cards += elig.map((g) => {
    const pk = g.game_pk, sel = comboGameSel ? comboGameSel[pk] : undefined;
    const live = (g.live || {}).state === "Live";
    const aOn = sel === true || sel === g.away_name;
    const hOn = sel === true || sel === g.home_name;
    const when = fmtStartTime(g.start);
    return `<div class="gg-card${sel === true ? " on" : ""}" onclick="comboToggleGame(${pk})" title="${g.matchup || ""}${when ? ` - ${when}` : ""}">
      ${live ? '<span class="gg-live">🔴 LIVE</span>' : ""}
      <span class="gg-team${aOn ? " on" : ""}" onclick="event.stopPropagation();comboToggleTeam(${pk},'${esc(g.away_name)}')">${teamShort(g.away_name)}</span>
      <span class="gg-vs">vs</span>
      <span class="gg-team${hOn ? " on" : ""}" onclick="event.stopPropagation();comboToggleTeam(${pk},'${esc(g.home_name)}')">${teamShort(g.home_name)}</span>
      ${(!live && when) ? `<span class="gg-when">${when.replace(" MT", "")}</span>` : ""}
    </div>`;
  }).join("");
  // How many games are actually selectable today, and how many are picked --
  // the leg count you can ask for is bounded by this, so it belongs next to
  // the boxes rather than in the user's head.
  // Count selections against the ELIGIBLE list: a pk selected earlier can
  // belong to a game that has since gone Final, and counting it would report
  // more games than the build can actually use.
  const nSel = allOn ? elig.length
    : elig.filter((g) => (comboGameSel || {})[g.game_pk] !== undefined).length;
  const live = elig.filter((g) => (g.live || {}).state === "Live").length;
  const count = `<div class="small gg-count" style="color:var(--muted);margin:-2px 0 2px">`
    + `<b>${elig.length}</b> game${elig.length === 1 ? "" : "s"} today`
    + (live ? ` (${live} live)` : "")
    + ` · <b>${nSel}</b> selected`
    + (allOn ? " (all)" : "")
    + `</div>`;
  return `<div class="ggwrap"><div class="gamegrid">${cards}</div>${count}</div>`;
}

function refreshGameGrid() {
  // Replace the WRAPPER, not the strip: the wrapper carries the count line, so
  // targeting .gamegrid here would orphan the old count and append a new one
  // on every click.
  const host = document.querySelector(".combomaker .ggwrap");
  if (host && bbSlateGames.length) host.outerHTML = renderGameGrid(bbSlateGames);
}
window.comboSelectAll = () => { comboGameSel = null; refreshGameGrid(); };
window.comboToggleGame = (pk) => {
  if (!comboGameSel) comboGameSel = {};
  if (comboGameSel[pk] === true) delete comboGameSel[pk]; else comboGameSel[pk] = true;
  refreshGameGrid();
};
window.comboToggleTeam = (pk, team) => {
  if (!comboGameSel) comboGameSel = {};
  if (comboGameSel[pk] === team) delete comboGameSel[pk]; else comboGameSel[pk] = team;
  refreshGameGrid();
};

window.buildParlay = async () => {
  const out = $("parlayOut");
  if (!out || !bbCombosData) return;
  let n = parseInt(($("parlayN") || {}).value, 10);
  const maxN = bbCombosData.max_legs_available || 2;
  if (isNaN(n) || n < 2) n = 2;
  if (n > maxN) n = maxN;
  parlayLegs = n;
  let t = parseInt(($("parlayTarget") || {}).value, 10); if (isNaN(t)) t = 65;
  parlayTarget = t;
  let p = parseFloat(($("parlayPayout") || {}).value) || 0; parlayPayout = p;
  const date = $("bbDate").value;
  out.innerHTML = `<div class="small">Tuning lines…</div>`;
  try {
    const liveQ = comboIncludeLive ? "&live=1" : "";
    const d = await (await fetch(`/api/baseball/parlay?date=${date}&legs=${n}&target=${t}&payout=${p}${liveQ}`)).json();
    if (!d.combo) { out.innerHTML = `<div class="small">Couldn't build a parlay at ${t}%.</div>`; return; }
    const c = d.combo;
    let title, note = "";
    if (p > 1) {
      title = `🎯 ${c.legs_used}-leg parlay → ${c.fair_payout_x}× (every leg ≥ ${t}%)`;
      if (c.expanded) {
        note += `<div class="small">Added legs up to <b>${c.legs_used}</b> (you asked ${c.requested_legs}) to reach ${p}× while keeping every leg ≥ ${t}%.</div>`;
      }
      if (!c.payout_reached) {
        note += `<div class="small">⚠️ Couldn't reach ${p}× with every leg ≥ ${t}% - the max at that floor is <b>${c.fair_payout_x}×</b> (used ${c.legs_used} legs). Lower the confidence floor or the target to go higher.</div>`;
      }
      note += `<div class="small">At ${c.fair_payout_x}× the chance of hitting is ~<b>${c.combined_prob_pct}%</b> (≈1 in ${Math.round(c.fair_payout_x)}). For fair-odds props that chance is the same however the legs are split - extra legs just land you closer to the exact target.</div>`;
    } else {
      title = `🎯 ${c.n_legs}-leg parlay tuned to ${t}%+`;
    }
    out.innerHTML = renderCombo(c, title, "hl prop") + note;
  } catch (e) {
    out.innerHTML = `<div class="small">Build failed - try again.</div>`;
  }
};

window.buildSGP = async () => {
  const out = $("sgpOut");
  if (!out) return;
  let n = parseInt(($("sgpN") || {}).value, 10); if (isNaN(n) || n < 2) n = 2;
  let t = parseInt(($("sgpTarget") || {}).value, 10); if (isNaN(t)) t = 55;
  let p = parseFloat(($("sgpPayout") || {}).value) || 0;
  const date = $("bbDate").value;
  simLoader(out, "Simulating every game on the slate…");
  try {
    const d = await (await fetch(`/api/baseball/sgp?date=${date}&legs=${n}&target=${t}&payout=${p}`)).json();
    if (d.error === "upgrade_required") { out.innerHTML = upgradeNote(d); return; }
    if (d.error) { out.innerHTML = `<div class="small">${d.error}</div>`; return; }
    if (!d.games || !d.games.length) { out.innerHTML = `<div class="small">No same-game parlays available - need upcoming (non-final) games.</div>`; return; }
    out.innerHTML = `<div class="small" style="margin:6px 0">Best same-game parlay per game (${(d.n_sims || 0).toLocaleString()} sims each):</div>`
      + d.games.map(renderSGP).join("");
  } catch (e) {
    out.innerHTML = `<div class="small">Build failed - try again.</div>`;
  }
};

// Progress bar for the long simulations.
//
// The old curve was 92*(1-exp(-dt/5)): it reached 92% in about fifteen seconds
// and then crawled, so a 67-second build sat at "92%" for nearly a minute. That
// is not a progress bar, it is a spinner that lies about how far along it is.
//
// The server answers in ONE request, so there is no true per-sim progress to
// read. What there IS is history: this same build, on this same device, took a
// measurable time the last few runs. So pace the bar against the MEASURED median
// of recent runs of the same kind, and when a run exceeds that estimate, say so
// rather than pretending the extra time is progress.
const _SIM_EST_KEY = "vigilSimDur";

function _simEst(kind) {
  try {
    const all = JSON.parse(localStorage.getItem(_SIM_EST_KEY) || "{}");
    const runs = all[kind] || [];
    if (!runs.length) return null;
    const s = runs.slice().sort((a, b) => a - b);
    return s[Math.floor(s.length / 2)];             // median of recent runs
  } catch (e) { return null; }
}

function _simRecord(kind, secs) {
  try {
    const all = JSON.parse(localStorage.getItem(_SIM_EST_KEY) || "{}");
    const runs = (all[kind] || []).concat([secs]).slice(-5);   // last 5 runs
    all[kind] = runs;
    localStorage.setItem(_SIM_EST_KEY, JSON.stringify(all));
  } catch (e) { /* storage full or blocked - the bar just falls back to default */ }
}

// When a build reports REAL progress (games simulated / games to simulate), the
// bar follows that instead of the clock. `token` is minted by the caller and
// passed to the server, which counts games as it finishes each one.
function simLoader(el, msg, kind, token) {
  kind = kind || "sim";
  const est = _simEst(kind) || 25;        // no history yet: assume a cold build
  let real = null;                        // latest server-reported counts
  let phase = null;                       // what the job says it's doing pre-counts
  let pollId = null;
  if (token) {
    pollId = setInterval(async () => {
      try {
        const d = await (await fetch("/api/progress?token=" + encodeURIComponent(token))).json();
        if (d && d.known && d.total > 0) real = d;
        // Before any game counts exist the job can still SAY what it is on
        // ("building today's board…") -- the wait that used to render as a
        // blind time estimate for half a minute.
        if (d && d.known && d.phase) phase = d.phase;
      } catch (e) { /* a missed poll just falls back to the clock for a beat */ }
    }, 600);
  }
  // A unique id, so the ticker can find its bar again by LOOKUP rather than
  // holding a node reference. Anything that rewrites this container -- an
  // auto-refresh, a restored snapshot -- replaces the element, and a held
  // reference would then point at a detached node while a dead copy sat on
  // screen frozen. Re-finding it each tick means the bar keeps moving no matter
  // who redraws around it.
  const uid = "sl" + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  el.innerHTML = `<div class="simloader" id="${uid}">
    <div class="small simloader-msg">${msg}</div>
    <div class="simloader-track"><div class="simloader-fill"></div></div>
    <div class="small simloader-meta"><span class="slpct">0%</span> · <span class="sltime">0.0s</span><span class="slnote"> elapsed</span></div>
  </div>`;
  const t0 = performance.now();
  const id = setInterval(() => {
    const root = document.getElementById(uid);
    if (!root) { clearInterval(id); return; }        // genuinely gone from the page
    const fill = root.querySelector(".simloader-fill");
    const pctEl = root.querySelector(".slpct");
    const timeEl = root.querySelector(".sltime");
    const noteEl = root.querySelector(".slnote");
    if (!fill || !pctEl || !timeEl || !noteEl) return;
    const dt = (performance.now() - t0) / 1000;
    // Linear to 90% across the expected duration, so the position genuinely
    // means "this fraction of the time this normally takes". Past that it
    // creeps 90->99 and the text stops claiming everything is normal.
    let pct, note;
    if (real) {
      // TRUE progress: games actually finished, out of games to do. The bar
      // counts COMPLETED games; the text names the one in flight, so the first
      // (slowest) game doesn't read as a frozen 0/N for half a minute.
      // Multi-pass builds (optimal sweeps 3 floors, max bet 4) divide ONE bar
      // by the declared pass count -- the total no longer grows underneath
      // the user (15/15 -> 30 -> 45 was reported verbatim as maddening).
      const passes = real.passes || 1, ps = Math.max(1, real.pass || 1);
      const at = Math.max(real.done, Math.min(real.at || 0, real.total));
      const fracPass = real.total
        ? (real.done + (at > real.done ? 0.5 : 0)) / real.total : 0;
      pct = Math.min(99, 100 * ((ps - 1) + fracPass) / passes);
      const left = real.total - real.done;
      const fresh = real.done - real.cached;
      note = at > real.done
        ? ` - simulating game ${at} of ${real.total}` + (real.done ? ` (${real.done} done)` : "")
        : ` - simulated ${real.done}/${real.total} games`;
      if (real.cached) note += `, ${real.cached} were cached`;
      if (passes > 1) note += ` · pass ${ps}/${passes}`;
      if (left && fresh && dt > 3) {
        note += `, ~${Math.max(1, Math.round(left * (dt / Math.max(1, fresh))))}s left`;
      }
      // A build whose heartbeat has genuinely stopped is DEAD, not slow --
      // an instance restart mid-build leaves its last counts frozen in the
      // shared job file, and this bar used to replay them without comment
      // ("won't go past 1 pass"). Say what actually happened; the endpoint's
      // 90s takeover revives the build on the sims it already cached.
      if (real.beat_age_s > 45) {
        note = " - the server restarted mid-build; picking it back up on the cached games…";
      }
    } else if (dt <= est) {
      pct = 90 * (dt / est);
      note = ` of ~${est.toFixed(0)}s expected`;
      if (phase && phase !== "simulating games") note += ` - ${phase}`;
    } else {
      pct = 90 + 9 * (1 - Math.exp(-(dt - est) / Math.max(8, est)));
      note = (phase && phase !== "simulating games")
        ? ` - longer than the usual ${est.toFixed(0)}s; ${phase}`
        : ` - longer than the usual ${est.toFixed(0)}s; no progress reported yet - the server may be building today's board, or it restarted (the build resumes on its own)`;
    }
    fill.style.width = pct.toFixed(1) + "%";
    pctEl.textContent = pct.toFixed(0) + "%";
    timeEl.textContent = dt.toFixed(1) + "s";
    noteEl.textContent = note;
  }, 100);
  return () => {
    clearInterval(id);
    if (pollId) clearInterval(pollId);
    _simRecord(kind, (performance.now() - t0) / 1000);
  };
}

// Plain-English legend for every number the model shows. Reused wherever model
// numbers appear, so "what does this % mean?" is always one click away.
function modelLegend() {
  return `<details class="modelhelp"><summary>ℹ️ What do these numbers mean?</summary>
    <ul class="legendlist">
      <li><b>Model %</b> - our estimate of the chance this hits, from the matchup math: each hitter's rate vs the opposing pitcher, the starter's K rate, and the run distribution adjusted for park &amp; weather. This is the exact closed-form number.</li>
      <li><b>Sim %</b> - the <i>same</i> outcome measured a different way: we simulate the whole game thousands of times (baserunning, steals, pitch-count &amp; relief, correlations) and count how often it happened. Model and Sim should be close; a gap shows where game context (correlation, a starter getting pulled) moves it.</li>
      <li><b>Market %</b> - Kalshi's price <i>is</i> a probability: a YES at 60¢ means the market thinks ~60%. That's the number we compare against.</li>
      <li><b class="ev pos">Edge</b> (green) / <b class="ev neg">Edge</b> (red) - Model % minus Market %. <b class="ev pos">Green</b> = we think it's underpriced (good value to buy). <b class="ev neg">Red</b> = overpriced (skip). Shown in ¢ because 1% ≈ 1¢ on Kalshi.</li>
      <li><b>Fair payout ×</b> - 1 ÷ our probability (a 25% chance is a fair 4×). The <b>no-vig fair value</b> from our model.</li>
      <li><b>Legs multiply to ×</b> - each leg's live Kalshi ask multiplied through, after Kalshi's one fee on the combo. Kalshi does not price a combo off its legs: a market maker quotes the basket through an RFQ, and that quote is what you pay. With one leg per game the product is his own fair value and the quote lands near it, a little under; a same-game stack is quoted on its correlation and lands far under it (a slip whose asks multiplied to ~1,600× was quoted 133×). The ⚡ rungs build one leg per game and aim the product above the promise for exactly this reason. (Lines post closer to game time, so it may read "-" early.)</li>
      <li><b>Per-leg Kalshi <span class="kmkt">34¢ (2.94×)</span></b> - that leg's live market price and payout, with the <b class="ev pos">+</b>/<b class="ev neg">−</b> edge = the leg's blended % minus Kalshi's price (the model's own pre-blend edge shows separately).</li>
      <li><b>Weather → ±% runs</b> - park orientation (home plate → center field) vs the wind: blowing <span class="ev pos">out</span> adds runs, <span class="ev neg">in</span> suppresses them, plus temperature/humidity. This nudges the game total the sim is calibrated to.</li>
    </ul></details>`;
}

// A leg's probability display. Three claims can live on one card and each
// gets its own name: "model" is the closed-form % (player props only),
// "blended" is what the slip is actually priced on (the sim's marginal after
// the market blend), and the sim's own voice renders below as "pre-blend"
// whenever it differs. The blended number used to be labelled "sim" -- true
// before the blend shipped, nonsense after ("sim 89%" on a model-3.3% event;
// the owner was misled by it twice in two days).
function legProb(l, nsim) {
  const core = (l.model_pct != null)
    ? `model <b>${l.model_pct}%</b> · blended <b>${l.prob_pct}%</b>`
    : `<b>${l.prob_pct}%</b>`;
  const cnt = (nsim && l.sims_hit != null) ? ` · ${l.sims_hit.toLocaleString()}/${nsim.toLocaleString()}` : "";
  // Live Kalshi price for this exact leg, when quoted. Edge = our sim − market.
  let mkt = "";
  if (l.market_cents != null) {
    const edge = Math.round(l.prob_pct - l.market_cents);
    // A quote nobody can fill is not a price. It still shows - seeing the
    // market's number is useful - but greyed, without an edge, because an edge
    // against a book with no depth behind it is not something you can take.
    mkt = (l.fillable === false)
      ? ` <span class="kmkt" style="opacity:.55">Kalshi <b>${l.market_cents}¢</b> <span style="color:var(--muted)">thin</span></span>`
      : ` <span class="kmkt">Kalshi <b>${l.market_cents}¢</b>${l.market_payout_x ? ` (${l.market_payout_x}×)` : ""}` +
        ` <span class="${edge >= 0 ? "ev pos" : "ev neg"}">${edge >= 0 ? "+" : ""}${edge}</span></span>`;
    // WHAT THE MODEL ACTUALLY SAID, before the market blend.
    //
    // prob_pct above is a precision-weighted blend of our number and Kalshi's,
    // and the market usually takes about 72% of the weight - so the edge beside
    // the price is roughly a third of the disagreement and nearly every leg
    // reads +0/+1/-1. That is the blend working as designed, but with only the
    // blended number on screen there was no way to tell a leg we truly agree on
    // from one where we were overruled. Shown only when the blend actually moved
    // the leg by a cent or more.
    if (l.sim_pct != null) {
      const rawEdge = Math.round(l.sim_pct - l.market_cents);
      if (Math.abs(rawEdge - edge) >= 1) {
        const w = (l.model_weight === 0)
          ? ` <b>market price</b> (model weight 0)`
          : (l.model_weight != null)
          ? ` blend <b>${Math.round((1 - l.model_weight) * 100)}% market</b>` : "";
        const tip = `Our simulation alone said ${l.sim_pct}%, an edge of ${rawEdge >= 0 ? "+" : ""}${rawEdge} on this price. The shown ${l.prob_pct}% is that number blended toward the market, which is what the slip's odds are built from. How much weight our number gets is now FITTED per market from the graded record: a model that beats the close earns its disagreements back, one that loses to it gets flattened. Until a market has enough graded history the cautious prior rules.`;
        mkt += ` <span class="kmkt" style="opacity:.7" title="${tip}">pre-blend <b>${l.sim_pct}%</b>` +
          ` <span class="${rawEdge >= 0 ? "ev pos" : "ev neg"}">${rawEdge >= 0 ? "+" : ""}${rawEdge}</span>${w}</span>`;
      }
    }
  } else if (l.market_cents === null && l.kref) {
    mkt = ` <span class="kmkt" style="opacity:.55">no Kalshi market</span>`;
  }
  return `<span style="color:var(--muted)">(${core}${cnt})</span>${mkt}`;
}

// Deep per-pitcher / per-hitter simulated detail behind a same-game slip.
function nf(v) { return (v == null ? 0 : v).toLocaleString(); }  // thousands formatter (global)
function renderBreakdown(b, n) {
  if (!b) return "";
  const pit = (b.pitchers || []).map((p) => {
    const kd = p.k_dist || {};
    const dist = [3, 4, 5, 6, 7, 8, 9, 10].filter((L) => kd[L] != null)
      .map((L) => `${L}+ <b>${kd[L]}%</b>`).join(" · ");
    return `<div class="simrow"><div class="simname">⚾ ${p.name} <span class="dfs-team">SP</span></div>
      <div class="small">~<b>${p.exp_k}</b> K · ${p.avg_ip} IP · <b>${p.avg_pitches}</b> pitches before relief · bullpen ~${p.bullpen_exp_k} K</div>
      <div class="small">Strikeouts: ${dist}</div></div>`;
  }).join("");
  const hitSide = (side, label) => {
    const rows = (b.hitters && b.hitters[side] || []).map((h) => {
      const hd = h.hits_dist || {}, td = h.tb_dist || {};
      return `<div class="simrow"><div class="simname">${h.name}</div>
        <div class="small">~${h.exp_hits} H · ${h.exp_tb} TB · ${h.exp_hr} HR${h.exp_sb >= 0.05 ? ` · ${h.exp_sb} SB` : ""}</div>
        <div class="small">1+H <b>${hd["1"]}%</b> · 2+H ${hd["2"]}% · 2+TB ${td["2"]}% · 3+TB ${td["3"]}% · 1+HR <b>${h.p_hr}%</b></div></div>`;
    }).join("");
    return rows ? `<div class="simgroup">${label}</div>${rows}` : "";
  };
  return `<details class="simdetail"><summary>🔬 Simulation detail - every pitcher &amp; hitter (${nf(b.n_sims)} sims)</summary>
    <div class="simwrap">
      <div class="simgroup">Starting pitchers</div>${pit}
      ${hitSide("away", "Away hitters")}${hitSide("home", "Home hitters")}
    </div></details>`;
}

// What the legs' live Kalshi asks multiply to, next to our fair payout. NOT
// "what Kalshi pays": a combo is quoted by a market maker through an RFQ, and
// the product is his fair value only when the legs are independent. A
// same-game stack is quoted on its correlation and lands far under the
// product (a slip whose asks multiplied to ~1,600× was quoted 133×).
function kalshiPayout(m) {
  if (m.kalshi_payout_x == null) {
    return `<span style="color:var(--muted)">Legs multiply to <span class="small">(no live prices yet, markets post closer to game time)</span></span>`;
  }
  const partial = m.kalshi_full ? "" : ` <span class="small" style="color:var(--muted)">(${m.kalshi_priced}/${m.kalshi_total_legs} legs priced)</span>`;
  const net = m.kalshi_payout_net_x != null
    ? ` <span class="small" style="color:var(--muted)" title="after Kalshi's one fee on the combo's price (0.07 × P × (1−P) per contract)">(${m.kalshi_payout_net_x}× after the combo fee)</span>` : "";
  const stacked = (m.groups || []).some((g) => (g.size || (g.legs || []).length) > 1) || m.same_game === true;
  // The EV on a stacked slip is figured on the quote a maker pricing the
  // correlation as our sim does would give (combo_engine.stack_lift) -- the
  // most generous a real quote gets, so a real one lands at or under it.
  const est = (stacked && m.market_payout_x != null && m.kalshi_payout_x != null && m.market_payout_x < m.kalshi_payout_x)
    ? ` <b>~${m.market_payout_x}×</b> once the correlation is priced (EV is figured on that)` : "";
  const warn = stacked
    ? ` <span class="small" style="color:#e0566a" title="Kalshi quotes a combo through a market maker who prices same-game correlation himself; the product of the asks overstates what a stack pays">⚠️ stacked: expect a quote well under this${est}</span>` : "";
  return `<span>Legs multiply to <b>${m.kalshi_payout_x}×</b> at the asks${net}${partial}${warn}</span>`;
}

function renderSGP(s) {
  const nsim = s.n_sims || 0;
  const legs = s.legs.map((l) =>
    `<li><span class="legtag">${l.type}</span> ${liveTag(l)}${sideTag(l)}${l.pick} ${legProb(l, nsim)}${simAvgTag(l)}</li>`).join("");
  const corr = s.corr_delta_pct;
  const corrTxt = corr > 0.4 ? `<b style="color:#3ad17a">legs reinforce (+${corr}% vs independent)</b>`
    : corr < -0.4 ? `<b style="color:#e0566a">legs fight each other (${corr}% vs independent)</b>`
    : `<span style="color:var(--muted)">~independent (${corr >= 0 ? "+" : ""}${corr}%)</span>`;
  const cnt = s.combined_sims_hit != null ? ` <span style="color:var(--muted)">(${s.combined_sims_hit.toLocaleString()}/${nsim.toLocaleString()} sims)</span>` : "";
  const warn = s.counteracting
    ? `<div class="small" style="margin:4px 0;padding:5px 8px;border-radius:6px;background:rgba(224,86,106,.12);color:#e0566a"><b>⚠ Counteracting legs</b> - this slate couldn't field a clean parlay, so a pair here works against each other (worst pair corr ${s.worst_pair_corr}). For one leg to hit, another tends to miss. Prefer a different combo.</div>`
    : "";
  return `<div class="combo hl prop">
    <div class="chead">
      <span class="ctag">🎰 ${s.matchup}</span>
      <span class="small">${s.n_legs} legs · ${nsim.toLocaleString()} sims</span>
    </div>
    ${warn}
    <ul class="legs">${legs}</ul>
    <div class="cnums">
      <span>Joint chance <b>${s.combined_prob_pct}%</b>${cnt}</span>
      <span>Fair payout <b>${s.fair_payout_x}×</b></span>
      ${kalshiPayout(s)}
      <span>Correlation: ${corrTxt}</span>
    </div>
    <div class="small" style="margin-top:4px">Naive independent guess: <b>${s.indep_prob_pct}%</b> (${s.indep_payout_x}×). The simulation gives the real correlated number.${s.has_props ? "" : " <i>Run-based legs only - hitter &amp; strikeout props appear once lineups post (a few hours pre-game).</i>"}</div>
    ${renderBreakdown(s.breakdown, nsim)}
  </div>`;
}

window.buildMixed = async () => {
  const out = $("mixOut");
  if (!out) return;
  let n = parseInt(($("mixN") || {}).value, 10); if (isNaN(n) || n < 2) n = 2;
  let t = parseInt(($("mixTarget") || {}).value, 10); if (isNaN(t)) t = 55;
  let p = parseFloat(($("mixPayout") || {}).value) || 0;
  const date = $("bbDate").value;
  simLoader(out, "Simulating the slate (this can take a moment)…");
  try {
    const d = await (await fetch(`/api/baseball/mixed?date=${date}&legs=${n}&target=${t}&payout=${p}`)).json();
    if (d.error === "upgrade_required") { out.innerHTML = upgradeNote(d); return; }
    if (d.error) { out.innerHTML = `<div class="small">${d.error}</div>`; return; }
    if (!d.parlay) { out.innerHTML = `<div class="small">Couldn't build a mixed parlay - need upcoming games.</div>`; return; }
    out.innerHTML = renderMixed(d.parlay);
  } catch (e) {
    out.innerHTML = `<div class="small">Build failed - try again.</div>`;
  }
};

function renderMixed(m) {
  const groups = m.groups.map((g) => {
    const legs = g.legs.map((l) =>
      `<li><span class="legtag">${l.type}</span> ${liveTag(l)}${sideTag(l)}${l.pick} ${legProb(l)}${simAvgTag(l)}</li>`).join("");
    const head = g.same_game
      ? `<div class="small" style="margin:6px 0 2px"><b>🎰 ${g.matchup}</b> - same-game stack, joint <b>${g.joint_pct}%</b></div>`
      : `<div class="small" style="margin:6px 0 2px"><b>${g.matchup}</b> - single leg</div>`;
    return head + `<ul class="legs">${legs}</ul>`;
  }).join("");
  const corr = m.corr_delta_pct;
  const corrTxt = corr > 0.4 ? `<b style="color:#3ad17a">stacking helps (+${corr}% vs independent)</b>`
    : corr < -0.4 ? `<b style="color:#e0566a">stacking costs ${corr}% vs independent</b>`
    : `<span style="color:var(--muted)">~independent</span>`;
  const payNote = m.target_payout_x
    ? `<span>Payout ≥${m.target_payout_x}× <b style="color:${m.payout_reached ? "#3ad17a" : "#e0566a"}">${m.payout_reached ? "✓ reached" : "✗ best is " + m.fair_payout_x + "×"}</b></span>` : "";
  const legNote = (m.legs_target != null)
    ? `<span>${m.legs_target} legs <b style="color:${m.legs_met ? "#3ad17a" : "#e0566a"}">${m.legs_met ? "✓" : "✗ got " + m.n_legs}</b></span>` : "";
  // With a ceiling set, say so on the slip - every leg above is inside the band
  // by construction, and the lines shown are the ones that got it there.
  const bandNote = (m.leg_cap_pct != null)
    ? `<span>every leg <b>${m.leg_floor_pct}–${m.leg_cap_pct}%</b></span>` : "";
  // Every leg on a slip is bettable on Kalshi by construction now; say how much
  // of the pool that rule removed, so a thin morning build (lines post near
  // game time) is explainable instead of mysterious.
  const unpricedNote = m.pricing_unavailable
    ? `<span style="color:#e0566a" title="The Kalshi price index came back empty, so no leg on the slate could be priced. Rather than build nothing, the maker fell back to model-only legs - check each one is actually listed before you place it.">⚠ no Kalshi prices, model-only legs</span>`
    : m.excluded_unpriced
    ? `<span style="color:var(--muted)" title="Legs the model liked but Kalshi doesn't list (or hasn't posted yet) are excluded - a slip you can't place isn't a slip. Pools widen as lines post near game time.">${m.excluded_unpriced.toLocaleString()} unlisted legs excluded</span>` : "";
  // Players who may not play (nfl_game_sim.availability): their own legs are
  // left out, and a quarterback in doubt puts his game's lines at Kalshi's price.
  const availNote = (m.availability && m.availability.length)
    ? `<div class="small" style="margin-top:4px;color:var(--muted)" title="Sleeper's mid-week projection still counts these players; the market prices the doubt. Their own legs are left out, the legs their absence moves use Kalshi's number, and a quarterback in doubt puts his whole game at Kalshi's number.">⚠ May not play: ${m.availability.map((f) => `${f.name} (${f.team} ${f.pos}, ${f.why})`).join("; ")}. Their legs are left out; ${m.availability.some((f) => f.pos === "QB") ? "a quarterback in doubt puts his game at Kalshi's price" : "their teammates at the same position use Kalshi's price"}.</div>` : "";
  // Leg types the drift alarm rings on (nfl_game_sim.drift_types) price at
  // Kalshi's number: the model sits one-sided off the market on them this week.
  const driftNote = m.drift_market_only
    ? `<div class="small" style="margin-top:4px;color:var(--muted)" title="The drift alarm compares the model with Kalshi on every priced leg each half hour. A type sitting 4+ points one way across 4+ games is priced at Kalshi's number until the model is fixed, so its gap cannot read as edge.">⚠ Priced at Kalshi's number (the model is off the market on them this week): ${Object.entries(m.drift_market_only).map(([t, g]) => `${t} (${g > 0 ? "+" : ""}${g} pts)`).join(", ")}.</div>` : "";
  // Name what was honoured and what was impossible. "Couldn't satisfy your
  // target(s)" was true but useless: with a required leg count AND a required
  // payout it never said which one broke, and the builder used to quietly drop
  // BOTH. A required leg count is now always honoured, so the message is about
  // the one target that genuinely could not be reached at that size.
  const unmet = m.unmet || [];
  let hardWarn = "";
  if (m.hard_ok === false && unmet.length) {
    const held = [];
    if (m.legs_target != null && !unmet.includes("legs")) held.push(`<b>${m.legs_target} legs</b>`);
    if (m.target_payout_x && !unmet.includes("payout")) held.push(`<b>≥${m.target_payout_x}×</b>`);
    const heldTxt = held.length ? ` Held your ${held.join(" and ")}.` : "";
    if (unmet.includes("payout")) {
      const best = m.best_payout_at_legs || m.fair_payout_x;
      hardWarn = `<div class="small" style="margin-top:4px;color:#e0566a">⚠️ <b>${m.target_payout_x}× isn't reachable with ${m.n_legs} legs</b> at your per-leg floor - the most any ${m.n_legs}-leg parlay pays today is <b>${best}×</b>.${heldTxt} To reach ${m.target_payout_x}×: add legs, or lower the per-leg % so longer shots qualify.</div>`;
    } else {
      hardWarn = `<div class="small" style="margin-top:4px;color:#e0566a">⚠️ Couldn't satisfy <b>${unmet.join(" or ")}</b> on today's slate - showing the closest parlay.${heldTxt}</div>`;
    }
  }
  const stacked = m.groups.some((g) => g.same_game);
  // Price-side numbers. EV is what the slip returns per $1 at Kalshi's actual
  // asks including the taker fee, so a negative one means the likeliest slip is
  // still a long-run loser - worth saying out loud rather than burying.
  const evTxt = (m.ev_pct == null) ? "" :
    `<span>EV at market <b style="color:${m.ev_pct >= 0 ? "#3ad17a" : "#e0566a"}">${m.ev_pct >= 0 ? "+" : ""}${m.ev_pct}%</b></span>`;
  // Apply the user's Kelly fraction, exactly like every other bet on the site.
  // The backend returns FULL Kelly, which for a parlay is a dangerous number to
  // put in front of someone: a live slip came back at 44% of bankroll. Full Kelly
  // is only optimal when the probability is KNOWN, and a parlay's probability is
  // a product of estimates - each leg's error multiplies, so the true uncertainty
  // is much wider than a single bet's and full Kelly badly overbets it. The rest
  // of the app already defaults to ½; this was the one place that didn't.
  const _km = getKellyMult();
  const _kf = (m.kelly_pct || 0) * _km;
  const _klabel = _km === 1 ? "full" : _km === 0.25 ? "¼" : _km === 0.5 ? "½" : `${_km}×`;
  const kellyTxt = (_kf > 0)
    ? `<span>Stake <b>${_kf.toFixed(2)}%</b> of roll (${_klabel}-Kelly)</span>` : "";
  const evWarn = (m.ev_ok === false)
    ? `<div class="small" style="margin-top:4px;color:#e0566a">⚠️ No slip on today's slate clears break-even at Kalshi's prices with enough legs actually quoted - this is the closest. On an exchange that is normal: you pay the spread and a fee on every leg. Consider fewer legs, or skip today.</div>` : "";
  const unpriced = (m.priced_frac != null && m.priced_frac < 1)
    ? `<div class="small" style="margin-top:4px;color:var(--muted)">${Math.round(m.priced_frac * 100)}% of these legs have a live Kalshi quote; the rest are priced at fair value, so the EV above only reflects the ones you can actually place.</div>` : "";
  const alts = renderAlternatives(m);
  const maxNote = maxBetNote(m) + optimalNote(m);
  return `<div class="combo hl prop">
    <div class="chead">
      <span class="ctag">${m.objective === "max_bet" ? "🎰 Max bet"
        : m.objective === "optimal" ? "⚡ Optimal"
        : stacked ? "🔀 Mixed parlay" : "🎯 Cross-game parlay"}</span>
      <span class="small">${m.n_legs} legs · ${m.n_games} games · ${(m.n_sims || 0).toLocaleString()} sims</span>
    </div>
    ${groups}
    <div class="cnums">
      <span>Combined chance <b>${m.combined_prob_pct}%</b></span>
      <span>Fair payout <b>${m.fair_payout_x}×</b></span>
      ${kalshiPayout(m)}
      ${evTxt}
      ${kellyTxt}
      ${legNote}
      ${payNote}
      ${bandNote}
      <span>Correlation: ${corrTxt}</span>
      ${unpricedNote}
    </div>
    ${maxNote}
    ${hardWarn}
    ${evWarn}
    ${unpriced}
    ${availNote}
    ${driftNote}
    ${alts}
    <div class="small" style="margin-top:4px">Naive independent guess: <b>${m.indep_prob_pct}%</b> (${m.indep_payout_x}×). Same-game legs use simulated joint odds; different games multiply. <i>Fair payout is no-vig (1÷our probability) - Kalshi's actual combo pays a bit less (their margin); a much bigger gap means we disagree with the market on a leg.</i></div>
  </div>`;
}

// The max-bet block. Shown INSTEAD of the ordinary target notes, because a max
// bet has no leg or payout target - it has a ceiling, and the only questions are
// whether it was reached and how likely the slip that reached it is.
//
// Both probabilities are shown side by side on purpose. On a capped ticket our
// model and the market can disagree by a lot, and showing only our own number
// would advertise a chance the price does not agree with.
function maxBetNote(m) {
  if (m.objective !== "max_bet") return "";
  const cap = m.cap_x || MAX_BET_X;
  if (!m.cap_reached) {
    return `<div class="small" style="margin-top:4px;color:#e0566a">⚠️ <b>${cap}× isn't reachable on this board today.</b>`
      + ` The most any fully-quoted slip pays is <b>${m.best_payout_x}×</b> - that's what's shown above.`
      + ` Every leg has to have a real Kalshi quote behind it, so a thin board caps out early.</div>`;
  }
  const mk = (m.market_prob_pct == null) ? "" :
    `<span>Market says <b>${m.market_prob_pct}%</b></span>`;
  const opt = (m.optimism_x == null) ? "" :
    `<span>We're <b>${m.optimism_x}×</b> the market</span>`;
  const over = m.overshoot_x
    ? `<div class="small" style="margin-top:4px;color:var(--muted)">This slip prices at <b>${m.uncapped_payout_x}×</b>, but Kalshi pays at most <b>${cap}×</b> - the extra ${m.overshoot_x}× is thrown away. It was still chosen because it's the likeliest slip that clears the ceiling.</div>`
    : "";
  const warn = (m.optimism_ok === false)
    ? `<div class="small" style="margin-top:4px;color:#e0566a">⚠️ Every slip that reaches ${cap}× claims a bigger edge over the market than we're willing to believe. Treat the chance above as our model's opinion, not a forecast.</div>`
    : "";
  const floors = (m.max_bet_floors_tried || []).length > 1
    ? `<div class="small" style="margin-top:4px;color:var(--muted)">Tried per-leg floors ${m.max_bet_floors_tried.map((f) => f.floor_pct + "%").join(", ")} and kept the best.</div>`
    : "";
  return `<div class="cnums" style="margin-top:4px">
      <span>🎰 <b>Max bet</b> - pays the ${cap}× ceiling</span>
      ${mk}${opt}
    </div>${over}${warn}${floors}`;
}

// The optimal-mode block. One user input (the payout target); the leg count and
// per-leg confidence were the OPTIMIZER's choices, so the note reports them as
// results, not settings. Honest about the two failure shades: target missed
// (here's the closest), and target reached but only by -EV slips (the market
// prices the whole path against us today).
function optimalNote(m) {
  if (m.objective !== "optimal") return "";
  const t = m.target_payout_x;
  if (!m.payout_reached) {
    return `<div class="small" style="margin-top:4px;color:#e0566a">⚠️ <b>${t}× isn't reachable from today's priced pool.</b>`
      + ` The closest fully-quoted slip pays <b>${m.fair_payout_x}×</b> - that's what's shown above. Lower the target, add games, or wait for more lines to post.</div>`;
  }
  const capped = m.target_capped
    ? `<div class="small" style="margin-top:4px;color:var(--muted)">Your target was above Kalshi's ${MAX_BET_X}× ceiling, so it was optimized to the ceiling instead - past it you can't be paid.</div>` : "";
  const evwarn = (m.ev_ok === false)
    ? `<div class="small" style="margin-top:4px;color:#e0566a">⚠️ Every slip that reaches ${t}× today is priced against us (negative EV after Kalshi's cut). This is the likeliest of them - shown so you can see the board, not a recommendation to bet it.</div>` : "";
  const floors = (m.optimal_floors_tried || []).length > 1
    ? `<div class="small" style="margin-top:4px;color:var(--muted)">Solved from ${m.optimal_floors_tried.map((f) => f.floor_pct + "%").join(", ")} confidence pools and kept the best.</div>` : "";
  // The ceiling, said out loud: fair payout is 1 ÷ probability, so a slip that
  // truly pays P× can be at most 1/P likely. Without this line a ~33% chance at
  // 3× reads as a weak pick when it is actually the arithmetic maximum.
  const ceilPct = Math.round(1000 / t) / 10;
  const ceiling = `<div class="small" style="margin-top:4px;color:var(--muted)">A real ${t}× can't be likelier than ~<b>${ceilPct}%</b> (fair odds are 1÷payout) - this slip's ${m.combined_prob_pct}% is ${(m.combined_prob_pct || 0) >= ceilPct - 1 ? "right at that ceiling; beating it takes a mispriced leg (a green edge tag), not a different combo" : "below the ceiling because the priced pool is thin - more lines may close the gap"}.</div>`;
  return `<div class="cnums" style="margin-top:4px">
      <span>⚡ <b>Optimal</b> - likeliest slip paying ≥ <b>${t}×</b> that the price doesn't refute</span>
      <span>It chose <b>${m.n_legs} legs</b> on its own</span>
    </div>${ceiling}${capped}${evwarn}${floors}`;
}

// The same frontier ranked the other two ways. Shown so "the price mattered" is
// something you can see rather than something we assert - and when all three
// land on the same slip, that itself is the useful answer.
function renderAlternatives(m) {
  const a = m.alternatives;
  if (!a) return "";
  const label = { safe: "🛡️ Likeliest", value: "💰 Best value", balanced: "⚖️ Balanced" };
  const rows = Object.keys(a).filter((k) => a[k]).map((k) => {
    const v = a[k];
    const mine = v.same_as_chosen;
    return `<span style="${mine ? "font-weight:700" : "opacity:.75"}">${label[k] || k}: ${v.legs}L · ${v.prob_pct}%`
      + (v.ev_pct == null ? "" : ` · EV ${v.ev_pct >= 0 ? "+" : ""}${v.ev_pct}%`)
      + (mine ? " ←" : "") + `</span>`;
  });
  if (!rows.length) return "";
  return `<div class="cnums" style="margin-top:4px;font-size:.85em">${rows.join("")}</div>`;
}

// Small "avg sim 9.1 runs" tag shown under a combo leg when we have a simulated
// average for it (totals, Ks, hits, bases, HR, margins, goals, games, aces…).
function simAvgTag(l) {
  if (!l || l.sim_avg == null || !l.avg_unit) return "";
  const v = (l.avg_unit === "run margin" && l.sim_avg > 0) ? `+${l.sim_avg}` : l.sim_avg;
  return `<span class="legavg">avg sim ${v} ${l.avg_unit}</span>`;
}

// YES/NO badge for a combo leg. Kalshi settles almost every market as a yes/no
// contract, so a slip should say which side it's actually buying - an "Under"
// or a "NO -" leg is the NO contract, everything else is YES. RFI is the one
// exception the book doesn't split into sides, so it gets no badge.
// Marks a leg priced off a game already under way.
function liveTag(l) {
  return l.live ? `<span class="livetag" title="priced from the current game state">LIVE</span>` : "";
}

function sideTag(l) {
  const t = (l.type || "");
  if (t === "RFI" || t === "Extras" || /1st-inn/i.test(t)) return "";
  const lab = (l.pick || "");
  // Legs built from the sim carry their own side; fall back to reading the
  // label for the live-recomputed legs, which don't.
  const isNo = l.side ? l.side === "no"
    : (/\(NO\)\s*$/.test(t) || /^NO\s*[ - -]/i.test(lab) || /\bunder\b/i.test(lab));
  return `<span class="sidetag ${isNo ? "no" : "yes"}">${isNo ? "NO" : "YES"}</span> `;
}

function renderCombo(c, tag, extraCls) {
  const abbr = (mu) => {
    if (!mu) return "";
    if (mu.includes(" @ ")) return mu.split(" @ ").map((t) => t.split(" ").pop()).join("@");
    // Tennis / any "A vs B" -> last names, so a leg like "Match in straight
    // sets" isn't a mystery: "Straight sets · Sinner v Alcaraz".
    if (mu.includes(" vs ")) return mu.split(" vs ").map((t) => t.split(" ").pop()).join(" v ");
    return mu.length <= 5 ? mu : "";  // short tags (e.g. coin) ok; long titles skip
  };
  const legs = c.legs.map((l) => {
    const typeTag = l.type ? `<span class="legtag">${l.type}</span> ` : "";
    const liveDot = l.live ? `🔴 ` : "";
    const game = l.matchup ? ` <span class="leggame">${abbr(l.matchup)}</span>` : "";
    // "where on Kalshi" (tennis series + tournament) so the leg is findable.
    const where = l.where ? ` <span class="legwhere" title="find this on Kalshi">📍${l.where}</span>` : "";
    const avg = simAvgTag(l);
    return `<li>${liveDot}${typeTag}${sideTag(l)}${l.pick}${game}${where} <span style="color:var(--muted)">(${l.prob_pct}%${l.price_cents != null ? `, ${l.price_cents}¢` : ""})</span>${avg}</li>`;
  }).join("");
  let nums = `<span>Combined chance <b>${c.combined_prob_pct}%</b></span>
              <span>Fair payout <b>${c.fair_payout_x}×</b></span>`;
  if (c.ev_pct != null) {
    const netEv = c.ev_net_pct != null
      ? ` <span class="small" style="color:var(--muted)" title="after Kalshi's per-leg taker fees">(net ${c.ev_net_pct >= 0 ? "+" : ""}${c.ev_net_pct}%)</span>` : "";
    nums += `<span>Parlay payout <b>${c.parlay_payout_x}×</b></span>
             <span>EV <b class="${c.ev_pct >= 0 ? "ev pos" : "ev neg"}">${c.ev_pct >= 0 ? "+" : ""}${c.ev_pct}%</b>${netEv}</span>`;
  }
  // Whether the targets you REQUIRED were actually met. This was computed all
  // along and never shown: ask for "require 5x payout" on a board whose legs are
  // capped at 70% and the builder returns its best effort -- 3.94x -- with
  // nothing on screen to say the hard target was missed, so the slip reads like
  // the answer you asked for.
  const band = (c.target_pct != null)
    ? `<span>each leg <b>${c.target_pct}%${c.cap_pct != null ? `–${c.cap_pct}%` : "+"}</b></span>` : "";
  const edgeNote = (c.min_edge_c != null)
    ? `<span>🎯 edges ≥ <b>${c.min_edge_c}¢</b> (model vs price${c.excluded_no_edge ? `; ${c.excluded_no_edge} legs below it excluded` : ""})</span>` : "";
  const legsNote = (c.legs_target != null && c.legs_mode && c.legs_mode !== "off")
    ? `<span>${c.legs_target} legs <b style="color:${c.legs_met === false ? "#e0566a" : "#3ad17a"}">${c.legs_met === false ? `✗ got ${c.legs_used}` : "✓"}</b></span>` : "";
  const payNote = (c.target_payout_x && c.payout_mode && c.payout_mode !== "off")
    ? `<span>payout ≥${c.target_payout_x}× <b style="color:${c.payout_reached ? "#3ad17a" : "#e0566a"}">${c.payout_reached ? "✓" : `✗ best ${c.fair_payout_x}×`}</b></span>` : "";
  let warn = "";
  if (c.hard_ok === false) {
    const miss = [];
    if (c.legs_met === false) miss.push("the leg count");
    if (c.target_payout_x && !c.payout_reached) miss.push(`a ${c.target_payout_x}× payout`);
    // Name the actual ceiling when the leg count is what failed. "Asked 19,
    // this board tops out at 12" is actionable; "couldn't hit it" is not.
    const legsWhy = (c.legs_met === false && c.legs_ceiling)
      ? `This board can only assemble <b>${c.legs_ceiling}</b> legs from the games and prop types you selected (${c.legs_target} asked), so you're seeing the ${c.legs_used}-leg slip closest to it. Select more games, turn on more prop types, allow same-game parlays, or widen the confidence band.`
      : null;
    warn = `<div class="small" style="margin-top:4px;color:#e0566a">⚠️ Couldn't hit ${miss.join(" or ") || "one of your required targets"} on this board - showing the closest slip. ${
      legsWhy ? legsWhy
      : (c.target_payout_x && !c.payout_reached && c.cap_pct != null)
        ? `A ceiling of ${c.cap_pct}% caps each leg's payout, so ${c.legs_used} of them can reach about ${c.fair_payout_x}× at most: raise the ceiling or add legs.`
        : "Loosen a target or add legs."}</div>`;
  }
  return `<div class="combo ${extraCls || ""}">
    <div class="chead">
      <span class="ctag">${tag || c.n_legs + "-team parlay"}</span>
      <span class="small">${c.n_legs} legs</span>
    </div>
    <ul class="legs">${legs}</ul>
    <div class="cnums">${nums}${band}${edgeNote}${legsNote}${payNote}</div>
    ${maxBetNote(c)}
    ${warn}
  </div>`;
}

let _slatePoll = null;   // poll handle while the MLB slate builds
let _slateFails = 0;     // consecutive transient failures, for the backoff
async function loadBaseball(silent) {
  const gamesBox = $("bbGames");
  const combosBox = $("bbCombos");
  const date = $("bbDate").value;
  if (!silent) {
    gamesBox.innerHTML = `<div class="empty">Loading slate…</div>`;
    combosBox.innerHTML = `<div class="empty">Crunching combos…</div>`;
  }
  try {
    const r = await fetch("/api/baseball/today?date=" + date);
    // A 5xx (or the service worker's offline marker) is the network blinking,
    // not an answer. Retry on a backoff and KEEP whatever board is already on
    // screen -- wiping a rendered slate to say "failed" is strictly worse than
    // showing yesterday's numbers for another six seconds.
    if (r.status >= 500) {
      _slateFails += 1;
      const wait = Math.min(30000, 3000 * _slateFails);
      const already = gamesBox.querySelector(".game, .gamecard, table");
      if (!already) {
        gamesBox.innerHTML = `<div class="empty">Reconnecting… (attempt ${_slateFails})</div>`;
      }
      clearTimeout(_slatePoll);
      _slatePoll = setTimeout(() => loadBaseball(!!already), wait);
      return;
    }
    // 202 = the slate is still simulating. A cold build runs every game through
    // the engine, which is far longer than a request should be held open, so the
    // server answers immediately and we poll. Without this the request outlived
    // the worker timeout and came back as a 502 -- "Failed to load slate", with
    // nothing in the logs to say why.
    if (r.status === 202) {
      if (!silent) {
        gamesBox.innerHTML = `<div class="empty">Simulating every game on the slate… (~1 min cold, then it's cached)</div>`;
        combosBox.innerHTML = "";
      }
      clearTimeout(_slatePoll);
      _slatePoll = setTimeout(() => loadBaseball(true), 6000);
      return;
    }
    const d = await r.json();
    _slateFails = 0;
    if (d.error) { if (!silent) { gamesBox.innerHTML = `<div class="empty">${d.error}</div>`; combosBox.innerHTML = ""; } return; }
    // The season switch (baseball.MLB_SIMS_PAUSED): the server says so with a
    // 200 and no games. Say it once and stop polling -- a 202 here would have
    // read "Simulating every game..." forever.
    if (d.paused) {
      gamesBox.innerHTML = `<div class="empty">⏸ ${escapeHtml(d.message || "MLB simulations are paused for the season.")}</div>`;
      combosBox.innerHTML = "";
      clearTimeout(_slatePoll);
      return;
    }
    if (!Array.isArray(d.games)) { throw new Error("malformed slate"); }
    if (!d.games.length) {
      gamesBox.innerHTML = `<div class="empty">No MLB games scheduled for ${date}.</div>`;
      combosBox.innerHTML = `<div class="empty">No games, no combos.</div>`;
      return;
    }
    // Store the raw slate, then render in the user's chosen sort order (this also
    // preserves which games have their props panel expanded across refreshes).
    bbSlateGames = d.games;
    renderSlateGames();
    // The server handed us a recent-but-expired board so the screen fills
    // instantly; the fresh build is running behind it. Poll it in, quietly.
    if (d.refreshing) {
      clearTimeout(_slatePoll);
      _slatePoll = setTimeout(() => loadBaseball(true), 8000);
    }
    loadBaseballRecord();
    loadPropLog();
    loadSlipLog();

    const c = d.combos;
    bbCombosData = Object.assign({}, c, { games: d.games || [] });
    let html = "";
    // Unified combo maker: a game-selection grid + the targets, all persisted
    // across the auto-refresh so an in-progress build is never clobbered.
    const maxN = c.max_legs_available || 0;
    // Single-game slates (e.g. the day back from the All-Star break) can't form
    // cross-game combos, so the backend falls back to same-game parlays and flags
    // same_game_only. Show the maker in that case too - defaulted to same-game.
    if (maxN >= 2 || c.same_game_only) {
      const bsKeys = Object.keys(c.by_size || {}).map(Number);
      const effMax = c.same_game_only ? (bsKeys.length ? Math.max(...bsKeys) : 4) : maxN;
      const sgOnly = !!c.same_game_only;
      const def = Math.min(parlayLegs, effMax);
      const sel = (id, opts, cur) => `<select id="${id}" style="width:auto;padding:2px 4px">`
        + opts.map(([v, lbl]) => `<option value="${v}"${v === cur ? " selected" : ""}>${lbl}</option>`).join("") + `</select>`;
      // Locked daily slips ride as TABS beside the custom maker: the recipes
      // have server-side constants for knobs (presets.py), auto-built every
      // day, rebuilt when lineups post, logged + graded as a unit. Selecting
      // one hides the custom maker; "Custom" brings it back untouched.
      html += `<div class="small" id="presetTabs" style="margin:8px 0 2px">${_PRESET_TABS.map(([pid, lbl]) =>
        `<button class="leanchip preset-tab" data-pid="${pid}" onclick="showPreset('${pid}')" style="cursor:pointer;margin-right:4px">${lbl}</button>`).join("")}</div>
        <div id="presetBestLine" class="small" style="margin:0 0 4px"></div>
        <div id="presetBox" class="hidden"></div>`;
      html += `<div class="combomaker" id="comboMaker">
        🎯 <b>Combo maker</b>
        <div class="small" style="margin:4px 0 2px">Pick which games (or a single team) the combo must come from - or <b>ALL GAMES</b>:</div>
        ${renderGameGrid(d.games)}
        <div style="margin-top:8px">each leg ≥
        <input id="comboTarget" type="number" min="5" max="97" value="${cfv("comboTarget", parlayTarget)}" style="width:54px"/>%
        and ≤ <input id="comboCap" type="number" min="0" max="99" value="${cfv("comboCap", parlayCap || "")}" placeholder="-" style="width:54px"/>% likely</div>
        <div class="small" style="margin-top:2px;color:var(--muted)">Leave the ceiling blank for no upper limit. Set one and each market walks to the line that lands in the band - Over 3.5 at 90% becomes Over 4.5 or 5.5, and a run line at 40% becomes the NO side.</div>
        <div class="small" style="margin-top:6px">goal
          ${sel("comboObjective", [["balanced", "⚖️ best odds that aren't -EV"], ["safe", "🛡️ likeliest, any price"], ["value", "💰 best value"]], cfv("comboObjective", comboObjectivePref))}
          &nbsp;side
          ${sel("comboSides", [["both", "↔️ YES or NO"], ["yes", "✅ YES only"], ["no", "🚫 NO only"]], cfv("comboSides", comboSidesPref))}
          &nbsp;<span title="Edge mode: keep only legs where OUR pre-blend model number beats the leg's own Kalshi ask by at least this many cents. Blank = off. Pair it with the confidence floor above to keep the edges likely.">🎯 edge ≥
          <input id="comboMinEdge" type="number" step="1" min="-20" max="30" value="${cfv("comboMinEdge", comboMinEdgePref)}" placeholder="-" style="width:52px"/>¢</span>
        </div>
        <div class="small" id="comboSidesHint" style="margin-top:2px;color:var(--muted)"></div>
        <div class="small" style="margin-top:6px">
          ${sel("comboLegsMode", [["prefer", "recommend"], ["require", "require"], ["off", "off"]], cfv("comboLegsMode", comboLegsModePref))}
          <input id="comboN" type="number" min="2" max="30" value="${cfv("comboN", def)}" style="width:50px"/> legs
          &nbsp;${sel("comboConn", [["or", "OR"], ["and", "AND"]], cfv("comboConn", comboConnPref))}&nbsp;
          ${sel("comboPayoutMode", [["off", "off"], ["prefer", "recommend"], ["require", "require"]], cfv("comboPayoutMode", comboPayoutModePref))}
          reach <input id="comboPayout" type="number" min="0" step="any" value="${cfv("comboPayout", parlayPayout)}" style="width:60px"/>× payout
        </div>
        <label class="small" style="display:inline-block;margin-top:6px"><input type="checkbox" id="comboSameGame"${cfv("comboSameGame", comboSameGamePref || sgOnly) ? " checked" : ""}${sgOnly ? " disabled" : ""} style="width:auto"/> allow same-game parlays ${lockTag("mixed_parlay")}</label>${sgOnly ? `<div class="small" style="margin-top:4px;color:var(--muted)">Only one game on the slate today - combos stack correlated legs from that game, priced with the correlation-aware sim.</div>` : ""}
        &nbsp;<label class="small" style="display:inline-block"><input type="checkbox" id="comboLive"${comboIncludeLive ? " checked" : ""} style="width:auto" onchange="comboIncludeLive=this.checked;renderLiveWarn()"/> 🔴 include games in progress</label>
        <div id="liveWarn">${liveWarnHtml()}</div>
        ${mlbTypeChipRow()}
        <div style="margin-top:6px">
          <button class="track-mini primary-mini" onclick="buildCombo()">Build</button>
          <button class="track-mini" style="margin-left:6px" onclick="buildCombo(true)" title="Ignore the settings above and build the likeliest slip that still pays Kalshi's ${MAX_BET_X}× ceiling">🎰 Max bet (${MAX_BET_X}×)</button>
          <button class="track-mini" style="margin-left:6px" onclick="buildCombo(false, true)" title="One input: the payout in the × box above. The maker chooses the leg count, the confidence level and the games on its own - the likeliest slip that reaches your number and isn't priced against you.">⚡ Optimal for my ×</button>
        </div>
        <div class="small" style="margin-top:4px">Each target (legs / payout) can be a hard <b>require</b>, a soft <b>recommend</b>, or <b>off</b>; combine them with <b>AND</b>/<b>OR</b>. Every line in the prop-type list below is simulated (the chips are the full set). <b>Same-game on</b> may stack correlated legs from one game; off keeps one leg per game.</div>
        ${modelLegend()}
        <div id="comboOut"></div>
      </div>`;
      setTimeout(updateComboSidesHint, 0);   // after this html reaches the DOM
    }
    // The auto-built suggestion slips (safest / best value / best prop / live /
    // mixed) used to render here. They were rebuilt on every slate load whether
    // or not anyone scrolled to them -- ~26 MB and seconds of work per request on
    // an instance with none to spare. The combo MAKER above is unchanged and
    // builds the same slips on demand from whatever you select.
    // Preserve a built combo slip across the auto-refresh so it isn't wiped while
    // you're reading/screenshotting it. (Control values are restored from prefs.)
    // NEVER re-render the maker while a build is running. The progress bar is a
    // LIVE element inside this container, and the innerHTML snapshot-and-restore
    // below copies its markup as TEXT: the real element is destroyed, its
    // interval sees itself detached and stops, and what gets pasted back is a
    // dead photograph of the bar frozen at whatever it said that instant. The
    // rebuild also blows away the focused button, which is why the blue ring
    // around "Optimal for my x" vanished at the same moment the timer stuck.
    // Nothing in the maker needs refreshing mid-build anyway -- the slate cards
    // above it still update.
    if (!comboBuilding) {
      const prevCombo = (() => { const el = $("comboOut"); return el ? el.innerHTML : ""; })();
      combosBox.innerHTML = html;
      if (prevCombo) { const el = $("comboOut"); if (el) el.innerHTML = prevCombo; }
      applyPresetTab();   // the re-render must not snap a preset tab back to Custom
    }
    // Keep the Pick 6 board in sync with the loaded slate/date.
    if ($("bbPick6") && $("bbPick6").dataset.loaded && !$("bbPick6").classList.contains("hidden")) loadPick6();
  } catch (e) {
    // Same reasoning as the 5xx branch: a throw here is almost always a dropped
    // connection, and the old behaviour (paint "Failed to load slate", stop) had
    // no way back -- the poll chain only re-armed inside the 202 branch, so one
    // blink stranded the page until the user refreshed by hand. Retry.
    _slateFails += 1;
    const already = gamesBox.querySelector(".game, .gamecard, table");
    if (!already) {
      gamesBox.innerHTML = `<div class="empty">Failed to load slate - retrying…</div>`;
      combosBox.innerHTML = "";
    }
    if (_slateFails <= 10) {
      clearTimeout(_slatePoll);
      _slatePoll = setTimeout(() => loadBaseball(!!already), Math.min(30000, 3000 * _slateFails));
    } else if (!already) {
      gamesBox.innerHTML = `<div class="empty">Failed to load slate. <a href="#" onclick="_slateFails=0;loadBaseball();return false">Try again</a></div>`;
    }
  }
}

// Kalshi titles are exchange-authored text dropped straight into markup here,
// so they get escaped rather than trusted.
function escapeHtml(x) {
  return String(x == null ? "" : x).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// ---------------------------------------------------------------------------
// Futures: long-dated Kalshi contracts, ranked by annual yield.
//
// Deliberately market-only - no model, no edge claim. The job here is to make
// the risk/return trade visible: every row shows what it pays per year NEXT TO
// the chance it pays nothing, because those are the same number seen twice.
// ---------------------------------------------------------------------------
let futLoaded = false;
let futTimer = null;

// --- Modeled futures: the markets our season sims actually price ------------
// The all-futures board can never show a positive expected return (at the
// market's own probability the fee makes every row negative). These rows can,
// because the model is allowed to disagree - so this is the default view.
let mfTimer = null;

function initFutures() {
  if (futLoaded) return;
  futLoaded = true;
  ["futSort", "futMinProb", "futMaxDays", "futMinVol"].forEach((id) =>
    $(id)?.addEventListener("change", loadFutures));
  $("futQ")?.addEventListener("input", () => {
    clearTimeout(futTimer);
    futTimer = setTimeout(loadFutures, 300);
  });
  ["mfSort", "mfMarket", "mfMaxDays", "mfPos", "mfSide", "mfInSeason"].forEach((id) =>
    $(id)?.addEventListener("change", loadModeledFutures));
  $("mfQ")?.addEventListener("input", () => {
    clearTimeout(mfTimer);
    mfTimer = setTimeout(loadModeledFutures, 300);
  });
  document.querySelectorAll("#futSubtabs .subtab").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#futSubtabs .subtab").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      const sub = b.dataset.futsub;
      $("futModeledView").classList.toggle("hidden", sub !== "modeled");
      $("futAllView").classList.toggle("hidden", sub !== "all");
      if (sub === "all") loadFutures(); else loadModeledFutures();
    });
  });
  loadModeledFutures();
}

function evCls(v) {
  return v >= 15 ? "good" : v > 0 ? "ok" : "meh";
}

async function loadModeledFutures() {
  const out = $("mfOut");
  if (!out) return;
  const q = ($("mfQ") || {}).value || "";
  const sort = ($("mfSort") || {}).value || "best";
  const mkt = ($("mfMarket") || {}).value || "";
  const maxDays = ($("mfMaxDays") || {}).value || "";
  const pos = ($("mfPos") || {}).value ?? "1";
  const side = ($("mfSide") || {}).value || "";
  const inSeason = $("mfInSeason") && $("mfInSeason").checked;
  out.innerHTML = `<div class="empty">Reading the season simulations…</div>`;
  try {
    let u = `/api/futures/modeled?limit=80&sort=${sort}&positive_only=${pos}`
      + `&q=${encodeURIComponent(q)}`;
    if (mkt) u += `&markets=${mkt}`;
    if (maxDays) u += `&max_days=${maxDays}`;
    if (inSeason) u += `&in_season=1`;
    const d = await (await fetch(u)).json();
    if (d.building) {
      out.innerHTML = `<div class="empty">Running the season simulations… first rows appear in a few seconds.</div>`;
      clearTimeout(mfTimer);
      mfTimer = setTimeout(loadModeledFutures, 3000);
      return;
    }
    if (d.error) { out.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    // The board publishes each model as it lands, so keep polling quietly while
    // the slower leagues finish rather than blocking on the whole set.
    if (d.partial) {
      clearTimeout(mfTimer);
      mfTimer = setTimeout(loadModeledFutures, 6000);
    }
    const cnt = $("futCount");
    if (cnt) cnt.textContent = `${d.total.toLocaleString()} shown · ${d.universe.toLocaleString()} modeled`
      + (d.partial ? " · still loading…" : "");
    if (side) d.rows = d.rows.filter((r) => (r.side || "yes") === side);
    if (!d.rows.length && d.partial) {
      out.innerHTML = `<div class="empty">Loaded ${(d.loaded || []).join(", ") || "…"} - still simulating the rest.</div>`;
      return;
    }
    if (!d.rows.length) {
      out.innerHTML = `<div class="empty">Nothing matches - try "everything" instead of only +EV, or clear the search.</div>`;
      return;
    }
    out.innerHTML = `<div class="futtablewrap"><table class="futtable">
      <thead><tr>
        <th>Contract</th><th class="r">Buy</th><th class="r">Model</th>
        <th class="r">Fair</th><th class="r">Exp. return</th><th class="r">Per yr</th>
        <th class="r">Settles</th>
      </tr></thead><tbody>
      ${d.rows.map((r) => `<tr>
        <td>
          <div class="futtitle"><span class="sidetag ${r.side || "yes"}">${(r.side || "yes").toUpperCase()}</span> ${escapeHtml(r.label)}${r.suspect ? `<span class="futflag" title="${escapeHtml(r.disagreement ? "Our own models disagree - " + r.disagreement : "Model and market disagree so wildly that a mis-mapped team or a subtly different market definition is the likelier explanation.")}">${r.disagreement ? "models disagree" : "check"}</span>` : ""}${r.thin ? `<span class="futflag" title="Thinly quoted - you may not get filled at this price.">thin</span>` : ""}</div>
          <div class="futsub">${escapeHtml(r.sport_label)} · ${escapeHtml(r.market_label)} · trust ${r.trust}${r.trust_measured ? ` <span class="trustok" title="Weight measured on ${r.trust_n} graded results">✓ measured</span>` : ` <span class="trustno" title="This model has never been scored against graded results - the weight is a cautious default, not a track record.">unvalidated</span>`}${r.in_season === false ? " · <b>off-season</b>" : ""}</div>
        </td>
        <td class="r"><b>${r.price_cents}¢</b></td>
        <td class="r">${r.model_pct}%</td>
        <td class="r">${r.fair_pct}%</td>
        <td class="r"><span class="futapy ${evCls(r.ev_pct)}">${r.ev_pct > 0 ? "+" : ""}${r.ev_pct}%</span></td>
        <td class="r">${r.apy_pct == null ? "-" : (r.apy_pct > 0 ? "+" : "") + r.apy_pct + "%"}</td>
        <td class="r">${r.days == null ? "-" : futDays(r.days)}</td>
      </tr>`).join("")}
      </tbody></table></div>
      ${d.partial ? `<div class="small" style="margin-top:6px">⏳ Still simulating - loaded ${escapeHtml((d.loaded || []).join(", "))}. More rows will appear.</div>` : ""}
      <div class="small" style="margin-top:8px;color:var(--muted)">${escapeHtml(d.note)}</div>`;
  } catch (e) {
    out.innerHTML = `<div class="empty">Couldn't load - try again.</div>`;
  }
}

// Big APY numbers on short contracts are arithmetically true and practically
// meaningless - a 20-day hold compounded 18x assumes you survive all 18 rolls.
function futApy(r) {
  if (r.apy_pct == null) return "-";
  const v = r.apy_pct >= 1000 ? Math.round(r.apy_pct).toLocaleString() : r.apy_pct.toFixed(1);
  const cls = r.apy_pct >= 25 ? "good" : r.apy_pct >= 6 ? "ok" : "meh";
  return `<span class="futapy ${cls}">${v}%</span>${r.short_term ? `<span class="futflag" title="Short hold - the annual figure is extrapolated from a few weeks, and assumes you could repeat the trade all year and win every time.">extrap.</span>` : ""}`;
}

function futDays(d) {
  if (d >= 730) return `${(d / 365).toFixed(1)} yr`;
  if (d >= 60) return `${Math.round(d / 30.4)} mo`;
  return `${Math.round(d)} d`;
}

async function loadFutures() {
  const out = $("futOut");
  if (!out) return;
  const q = ($("futQ") || {}).value || "";
  const sort = ($("futSort") || {}).value || "best";
  const minProb = ($("futMinProb") || {}).value || "95";
  const maxDays = ($("futMaxDays") || {}).value || "";
  const minVol = ($("futMinVol") || {}).value || "";
  out.innerHTML = `<div class="empty">Scanning Kalshi's long-dated markets…</div>`;
  try {
    let u = `/api/futures?limit=80&sort=${sort}&min_prob=${minProb}`
      + `&q=${encodeURIComponent(q)}`;
    if (maxDays) u += `&max_days=${maxDays}`;
    if (minVol) u += `&min_volume=${minVol}`;
    const d = await (await fetch(u)).json();
    if (d.building) {
      // Cold start: the sweep runs server-side on a background thread. Poll.
      out.innerHTML = `<div class="empty">Scanning Kalshi's long-dated markets… this takes about half a minute the first time.</div>`;
      clearTimeout(futTimer);
      futTimer = setTimeout(loadFutures, 4000);
      return;
    }
    if (d.error) { out.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    const cnt = $("futCount");
    if (cnt) cnt.textContent = `${d.total.toLocaleString()} match · ${d.universe.toLocaleString()} tracked`;
    const tiers = $("futTiers");
    if (tiers && d.summary && d.summary.tiers) {
      tiers.innerHTML = `What's on offer, by how safe the market says it is - `
        + d.summary.tiers.map((t) =>
          `<b>${t.tier}</b> ${t.n.toLocaleString()} (median ${t.median_apy == null ? "-" : t.median_apy + "%"}/yr)`).join(" · ");
    }
    if (!d.rows.length) {
      out.innerHTML = `<div class="empty">Nothing matches. Try a lower safety floor, a longer window, or a broader search.</div>`;
      return;
    }
    out.innerHTML = `<div class="futtablewrap"><table class="futtable">
      <thead><tr>
        <th>Contract</th><th class="r">Buy</th><th class="r">Pays/yr</th>
        <th class="r">Return</th><th class="r">Settles</th>
        <th class="r">Loss risk</th><th class="r">Traded</th>
      </tr></thead><tbody>
      ${d.rows.map((r) => `<tr>
        <td>
          <div class="futtitle"><span class="sidetag ${r.side}">${r.side.toUpperCase()}</span> ${escapeHtml(r.title)}</div>
          <div class="futsub">${escapeHtml(r.subtitle || "")} <span class="futtick">${escapeHtml(r.ticker)}</span></div>
        </td>
        <td class="r"><b>${r.cost_cents}¢</b></td>
        <td class="r">${futApy(r)}</td>
        <td class="r">${r.return_pct}%</td>
        <td class="r">${futDays(r.days)}</td>
        <td class="r"><span class="futrisk t-${r.tier.replace(/ /g, "-")}">${r.loss_pct}%</span></td>
        <td class="r">${Math.round(r.volume).toLocaleString()}</td>
      </tr>`).join("")}
      </tbody></table></div>
      <div class="small" style="margin-top:8px;color:var(--muted)">${escapeHtml(d.note)}</div>`;
  } catch (e) {
    out.innerHTML = `<div class="empty">Couldn't load futures - try again.</div>`;
  }
}

// ---- Navigation: pages and their views ----------------------------------------------------------------------------
// The owner, 2026-12-03: "put everything where it goes ... pick6 should be in both nfl, NBA. Dfs should be in both NFL
// and NBA ... reopen the MLB tab BUT ONLY for data". Every sport is one page, and every page offers the same kinds of
// view in the same order (Games, Players, Props, Pick 6, DFS, Combos, Season); the markets and the tools sit in groups
// of their own. A card two pages share -- the DFS builder, the props scanner, the season simulator, the Pick 6 ledger,
// the NFL player board -- is ONE node parked in #parking and moved into the view that shows it (_mountShared), so its
// listeners, its loaded board and anything typed into it follow it from the NFL page to the NBA page and back. The
// place is kept in the address (#nfl/dfs): a refresh, the back button and a bookmark land where the owner was.
const _PAGE_ALIAS = { bestbets: "home", sports: "home", baseball: "mlb", matchups: "nfl", sim: "nfl" };
const _VIEW_ALIAS = { lol: { pick6: "matches", futures: "matches" } };   // LoL's three views live in one card
const _lastView = {};
let _page = null;
function _pageViews(page) {
  return [...document.querySelectorAll(`#tab-${page} .viewnav .vtab`)].map((b) => b.dataset.view);
}
function _mountShared(id, page, view, name) {
  const el = $(id);
  const m = document.querySelector(`#tab-${page} .view[data-view="${view}"] .mount[data-mount="${name}"]`);
  if (el && m && el.parentElement !== m) m.appendChild(el);
  return el;
}
function showPage(page, view, opts) {
  opts = opts || {};
  page = _PAGE_ALIAS[page] || page;
  if (!$("tab-" + page)) page = "home";
  const views = _pageViews(page);
  if (!view || !views.includes(view)) view = _lastView[page] || views[0] || "main";
  const changed = page !== _page;
  _page = page; _lastView[page] = view;
  document.querySelectorAll(".tab").forEach((b) => {
    const on = b.dataset.tab === page;
    b.classList.toggle("active", on);
    if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
  document.querySelectorAll("main > .page").forEach((p) => p.classList.toggle("hidden", p.id !== "tab-" + page));
  const root = $("tab-" + page);
  root.querySelectorAll(".viewnav .vtab").forEach((b) => {
    const on = b.dataset.view === view;
    b.classList.toggle("active", on);
    b.setAttribute("aria-selected", String(on));
  });
  const shown = (_VIEW_ALIAS[page] || {})[view] || view;
  root.querySelectorAll(":scope > .view").forEach((v) => v.classList.toggle("hidden", !!views.length && v.dataset.view !== shown));
  try { localStorage.setItem("vigilPlace", page + "/" + view); } catch (e) { /* a private window: not remembered */ }
  const hash = "#" + page + (views.length > 1 ? "/" + view : "");
  if (!opts.fromHistory && location.hash !== hash) {
    if (opts.push) history.pushState(null, "", hash); else history.replaceState(null, "", hash);
  }
  const t = document.querySelector(`.tab[data-tab="${page}"]`);
  if (changed && t && t.scrollIntoView) t.scrollIntoView({ block: "nearest", inline: "nearest" });
  if (opts.push) window.scrollTo({ top: 0 });
  // The first showPage can run before the scripts after app.js have executed (init awaits one fetch, which may
  // land first): an opener's typeof checks would then skip silently and a deep link would open blank. The scripts
  // sit at the end of the body, so all have run by DOMContentLoaded -- never wait for `load`, which also waits on the
  // web font and would hold the first page blank on a phone whose font host stalls.
  const open = _PAGE_OPEN[page];
  if (open && document.readyState !== "loading") open(view);
  else if (open) document.addEventListener("DOMContentLoaded", () => { if (_page === page && _lastView[page] === view) open(view); }, { once: true });
  setTimeout(_foldCheck, 0);
}
// The link in a late-swap email names a saved lineup too (#nba/dfs/<its id>): the page opens it and runs Late swap.
let _askedLineup = null;
function _placeFromAddress() {
  const h = (location.hash || "").replace(/^#/, "");
  if (h) { const [p, v, id] = h.split("/"); _askedLineup = id ? { page: p, id } : null; return [p, v || null]; }
  try {
    const s = localStorage.getItem("vigilPlace");
    if (s) { const [p, v] = s.split("/"); return [p, v || null]; }
  } catch (e) { /* a private window: the landing page */ }
  return ["home", "best"];
}
// What each page does when one of its views opens. Every loader below loads once and re-renders after (each keeps
// its own dataset.loaded / *_Loaded flag), so moving between views never refetches a board already on screen.
const _PAGE_OPEN = {
  home: (v) => {
    if (v === "best" && !$("bbetsResults").dataset.loaded) { $("bbetsResults").dataset.loaded = "1"; loadBestBets(); }
    if (v === "live" && !_liveLoaded) { _liveLoaded = true; loadLive(); }
    if (v === "markets" && !$("sportResults").dataset.loaded) { $("sportResults").dataset.loaded = "1"; loadSports(); }
  },
  nfl: (v) => nflView(v),
  cfb: (v) => setFbLeague(v === "fcs" ? "fcs" : "cfb"),
  nba: (v) => nbaView(v),
  nhl: (v) => { if (v === "season") mountFeat("nhl", "season", ["nhl"]); else initNHL(); },
  mlb: (v) => mlbView(v),
  soccer: () => initSoccer(),
  ufc: (v) => { if (v === "dfs") mountSim("ufc", "dfs", "ufc-dfs"); else initUFC(); },
  tennis: () => initTennis(),
  racing: (v) => { if (v === "dfs") mountSim("racing", "dfs", "racing-dfs"); else mountFeat("racing", "season", ["f1", "nascar"]); },
  lol: (v) => lolView(v),
  crypto: () => { if (typeof initCrypto === "function") initCrypto(); },
  weather: (v) => {
    if (v === "sim") { mountSim("weather", "sim", "weather"); return; }
    if (!$("wxResults").dataset.loaded) { $("wxResults").dataset.loaded = "1"; loadWeather(); }
  },
  commodities: () => mountSim("commodities", "main", "price"),
  combine: () => loadCombineCats(),
  futures: () => initFutures(),
  ledger: () => loadLedger(),
  research: () => { if (typeof initResearch === "function") initResearch(); },
  ai: () => { if (typeof initVigilAI === "function") initVigilAI(); if (typeof initArenaRemote === "function") initArenaRemote(); },
};
function setupTabs() {
  $("bbetsBtn")?.addEventListener("click", loadBestBets);
  document.querySelectorAll(".tab").forEach((btn) =>
    btn.addEventListener("click", () => showPage(btn.dataset.tab, null, { push: true })));
  document.querySelectorAll(".viewnav .vtab").forEach((btn) =>
    btn.addEventListener("click", () => showPage(btn.closest(".page").id.slice(4), btn.dataset.view, { push: true })));
  document.querySelectorAll(".brand[data-page]").forEach((a) =>
    a.addEventListener("click", (e) => { e.preventDefault(); showPage("home", "best", { push: true }); }));
  window.addEventListener("popstate", () => { const [p, v] = _placeFromAddress(); showPage(p, v, { fromHistory: true }); });
  // the settings fold closes when the owner taps anywhere else
  document.addEventListener("click", (e) => {
    const box = $("settingsBox");
    if (box && box.open && !box.contains(e.target)) box.open = false;
  });
}

// ---- The shared cards ------------------------------------------------------------------------------------------------
// The simulator card serves every DFS page (one DraftKings builder: NFL, UFC, F1/NASCAR, LoL), the weather page's
// "simulate a high" and the commodities page. Each page has one job for it, so its mode picker hides and the sport
// picker offers that page's sports only. MLB's sim-driven DFS and the baseball game sim are gone with the paused season.
const _SIM_CTX = {
  "nfl-dfs": { mode: "dfs", sports: ["nfl"], title: "💰 NFL DFS (DraftKings)",
    intro: "Pick a DraftKings slate and contest, or load the contest's salary file. The tournament board, the lineup sheet, the player picker, your own lineup's evaluation, real fields and the postgame are all here." },
  "ufc-dfs": { mode: "dfs", sports: ["ufc"], title: "💰 UFC DFS (DraftKings)",
    intro: "Pick a DraftKings slate and contest, or load the contest's salary file; lineups are built under the cap off the fight simulator." },
  "racing-dfs": { mode: "dfs", sports: ["f1", "nascar"], title: "💰 Racing DFS (DraftKings)",
    intro: "F1 or NASCAR: pick a DraftKings slate and contest, or load the salary file; lineups come off the race simulator, with the starting grid you can paste in." },
  "lol-dfs": { mode: "dfs", sports: ["lol"], title: "💰 LoL DFS (DraftKings)",
    intro: "Captain mode: pick a DraftKings slate or load the salary file; lineups come off each player's recent per-map history." },
  weather: { mode: "weather", sports: null, title: "🎲 Simulate a daily high",
    intro: "Thousands of runs of a city's high temperature off the NOAA forecast and its measured error: the chance of clearing any target." },
  price: { mode: "price", sports: null, title: "🛢️ Commodity price simulator",
    intro: "Thousands of runs of a commodity's price over the days ahead at its recent volatility: the range of outcomes and the chance of clearing a target." },
};
let _simReady = null, _simCtx = null;
// One results box and one pasted file per page: the NFL lineups must not show under "UFC DFS" or the commodity
// simulator. The box on screen is detached (its id dropped) and kept for its page, so a build still running writes
// into ITS page's box (every runner reads $("simResults") once, before its first await) and never the new page's.
const _simKept = {};
function _simSwap(key) {
  if (_simCtx === key) return;
  const cur = $("simResults"), csv = $("dfsCsv"), fn = $("dfsFileName");
  if (_simCtx === null) { _simCtx = key; return; }       // the card's first page keeps the template's own box
  if (cur) {
    cur.removeAttribute("id");
    _simKept[_simCtx] = { box: cur, csv: csv ? csv.value : "", file: fn ? fn.textContent : "" };
  }
  const k = _simKept[key];
  let box = k ? k.box : null;
  if (!box) {
    box = document.createElement("div");
    box.className = "markets";
    box.style.marginTop = "12px";
    box.innerHTML = `<div class="empty">${(_SIM_CTX[key] || {}).mode === "dfs" ? "Pick a slate and build." : "Set it up and run."}</div>`;
  }
  box.id = "simResults";
  if (cur) cur.replaceWith(box);
  if (csv) csv.value = k ? k.csv : "";
  if (fn) { fn.textContent = k ? k.file : ""; fn.style.color = ""; }
  _simCtx = key;
}
function _simAllowed() { return (_SIM_CTX[_simCtx] || {}).sports || null; }
async function mountSim(page, view, key) {
  const c = _SIM_CTX[key];
  _mountShared("simCard", page, view, "sim");
  _simSwap(key);
  $("simTitle").textContent = c.title;
  $("simIntro").textContent = c.intro;
  if (!_simReady) _simReady = initSim();
  await _simReady;
  $("simMode").value = c.mode;
  $("simMode").classList.add("hidden");
  $("simCard").dataset.mode = c.mode;                 // the DFS layout puts the build row under the slate controls
  $("simBtn").textContent = c.mode === "dfs" ? "Build lineups" : "Run";
  simModeChange();
  const sel = $("dfsSport");
  if (sel && c.sports) {
    for (const o of sel.options) { o.hidden = !c.sports.includes(o.value); o.disabled = o.hidden; }   // iOS ignores hidden
    sel.classList.toggle("hidden", c.sports.length < 2);
    if (!c.sports.includes(sel.value)) { sel.value = c.sports[0]; sel.dispatchEvent(new Event("change")); }
  }
}
// The season simulator (NFL, NBA, NHL, F1, NASCAR): each sport's Season view shows its own board only.
function mountFeat(page, view, sports) {
  _mountShared("featCard", page, view, "feat");
  document.querySelectorAll("#featCard .sportbtn[data-fsport]").forEach((b) =>
    b.classList.toggle("hidden", !sports.includes(b.dataset.fsport)));
  if (!sports.includes(_featSport) || !_featLoaded) {
    _featLoaded = true;
    setFeatSport(sports.includes(_featSport) ? _featSport : sports[0]);
  }
}
// The props scanner (static/matchups.js) on the NFL and NBA Props views: the page decides the sport.
function mountMx(page, view, sport) {
  _mountShared("mxCard", page, view, "mx");
  if (typeof mxSetSport === "function") mxSetSport(sport);
  else if (typeof initMatchups === "function") initMatchups();
}
function _mountP6Ledger(page) {
  _mountShared("p6LedgerBox", page, "pick6", "p6ledger");
  if (typeof p6LedgerShow === "function") p6LedgerShow();
}

// ---- Each sport's views ------------------------------------------------------------------------------------------------
let _nflPlayersMode = "sim";
function nflView(v) {
  initNFL();
  if (v === "games") { initNFLWeek(); return; }
  if (v === "players" || v === "pick6") {
    _mountShared("nflSimCard", "nfl", v, "nflSim");
    const p6 = v === "pick6";
    $("p6QuickNFL").classList.toggle("hidden", !p6);
    $("nflSimModes").classList.toggle("hidden", p6);
    $("nflSimTitle").textContent = p6 ? "🎯 Pick 6: the week's prop leans" : "🎲 Player projections";
    _nflSimView = p6 ? "pick6" : _nflPlayersMode;
    if (p6) {
      if (typeof p6qShow === "function") p6qShow($("p6QuickNFL"));
      _mountP6Ledger("nfl");
    }
    initNFLSim();
    return;
  }
  if (v === "props") { mountMx("nfl", "props", "nfl"); return; }
  if (v === "dfs") {
    mountSim("nfl", "dfs", "nfl-dfs");
    if (typeof nflSavedShow === "function") nflSavedShow($("nflSavedBox"));      // his saved lineups and their Late swap
    return;
  }
  if (v === "combos") { initNFLWeek(); return; }     // the maker builds its slips off the week board's slate
  if (v === "season") {
    mountFeat("nfl", "season", ["nfl"]);
    if (!$("nflResults").dataset.loaded) { $("nflResults").dataset.loaded = "1"; loadNFL(); } else renderNFL();
  }
}
function nbaView(v) {
  if (v === "games") { initNBA(); return; }
  if (v === "props") { mountMx("nba", "props", "nba"); return; }
  if (v === "pick6") {
    if (typeof p6qShow === "function") p6qShow($("p6QuickNBA"));      // the NBA Pick 6 quick picker and its list
    _mountP6Ledger("nba");
    return;
  }
  if (v === "dfs") {
    if (typeof nbaDfsShow === "function") nbaDfsShow($("nbaDfs"));
    if (typeof nbaContestShow === "function") nbaContestShow($("nbaContest"));   // the contest center (NBA only)
    return;
  }
  if (v === "season") mountFeat("nba", "season", ["nba"]);
}
// MLB is a finished season, read only: the review (static/mlbreview.js) and the graded records. Nothing here calls a
// path that simulates (mlb_review.READABLE: the game record, the prop and slip logs; the wall of wins is left out).
function mlbView(v) {
  if (v === "review") {
    const el = $("mlbReview");
    if (el && !el.dataset.loaded && typeof renderMlbReview === "function") { el.dataset.loaded = "1"; renderMlbReview(el); }
    return;
  }
  if (v === "records" && !$("bbPropLog").dataset.loaded) {
    $("bbPropLog").dataset.loaded = "1";
    loadBaseballRecord();
    loadPropLog();
    loadSlipLog("bbSlipLog", "mlb");
  }
}
function lolView(v) {
  if (v === "dfs") { mountSim("lol", "dfs", "lol-dfs"); return; }
  initLoL();
  const b = document.querySelector(`#lolSubtabs .subtab[data-lolsub="${v}"]`);
  if (b && !b.classList.contains("active")) b.click();
}

// ---- Long intro notes fold to two lines ------------------------------------
// The owner, 2026-11-26: "make the website easier to read and use". Every card
// opened on a paragraph of method notes -- the NFL week board's ran seven lines
// on a phone before the first game. The notes are the page's honesty, so they
// stay one tap away instead of going: every intro (p.sub) in the page's own
// markup shows two lines and a "more" toggle. A note a board renders at run
// time (a warning, an empty state) is never folded: this runs once, at load.
// The toggle hides itself wherever the note already fits in two lines, which
// is only measurable while its tab is on screen, so tab switches and resizes
// re-check (_foldCheck).
function foldLongNotes() {
  document.querySelectorAll("p.sub").forEach((p) => {
    if (p.dataset.fold || (p.textContent || "").trim().length < 120) return;
    p.dataset.fold = "1";
    // The note shares a flex row with its controls on most cards, so the note
    // and its toggle move into one wrapper that takes the note's own width.
    const wrap = document.createElement("div"), cs = getComputedStyle(p);
    wrap.className = "foldwrap";
    wrap.style.maxWidth = cs.maxWidth;
    wrap.style.margin = `${cs.marginTop} ${cs.marginRight} ${cs.marginBottom} ${cs.marginLeft}`;
    p.style.maxWidth = "none";
    p.style.margin = "0";
    p.before(wrap);
    wrap.appendChild(p);
    p.classList.add("folded");
    const b = document.createElement("button");
    b.type = "button"; b.className = "foldbtn"; b.textContent = "more ▾";
    b.setAttribute("aria-expanded", "false");
    b.addEventListener("click", () => {
      const open = !p.classList.toggle("folded");
      b.textContent = open ? "less ▴" : "more ▾";
      b.setAttribute("aria-expanded", String(open));
    });
    wrap.appendChild(b);
  });
  _foldCheck();
  let t = null;
  window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(_foldCheck, 150); });
  document.querySelectorAll("button.tab, button.subtab").forEach((btn) =>
    btn.addEventListener("click", () => setTimeout(_foldCheck, 0)));
}
function _foldCheck() {
  document.querySelectorAll(".foldwrap").forEach((w) => {
    const p = w.firstElementChild, b = w.lastElementChild;
    if (!p || !b || !p.classList.contains("folded") || !p.offsetParent) return;
    b.hidden = p.scrollHeight <= p.clientHeight + 1;
  });
}

// ---- Best Bets: every net-of-fee edge across all models, one screen --------
const _SRC_LABEL = { mlb: "⚾ MLB slate", mlb_futures: "⚾ MLB futures", nba: "🏀 NBA",
                     nhl: "🏒 NHL", cfb_futures: "🎓 College futures", ufc: "🥊 UFC",
                     golf: "⛳ Golf", tennis: "🎾 Tennis", arbitrage: "🔒 Arbitrage" };
async function loadBestBets() {
  const box = $("bbetsResults"), src = $("bbetsSources");
  box.innerHTML = `<div class="empty">Hunting edges across every model… (the MLB slate sim is the slow part - ~30s cold)</div>`;
  src.innerHTML = "";
  try {
    const d = await (await fetch("/api/bestbets")).json();
    if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    // Source status chips: which models contributed, which failed/are warming.
    // A source switched off on purpose (MLB's sims, paused for the off-season)
    // reads "paused" in the quiet colour: drawn as a failure it was a warning
    // chip on every scan all winter.
    src.innerHTML = Object.entries(d.sources || {}).map(([k, s]) => {
      const paused = !s.ok && /paused/i.test(s.error || "");
      return `<span class="leanchip${s.ok || paused ? "" : " warn"}" title="${escapeHtml(s.ok ? "" : (s.error || "unavailable"))}">${_SRC_LABEL[k] || k}: ${s.ok ? `<b>${s.rows}</b>` : paused ? "paused" : "✗"}</span>`;
    }).join(" ");
    if (!d.rows || !d.rows.length) {
      box.innerHTML = `<div class="empty">No positive net-of-fee edges right now - that's an honest answer, not a bug. Markets tighten close to game time; check back when slates/cards post.</div>`;
      return;
    }
    const head = `<div class="edgerow edgehead">
      <span class="ecol-edge">Net</span><span class="ecol-pick">Bet</span>
      <span class="ecol-num">Our %</span><span class="ecol-num">Ask</span>
      <span class="ecol-num">Pays</span><span class="ecol-conf">Trust</span></div>`;
    const body = d.rows.map((r) => {
      const stake = stakeText(r.our_pct / 100, r.cents) || "";
      const note = r.note ? `<span class="emu">⚠ ${r.note}</span>` : "";
      return `<div class="edgerow">
        <span class="ecol-edge ev pos">+${r.net_edge}<span class="enet">gross +${r.edge}</span></span>
        <span class="ecol-pick"><span class="legtag">${r.sport}</span> <b>${r.pick}</b><span class="emu">${r.kind} · ${r.matchup}</span>${note}${stake ? `<span class="emu">${stake}</span>` : ""}</span>
        <span class="ecol-num">${r.our_pct}%</span>
        <span class="ecol-num">${r.cents}¢</span>
        <span class="ecol-num">${r.payout_x ? r.payout_x + "×" : "-"}</span>
        <span class="ecol-conf conf-${r.trust}">${CONF_LABEL[r.trust] || r.trust}</span>
      </div>`;
    }).join("");
    box.innerHTML = head + body +
      `<div class="small" style="margin-top:10px;color:var(--muted)">${d.rows.length} bets from ${d.n_candidates} candidates · net = our % − ask − Kalshi taker fee · capped 3 per matchup so one opinion can't flood the board. <b>Trust</b>: soft rows are usually our model's bias, not the market's mistake.</div>` +
      `<details style="margin-top:10px" ontoggle="if(this.open)loadSharp()"><summary class="small" style="cursor:pointer">📏 <b>Where we're actually sharp</b> - each model's measured record vs the price, not today's claimed edges</summary><div id="sharpBox" class="small" style="margin-top:6px">loading…</div></details>`;
  } catch (e) {
    box.innerHTML = `<div class="empty">Best Bets scan failed - try Rescan.</div>`;
  }
}

// The app has always KNOWN where its models beat the price -- fitted blend
// weights, graded vs-market loglosses, and now closing-line drift -- but that
// intelligence lived in module internals while bets got picked by feel. One
// table: bet MORE where the record says the model is ahead of the close, and
// read big claimed edges in weak rows as model error.
let _sharpLoaded = false;
async function loadSharp() {
  if (_sharpLoaded) return;
  _sharpLoaded = true;
  const el = $("sharpBox");
  try {
    const d = await (await fetch("/api/sharp")).json();
    if (d.error) { el.innerHTML = d.error; _sharpLoaded = false; return; }
    const tr = (d.trust || {}).weights || {};
    const rows = Object.entries(d.models || {}).map(([m, r]) => {
      const vm = r.vs_market || {};
      const cl = r.close || {};
      const w = tr[m] ? `${Math.round((tr[m].effective_weight || 0) * 100)}%` : "-";
      // a registered read's bucket shows its counts only (predlog.SEALED); a bucket whose meaning changed says how
      const beat = r.sealed ? `<span title="${escapeHtml(r.sealed)}">sealed until its registered read</span>`
        : vm.ready ? (vm.beats_market ? `<b class="ev pos">beats close</b> (+${vm.edge})`
                                      : `<span class="ev neg">loses to close</span> (${vm.edge})`) : `${vm.n ?? 0} graded`;
      const drift = r.sealed ? "-" : cl.ready ? `${cl.toward_pct}% toward us · ${cl.avg_capture_c >= 0 ? "+" : ""}${cl.avg_capture_c}¢/pick` : `accruing (${cl.n ?? 0})`;
      const note = r.note ? ` <span class="small" style="color:var(--muted)" title="${escapeHtml(r.note)}">ⓘ</span>` : "";
      return `<div class="edgerow"><span class="ecol-pick"><b>${m}</b>${note}</span>
        <span class="ecol-num" title="how much of the blend the model has EARNED on measured results">${w}</span>
        <span class="ecol-pick">${beat}</span>
        <span class="ecol-pick" title="does the closing line move toward our number? Accrues per event - the fastest honest verdict">${drift}</span>
        <span class="ecol-num">${r.graded ?? 0}g</span></div>`;
    }).join("");
    el.innerHTML = rows
      ? `<div class="edgerow edgehead"><span class="ecol-pick">Model</span><span class="ecol-num">Weight</span><span class="ecol-pick">Graded vs close</span><span class="ecol-pick">Line drift</span><span class="ecol-num">n</span></div>` + rows
        + `<div style="margin-top:6px;color:var(--muted)">Reading it: <b>weight</b> = the say the model has earned against the market (measured, not vibes). <b>Line drift</b> = whether the CLOSING price keeps moving toward our number - it accrues in days, so it's the early tell. Bet where these are green, and treat big edges from red rows as our error.</div>`
      : "Nothing measured yet - predictions accrue as boards run.";
  } catch (e) {
    el.innerHTML = "failed to load - reopen to retry";
    _sharpLoaded = false;
  }
}

// Baseball hub: Slate & combos / Edges / Hits as sub-views (formerly separate tabs).
function initBaseballTab() {
  if (!$("bbGames").dataset.loaded) { $("bbGames").dataset.loaded = "1"; loadBaseball(); }
}
function setupBaseballSubtabs() {
  document.querySelectorAll("#tab-baseball .subtab[data-bbsub]").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#tab-baseball .subtab[data-bbsub]").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      const s = b.dataset.bbsub;
      document.querySelector("#tab-baseball .bb-slate").classList.toggle("hidden", s !== "slate");
      document.querySelector("#tab-baseball .bb-edges").classList.toggle("hidden", s !== "edges");
      document.querySelector("#tab-baseball .bb-hits").classList.toggle("hidden", s !== "hits");
      if (s === "edges" && !$("edgeDate").dataset.loaded) { $("edgeDate").dataset.loaded = "1"; initEdges(); }
      if (s === "hits" && !$("hitsResults").dataset.loaded) { $("hitsResults").dataset.loaded = "1"; initHits(); }
    });
  });
  // Combo maker mode: Kalshi combos vs DraftKings Pick 6.
  document.querySelectorAll("#comboMode .subtab").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#comboMode .subtab").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      const p6 = b.dataset.cmode === "pick6";
      $("bbCombos").classList.toggle("hidden", p6);
      $("comboKalshiSub").classList.toggle("hidden", p6);
      $("bbPick6").classList.toggle("hidden", !p6);
      $("comboPick6Sub").classList.toggle("hidden", !p6);
      if (p6 && !$("bbPick6").dataset.loaded) { $("bbPick6").dataset.loaded = "1"; loadPick6(); }
    });
  });
}

// ---- DraftKings Pick 6 builder -------------------------------------------
// Pick 6 browser: pick a game -> every player's simulated averages + the More%
// at every line -> click lines to build a slip. Joint odds come from the server
// (masks ANDed on the shared sim), since same-game legs are correlated.
let _p6b = { games: [], pk: null, players: [], payouts: {}, slip: [] };
async function loadPick6(pk) {
  pk = pk || _p6b.pk;
  const box = $("bbPick6");
  const date = $("bbDate").value;
  if (!_p6b.games.length) box.innerHTML = `<div class="empty">Simulating the game (4000 runs)…</div>`;
  try {
    const d = await (await fetch(`/api/baseball/pick6/sheet?date=${date}${pk ? `&pk=${pk}` : ""}`)).json();
    if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    const keepSlip = (_p6b.pk === d.pk) ? _p6b.slip : [];   // slip is per-game
    _p6b = { ...d, slip: keepSlip };
    renderP6Browser();
    p6Eval();
  } catch (e) { box.innerHTML = `<div class="empty">Pick 6 unavailable.</div>`; }
}
function p6on(player, t, n, side) {
  return _p6b.slip.some((l) => l.player === player && l.t === t && l.n === n && l.side === side);
}
function renderP6Browser() {
  const box = $("bbPick6");
  const opts = _p6b.games.map((g) =>
    `<option value="${g.pk}"${g.pk === _p6b.pk ? " selected" : ""}>${g.matchup}${g.live ? " · LIVE" : ""}</option>`).join("");
  const rows = (_p6b.players || []).map((pl, pi) => {
    const stats = pl.stats.map((st, si) => {
      const chips = st.lines.map((ln, li) => {
        let h = `<button class="p6chip${p6on(pl.player, st.t, ln.n, "More") ? " on" : ""}" onclick="p6add(${pi},${si},${li},'More')">${ln.line}+ <b>${ln.more_pct}%</b></button>`;
        if (st.t === "ks")   // DK offers a Less side on pitcher Ks only
          h += `<button class="p6chip lessc${p6on(pl.player, st.t, ln.n, "Less") ? " on" : ""}" onclick="p6add(${pi},${si},${li},'Less')">&lt;${ln.line} <b>${Math.round((100 - ln.more_pct) * 10) / 10}%</b></button>`;
        return h;
      }).join("");
      return `<div class="p6statline"><span class="p6statlbl">${st.label} <b>${st.avg != null ? st.avg : "-"}</b><span class="small" style="color:var(--faint)"> avg</span></span><span class="p6chips">${chips}</span></div>`;
    }).join("");
    return `<div class="p6prow"><div class="p6pname">${pl.kind === "P" ? "🧢 " : ""}${pl.player}</div>${stats}</div>`;
  }).join("");
  box.innerHTML = `
    <div class="scan-controls" style="margin-bottom:8px">
      <select id="p6game" onchange="loadPick6(parseInt(this.value,10))">${opts}</select>
      <span class="small" style="color:var(--muted)">${nf(_p6b.n_sims)} sims · avg = what the sim expects · click a line to add it to your slip</span>
    </div>
    <div id="p6slip" class="p6tally"></div>
    <div class="p6sheet">${rows || `<div class="empty">No simmable players yet - batter props post with lineups (a few hours pre-game).</div>`}</div>`;
  renderP6Slip();
}
function p6add(pi, si, li, side) {
  const pl = _p6b.players[pi], st = pl.stats[si], ln = st.lines[li];
  const prob = side === "More" ? ln.more_pct : Math.round((100 - ln.more_pct) * 10) / 10;
  const leg = { player: pl.player, t: st.t, label: st.label, n: ln.n, line: ln.line, side, prob };
  const i = _p6b.slip.findIndex((l) => l.player === pl.player && l.t === st.t);
  if (i >= 0 && _p6b.slip[i].n === ln.n && _p6b.slip[i].side === side) _p6b.slip.splice(i, 1);  // toggle off
  else if (i >= 0) _p6b.slip[i] = leg;              // same player+stat -> switch the line
  else if (_p6b.slip.length < 6) _p6b.slip.push(leg);
  else return;                                      // 6-leg cap (DK Pick 6)
  renderP6Browser();
  p6Eval();
}
function p6rm(i) { _p6b.slip.splice(i, 1); renderP6Browser(); p6Eval(); }
function renderP6Slip(ev) {
  const t = $("p6slip");
  if (!t) return;
  const n = _p6b.slip.length;
  if (!n) {
    t.innerHTML = `<span class="small">🎯 <b>Your slip</b> - click lines below (2–6 picks, all must hit). The % on each chip is the sim's chance at that exact line; DK's posted line governs.</span>`;
    return;
  }
  const legs = _p6b.slip.map((l, i) =>
    `<span class="p6slipleg"><span class="p6side ${l.side === "More" ? "more" : "less"}">${l.side} ${l.line}</span> ${l.player} <span class="p6stat">${l.label}</span> <b>${l.prob}%</b><button class="p6x" onclick="p6rm(${i})" title="remove">×</button></span>`).join("");
  let tally;
  if (n >= 2) {
    const pay = _p6b.payouts[String(n)];
    if (ev && ev.joint_pct != null) {
      const evPct = pay ? Math.round((ev.joint_pct / 100 * pay - 1) * 100) : null;
      tally = ` · joint <b>${ev.joint_pct}%</b> <span class="small" style="color:var(--muted)" title="what independent multiplication would claim - same-game legs are correlated, the joint number is the real one">(indep ${ev.indep_pct}%)</span>${pay ? ` · pays <b>${pay}×</b> · EV <b class="${evPct >= 0 ? "ev pos" : "ev neg"}">${evPct >= 0 ? "+" : ""}${evPct}%</b>` : ""}`;
    } else tally = ` · <span class="small" style="color:var(--muted)">computing correlated joint odds…</span>`;
  } else tally = ` · <span class="small">add ${2 - n} more for a payable slip</span>`;
  t.innerHTML = `<b>${n}-pick</b>${tally}<div class="p6sliplegs">${legs}</div>`;
}
async function p6Eval() {
  renderP6Slip();
  if (_p6b.slip.length < 2) return;
  try {
    const body = { date: $("bbDate").value, pk: _p6b.pk,
                   legs: _p6b.slip.map((l) => ({ t: l.t, player: l.player, n: l.n, side: l.side })) };
    const d = await (await fetch("/api/baseball/pick6/eval", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
    renderP6Slip(d.error ? null : d);
  } catch (e) { /* leave the independent view */ }
}
function abbrMatch(mu) {
  if (!mu) return "";
  if (mu.includes(" @ ")) return mu.split(" @ ").map((t) => t.split(" ").pop()).join("@");
  return mu;
}

// ---- Preset wall of wins ---------------------------------------------------
// The old Predicted Hits board lived here; the tab now shows each locked
// recipe's BIGGEST graded win ever, one column per recipe, empty until it
// cashes. Same data spine as the preset tabs (/api/baseball/presets).
function initHits() {
  loadHits();
}

async function loadHits() {
  const box = $("hitsResults");
  if (!box) return;
  box.innerHTML = `<div class="empty">Loading the wall…</div>`;
  try {
    const d = await _fetchPresets();
    const wins = d.best_wins || {};
    const recs = d.records || {};
    const bestId = (d.best || {}).id;
    const cols = _WALL_COLS.map(([pid, lbl]) => {
      const w = wins[pid];
      const r = recs[pid];
      const crowned = pid === bestId;
      const recTxt = r && r.graded
        ? `<div class="small" style="color:var(--muted)">${r.won}-${r.graded - r.won} all time</div>` : "";
      const body = w
        ? `<div class="small"><b class="ev pos">WON ${w.payout_x ? w.payout_x + "×" : ""}</b> · claimed ${w.prob_pct}% · ${w.date || ""}</div>
           <ul style="margin:4px 0;padding-left:16px">${(w.legs || []).map((l) =>
             typeof l === "string"
               ? `<li class="small">✅ ${l}</li>`
               : `<li class="small">✅ <span class="legtag" style="${l.side === "no" ? "color:var(--no);border-color:var(--no)" : "color:var(--yes);border-color:var(--yes)"}">${(l.side || "yes").toUpperCase()}</span> <b>${l.pick}</b> <span style="color:var(--muted)">${l.matchup || ""}${l.cents != null ? " · " + l.cents + "¢" : ""}</span></li>`).join("")}
           </ul>`
        : `<div class="empty" style="padding:12px 4px">No win yet - the recipe runs every day; its first cash lands here on its own.</div>`;
      return `<div class="combo" style="flex:1 1 230px;min-width:210px${crowned ? ";box-shadow:0 0 0 1px var(--yes)" : ""}">
        <div><b>${lbl}</b>${crowned ? ` <span class="small" title="the server scores every recipe's CURRENT slip - fee-aware EV adjusted by its own graded record - and crowns the day's best">👑 today's best bet</span>` : ""}</div>${recTxt}${body}</div>`;
    }).join("");
    box.innerHTML = `<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:flex-start">${cols}</div>
      <div class="small" style="margin-top:8px;color:var(--muted)">A slip only hangs here once EVERY leg settled the bought way on Kalshi - the payout shown is what it actually paid, fees in. Ties go to the bigger payout.</div>`;
  } catch (e) {
    box.innerHTML = `<div class="empty">Couldn't load the wall.</div>`;
  }
}


// ---- Edge Finder ----------------------------------------------------------
let _edgeData = null;

function initEdges() {
  const sel = $("edgeDate");
  if (!sel) return;
  let opts = "";
  for (let i = 0; i < 4; i++) {
    const iso = todayET(i);   // ET, not UTC - see todayET()
    opts += `<option value="${iso}">${i === 0 ? "Today" : i === 1 ? "Tomorrow" : iso}</option>`;
  }
  sel.innerHTML = opts;
  $("edgeMin").onchange = renderEdges;
  $("edgeSide").onchange = renderEdges;
  loadEdges();
}

async function loadEdges() {
  const box = $("edgeResults");
  const date = $("edgeDate").value;
  if ($("edgeTypeChips")) $("edgeTypeChips").innerHTML = "Prop types <span style='color:var(--muted)'>(none = all, then re-scan)</span>: " + mlbTypeChipsHTML();
  box.innerHTML = `<div class="empty">Scanning every priced leg across the slate… (simulating each game, a few seconds)</div>`;
  $("edgeSummary").innerHTML = "";
  try {
    const d = await (await fetch(`/api/baseball/edges?date=${date}&min_edge=4${mlbTypesParam()}`)).json();
    if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    _edgeData = d;
    renderEdges();
  } catch (e) {
    box.innerHTML = `<div class="empty">Scan failed: ${e}</div>`;
  }
}

const CONF_LABEL = { high: "trusted", med: "medium", low: "soft" };

function renderEdges() {
  const d = _edgeData;
  if (!d) return;
  const box = $("edgeResults");
  if (!d.edges || !d.edges.length) {
    box.innerHTML = `<div class="empty">No legs priced yet - Kalshi posts most props/totals closer to game time. Try again nearer first pitch.</div>`;
    return;
  }
  // Per-market lean banner: flags systematic model bias vs one-off edges.
  const leaned = Object.entries(d.summary).filter(([, s]) => s.lean);
  const chips = Object.entries(d.summary)
    .sort((a, b) => b[1].count - a[1].count)
    .map(([t, s]) => `<span class="leanchip${s.lean ? " warn" : ""}">${t}: <b>${s.pos}↑</b>/<b>${s.neg}↓</b> avg ${s.avg_edge >= 0 ? "+" : ""}${s.avg_edge}${s.lean ? " ⚠" : ""}</span>`)
    .join("");
  let banner = `<div class="leanrow">${chips}</div>`;
  if (leaned.length) {
    banner += `<div class="leanwarn">⚠ ${leaned.map(([t]) => t).join(", ")} lean almost entirely one way across the slate - that's usually <b>our model</b> being systematically off on that market, not ${leaned.length > 1 ? "those" : "that"} being real edges. Treat with skepticism.</div>`;
  }
  $("edgeSummary").innerHTML = banner;

  const minEdge = parseFloat($("edgeMin").value);
  const side = $("edgeSide").value;
  let rows = d.edges.filter((r) => Math.abs(r.edge) >= minEdge);
  if (side === "pos") rows = rows.filter((r) => r.edge > 0);
  else if (side === "neg") rows = rows.filter((r) => r.edge < 0);
  // Rank by the edge you can actually trade (net of Kalshi's taker fee).
  rows.sort((a, b) => (b.net_edge ?? b.edge) - (a.net_edge ?? a.edge));
  if (!rows.length) { box.innerHTML = `<div class="empty">Nothing at that filter. Lower the min edge or change the side.</div>`; return; }

  const head = `<div class="edgerow edgehead">
    <span class="ecol-edge">Edge</span><span class="ecol-pick">Leg</span>
    <span class="ecol-num">Our %</span><span class="ecol-num">Kalshi</span>
    <span class="ecol-num">Pays</span><span class="ecol-conf">Trust</span></div>`;
  const body = rows.map((r) => {
    const cls = r.edge >= 0 ? "pos" : "neg";
    const model = (r.model_pct != null) ? ` <span class="emodel">model ${r.model_pct}%</span>` : "";
    const net = (r.net_edge != null)
      ? `<span class="enet" title="after Kalshi's ~${r.fee_cents}¢ taker fee">net ${r.net_edge >= 0 ? "+" : ""}${r.net_edge}</span>` : "";
    return `<div class="edgerow">
      <span class="ecol-edge ev ${cls}">${r.edge >= 0 ? "+" : ""}${r.edge}${net}</span>
      <span class="ecol-pick"><b>${r.pick}</b><span class="emu">${r.matchup}</span></span>
      <span class="ecol-num">${r.our_pct}%${model}</span>
      <span class="ecol-num">${r.market_cents}¢</span>
      <span class="ecol-num">${r.market_payout_x}×</span>
      <span class="ecol-conf conf-${r.confidence}">${CONF_LABEL[r.confidence] || r.confidence}</span>
    </div>`;
  }).join("");
  box.innerHTML = head + body +
    `<div class="small" style="margin-top:10px;color:var(--muted)">Showing ${rows.length} of ${d.n_priced} priced legs. <b>Edge</b> = our simulated chance − Kalshi's price; the small <b>net</b> figure subtracts Kalshi's ~1–2¢ taker fee (the edge you actually bank). <b>Trust</b> reflects how well-grounded the model is for that market (Ks/Total/ML strongest). Positive edge = we think YES is likelier than the market.</div>`;
}

// ---- Bet ledger -----------------------------------------------------------
function renderBet(b) {
  const x = `<button class="x" title="Delete" onclick="delBet(${b.id})">✕</button>`;
  if (b.status === "open") {
    return `<div class="market">
      <div class="top">
        <div>
          <div class="title">${escapeHtml(b.description || "(bet)")} ${b.side ? `· ${escapeHtml(b.side)}` : ""}</div>
          <div class="meta">${escapeHtml(b.kind)} · $${b.stake} @ ${b.price_cents != null ? b.price_cents + "¢" : "-"}</div>
        </div>${x}
      </div>
      <div class="scanbtns">
        <button class="track-mini primary-mini" onclick="settleBet(${b.id},'won')">Won</button>
        <button class="track-mini" onclick="settleBet(${b.id},'lost')">Lost</button>
        <button class="track-mini" onclick="settleBet(${b.id},'void')">Void</button>
      </div>
    </div>`;
  }
  const cls = b.status === "won" ? "ev pos" : b.status === "lost" ? "ev neg" : "";
  const pnl = b.pnl != null ? `${b.pnl >= 0 ? "+" : ""}$${b.pnl.toFixed(2)}` : "";
  return `<div class="market resolved">
    <div class="top">
      <div>
        <div class="title">${escapeHtml(b.description || "(bet)")} ${b.side ? `· ${escapeHtml(b.side)}` : ""}</div>
        <div class="meta">${escapeHtml(b.kind)} · $${b.stake} @ ${b.price_cents != null ? b.price_cents + "¢" : "-"}</div>
      </div>${x}
    </div>
    <div class="kv"><span>Result <b class="${cls}">${b.status.toUpperCase()}</b></span><span>P/L <b class="${cls}">${pnl}</b></span></div>
  </div>`;
}

async function loadLedger() {
  try {
    const d = await (await fetch("/api/bets")).json();
    const s = d.summary;
    $("ledgerSummary").innerHTML = s.settled
      ? `P/L <b class="${s.total_pnl >= 0 ? "ev pos" : "ev neg"}">${s.total_pnl >= 0 ? "+" : ""}$${s.total_pnl.toFixed(2)}</b> · ROI <b>${s.roi_pct}%</b> · ${s.wins}-${s.losses} (${s.win_pct}%)`
      : `<span>No settled bets yet</span>`;
    const open = d.bets.filter((b) => b.status === "open");
    const settled = d.bets.filter((b) => b.status !== "open");
    $("openBets").innerHTML = open.length ? open.map(renderBet).join("") : `<div class="empty">No open bets. Log one above.</div>`;
    $("settledBets").innerHTML = settled.length ? settled.map(renderBet).join("") : `<div class="empty">Nothing settled yet.</div>`;
  } catch (e) { /* retry next time */ }
}

window.settleBet = async (id, status) => {
  await fetch(`/api/bets/${id}/settle`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  loadLedger();
};
window.delBet = async (id) => {
  await fetch(`/api/bets/${id}`, { method: "DELETE" });
  loadLedger();
};
async function addBet() {
  const stake = parseFloat($("betStake").value);
  const msg = $("betMsg");
  if (!stake) { msg.textContent = "Enter a stake."; return; }
  const body = {
    kind: $("betKind").value,
    description: $("betDesc").value,
    side: $("betSide").value,
    stake,
    price_cents: $("betPrice").value || null,
  };
  await fetch("/api/bets", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  $("betDesc").value = ""; $("betSide").value = ""; $("betStake").value = ""; $("betPrice").value = "";
  msg.textContent = "Logged ✓"; setTimeout(() => (msg.textContent = ""), 1200);
  loadLedger();
}

// ---- Sports browser -------------------------------------------------------
function sfid(t) { return "sport_" + (t || "").replace(/[^a-z0-9]/gi, "_"); }
window.showSportLog = (t) => { const e = document.getElementById(sfid(t)); if (e) e.classList.toggle("hidden"); };
window.logSportBet = async (ticker, kind, desc, name, price) => {
  const f = sfid(ticker);
  const stake = parseFloat(document.getElementById(f + "_stake").value);
  if (isNaN(stake)) return;
  await fetch("/api/bets", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, description: desc, side: name, stake, price_cents: price }),
  });
  document.getElementById(f).classList.add("hidden");
  const btn = document.getElementById(f + "_btn");
  if (btn) btn.textContent = "logged ✓";
};

// Collapse an outcome list to the first 3 with a "See N more" toggle, but only
// when a SINGLE market has more than 3 outcomes (e.g. a 40-driver race winner).
let _moreSeq = 0;
function collapseRows(rows, label) {
  if (rows.length <= 3) return rows.join("");
  const id = "more" + (_moreSeq++);
  const extra = rows.length - 3;
  return rows.slice(0, 3).join("") +
    `<div id="${id}" class="hidden">${rows.slice(3).join("")}</div>` +
    `<button class="track-mini seemore" onclick="toggleMore('${id}',this,${extra},'${label || "more"}')">▾ See ${extra} ${label || "more"}</button>`;
}
window.toggleMore = (id, btn, n, label) => {
  const el = document.getElementById(id);
  if (!el) return;
  const hidden = el.classList.toggle("hidden");
  btn.innerHTML = hidden ? `▾ See ${n} ${label}` : "▴ Show less";
};

function renderSportEvent(e, sportKey) {
  const secs = e.close_time ? e.close_time - Math.floor(Date.now() / 1000) : 0;
  const vig = e.overround_pct;
  const vigCls = vig == null ? "" : vig <= 4 ? "ev pos" : vig >= 10 ? "ev neg" : "";
  const outRows = e.outcomes.map((o) => {
    const f = sfid(o.ticker);
    let modelStr = "";
    if (o.model_pct != null) {
      const ec = o.edge_cents;
      const ecls = ec > 0 ? "ev pos" : ec < 0 ? "ev neg" : "";
      modelStr = ` · model <b>${o.model_pct}%</b>${ec != null ? ` · edge <b class="${ecls}">${ec > 0 ? "+" : ""}${ec}¢</b>` : ""}`;
    }
    // F1: where he starts and what starting there historically costs — a deep
    // start means passing through the accidents (measured 2023-2025 DNF rates).
    if (o.start_pos != null) {
      modelStr += ` · <span title="starting position">P${o.start_pos}</span>`;
      if (o.dnf_pct != null) modelStr += ` · <span class="${o.dnf_pct >= 15 ? "ev neg" : ""}" title="historical DNF rate for this starting spot (2023-2025): the midfield/back crashes out at ~2.5x the front's rate">DNF ~${o.dnf_pct}%</span>`;
    }
    // Spread chip: flags a wide/untradeable quote behind the "fair %".
    const sp = o.spread;
    const spStr = (sp != null)
      ? ` · <span class="${sp >= 10 ? "ev neg" : ""}" title="bid-ask spread">spread ${sp}¢</span>`
      : ` · <span class="ev neg" title="no two-sided quote">no bid</span>`;
    return `<div class="sportout">
      <div class="left">
        <span class="oname">${o.name}</span>
        <span class="small">Kalshi <b>${o.yes_ask != null ? o.yes_ask + "¢" : "-"}</b> · no-vig fair <b>${o.fair_pct != null ? o.fair_pct + "%" : "-"}</b>${spStr}${modelStr}</span>
      </div>
      <button class="track-mini" id="${f}_btn" onclick="showSportLog('${o.ticker}')">Log</button>
      <div class="buyform hidden" id="${f}">
        $<input id="${f}_stake" type="number" step="any" min="0" placeholder="stake" style="width:70px"/>
        <button class="track-mini primary-mini" onclick='logSportBet(${JSON.stringify(o.ticker)},${JSON.stringify(sportKey)},${JSON.stringify(e.title)},${JSON.stringify(o.name)},${o.yes_ask})'>Save</button>
      </div>
    </div>`;
  });
  const outs = collapseRows(outRows, "more");
  // Liquidity gate: in thin/untraded books the fair %, edge and "arbitrage" are
  // mirages off stale quotes, so warn and suppress the misleading callouts.
  const thin = e.liquidity === "thin" || e.liquidity === "none";
  const liqWarn = thin
    ? `<div class="note" style="border:1px solid var(--no);color:var(--no)">⚠ ${e.liquidity === "none" ? "Untraded / one-sided book" : "Thin market"} (${e.volume || 0} contracts) - the no-vig fair %, edges and any "arbitrage" here come off stale, wide quotes and aren't reliably tradeable.</div>`
    : "";
  // Forward arbitrage: only when EVERY outcome has an ask (the server sets
  // arbitrage_pct only then), the book trades, and the edge survives the sum
  // of the per-leg taker fees with half a cent of room.
  const arbNet = (e.arbitrage_pct != null && e.arb_fee_est != null) ? e.arbitrage_pct - e.arb_fee_est : null;
  const arb = (arbNet != null && e.liquidity === "ok" && arbNet > 0.5)
    ? `<div class="note dip" style="border-color:var(--yes);color:var(--yes)">💸 Arbitrage: every outcome has an ask and they sum to ${(100 - e.arbitrage_pct).toFixed(1)}¢ - buying every outcome nets ~${arbNet.toFixed(1)}¢ per set after ~${e.arb_fee_est}¢ of taker fees, if every leg fills.</div>`
    : "";
  // Reverse arbitrage: the bids sum over 100¢, so buying NO on EVERY outcome
  // locks in the excess (exactly one outcome wins; the other NOs all pay).
  // Only shown when it survives the taker fees.
  const noArb = (e.no_arbitrage_pct && !thin
                 && e.no_arbitrage_pct > (e.no_arb_fee_est || 0) + 0.5)
    ? `<div class="note dip" style="border-color:var(--yes);color:var(--yes)">💸 Reverse arbitrage: the bids sum to ${(100 + e.no_arbitrage_pct).toFixed(1)}¢ - buying <b>NO on every outcome</b> locks in ~${(e.no_arbitrage_pct - (e.no_arb_fee_est || 0)).toFixed(1)}¢ per set after ~${e.no_arb_fee_est}¢ fees.</div>`
    : "";
  // 24h drift on the favorite: where the market has been GOING. Confirmation
  // when it moved toward the pick, a caution when it's fading.
  let drift = "";
  const pm = e.pick_move;
  if (pm && Math.abs(pm.move) >= 3 && e.outcomes && e.outcomes[0]) {
    const dir = pm.move > 0 ? "toward" : "away from";
    const cls = pm.move > 0 ? "ev pos" : "ev neg";
    drift = `<div class="small" style="margin:2px 0"><span class="${cls}" title="mid-price drift over the last 24h of two-sided quotes (${pm.n} hourly closes)">${pm.move > 0 ? "📈" : "📉"} Market moved <b>${pm.move > 0 ? "+" : ""}${pm.move}¢</b> ${dir} <b>${e.outcomes[0].name}</b> in 24h (${pm.from}→${pm.to}¢)</span></div>`;
  }
  // Maker suggestion: on a wide spread, posting inside it beats paying the ask
  // AND skips the taker fee - the price of patience is fill risk.
  let maker = "";
  const topo = e.outcomes && e.outcomes[0];
  if (!thin && topo && topo.spread != null && topo.spread >= 4
      && topo.yes_bid != null && topo.yes_ask != null) {
    maker = `<div class="small" style="margin:2px 0;color:var(--muted)">💡 Wide spread on the favorite (${topo.spread}¢): posting a resting bid at <b>${topo.yes_bid + 1}¢</b> instead of taking ${topo.yes_ask}¢ saves <b>${(topo.yes_ask - topo.yes_bid - 1).toFixed(0)}¢ + the taker fee</b> if it fills - the cost is it may not.</div>`;
  }
  // Racing: the model edge pick beats the market-favorite lean when present.
  const mp = e.model_pick
    ? `<div class="note" style="border:1px solid var(--yes);color:var(--yes)">🏁 Model edge pick: <b>${e.model_pick.name}</b> @ ${e.model_pick.yes_ask}¢ - model <b>${e.model_pick.model_pct}%</b> vs market, <b>+${e.model_pick.edge_cents}¢ edge</b></div>`
    : "";
  const pick = (e.pick && !thin)
    ? `<div class="note" style="border:1px solid var(--accent);color:var(--accent)">✅ Buy this one: <b>${e.pick.name}</b> @ ${e.pick.yes_ask}¢ · <b>${e.pick.fair_pct}%</b> confidence (market favorite)</div>`
    : "";
  return `<div class="bbgame">
    <div class="top">
      <div class="matchup">${e.title}</div>
      <div class="small" style="text-align:right">closes ${fmtCountdown(secs)}<br>${vig != null ? `vig <b class="${vigCls}">${vig}%</b>` : ""}</div>
    </div>
    ${liqWarn}
    ${mp}
    ${pick}
    ${drift}
    ${arb}
    ${noArb}
    ${maker}
    <div class="sportouts">${outs}</div>
  </div>`;
}

// ---- Sports tab: Live Now / Featured / All Sports sub-views ----------------
let _sportsSubInit = false, _liveLoaded = false, _featLoaded = false;
function initSportsTab() {
  if (!_sportsSubInit) {
    document.querySelectorAll("#tab-sports .subtab").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll("#tab-sports .subtab").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        const s = b.dataset.sub;
        document.querySelector("#tab-sports .sub-live").classList.toggle("hidden", s !== "live");
        document.querySelector("#tab-sports .sub-featured").classList.toggle("hidden", s !== "featured");
        document.querySelector("#tab-sports .sub-all").classList.toggle("hidden", s !== "all");
        if (s === "live" && !_liveLoaded) { _liveLoaded = true; loadLive(); }
        if (s === "featured" && !_featLoaded) { _featLoaded = true; loadFeatured(); }
        if (s === "all" && !$("sportResults").dataset.loaded) { $("sportResults").dataset.loaded = "1"; loadSports(); }
      });
    });
    _sportsSubInit = true;
  }
  if (!_liveLoaded) { _liveLoaded = true; loadLive(); }   // default sub-view
}

async function loadLive() {
  const box = $("liveResults");
  box.innerHTML = `<div class="empty">Scanning live games across every sport…</div>`;
  try {
    const d = await (await fetch("/api/sports/live")).json();
    if (!d.games || !d.games.length) {
      box.innerHTML = `<div class="empty">No tracked games are live right now. Any MLB, NHL, NBA, NFL, college football, or soccer game we track appears here the moment it tips off, with the live score and game clock.</div>`;
      return;
    }
    const conf = d.games.filter((g) => g.confirmed);
    const inf = d.games.filter((g) => !g.confirmed);
    _liveNavs = d.games.map((g) => g.nav || null);
    const navi = (g) => { const i = d.games.indexOf(g); return _liveNavs[i] ? ` golive" data-navi="${i}` : ""; };
    let h = "";
    if (conf.length) {
      h += `<div class="teamhdr">🔴 Confirmed live</div>`;
      h += conf.map((g) => `<div class="liverow${navi(g)}"><b>${g.sport}</b> ${g.title}
        <span class="livescore">${g.score || ""}</span> <span class="small">${g.detail || ""}</span>${_liveNavs[d.games.indexOf(g)] ? '<span class="small" style="color:var(--muted)"> · tap to open ➜</span>' : ""}</div>`).join("");
    }
    if (inf.length) {
      h += `<div class="teamhdr" style="margin-top:12px">⏳ Likely in-play <span class="small">(inferred from Kalshi market timing - approximate)</span></div>`;
      h += inf.map((g) => `<div class="liverow"><b>${g.sport}</b> ${g.title}
        <span class="small">${g.detail || ""}</span>${g.fav ? ` · lean <b>${g.fav.name}</b> ${g.fav.fair}%` : ""}</div>`).join("");
    }
    box.innerHTML = h;
    box.querySelectorAll("[data-navi]").forEach((el) =>
      el.addEventListener("click", () => liveNavGo(_liveNavs[+el.dataset.navi])));
  } catch (e) {
    box.innerHTML = `<div class="empty">Couldn't load live games.</div>`;
  }
}

// ---- Fanfare: a few seconds of emojis when the owner's teams finish -------
// Angels + Steelers. Fires exactly ONCE per final, on the first open after
// the score drops (localStorage remembers celebrated game ids). Both won on
// the same day = extra crazy; split result = each half of the screen gets its
// verdict with the team named; both lost = a mega rain of sadness. The whole
// show lasts a few seconds and cleans itself up.
const _HAPPY = ["🎉", "🎊", "🥳", "🏆", "🙌", "⚡", "🔥", "💛", "❤️", "🎆"];
const _SAD = ["😢", "😭", "💔", "👎", "🥀", "😞", "🫠", "📉"];
let _fanfareLast = 0;

function _fanSpawn(emojis, count, xMinPct, xMaxPct, sad) {
  for (let i = 0; i < count; i++) {
    setTimeout(() => {
      const el = document.createElement("span");
      el.className = "fanfare-emoji";
      el.textContent = emojis[Math.floor(Math.random() * emojis.length)];
      const fromLeft = Math.random() < 0.5;
      const x = (xMinPct + Math.random() * (xMaxPct - xMinPct));
      el.style.setProperty("--x0", (fromLeft ? -6 : 106) + "vw");
      el.style.setProperty("--y0", (10 + Math.random() * 70) + "vh");
      el.style.setProperty("--dx", `calc(${x}vw - ${fromLeft ? -6 : 106}vw)`);
      // happy floats UP as it crosses; sad sinks DOWN.
      el.style.setProperty("--dy", (sad ? 25 + Math.random() * 40 : -(20 + Math.random() * 45)) + "vh");
      el.style.setProperty("--rot", (Math.random() * 540 - 270) + "deg");
      el.style.setProperty("--dur", (2.2 + Math.random() * 1.8) + "s");
      document.body.appendChild(el);
      setTimeout(() => el.remove(), 4500);
    }, Math.random() * 1500);
  }
}

function _fanLabel(text, xPct, cls) {
  const el = document.createElement("div");
  el.className = "fanfare-label " + cls;
  el.textContent = text;
  el.style.left = xPct + "%";
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 5200);
}

function runFanfare(shows) {
  if (shows.length === 2 && shows[0].won && shows[1].won) {
    _fanSpawn(_HAPPY, 140, 0, 100, false);              // both won: go nuts
    _fanLabel(`🥳 ${shows[0].label} AND ${shows[1].label} BOTH WON!`, 50, "happy");
  } else if (shows.length === 2 && !shows[0].won && !shows[1].won) {
    _fanSpawn(_SAD, 120, 0, 100, true);                 // both lost: mega sad
    _fanLabel(`😭 ${shows[0].label} AND ${shows[1].label} BOTH LOST`, 50, "sad");
  } else if (shows.length === 2) {
    const w = shows.find((s) => s.won), l = shows.find((s) => !s.won);
    _fanSpawn(_HAPPY, 55, 0, 48, false);                // winners' half...
    _fanSpawn(_SAD, 55, 52, 100, true);                 // ...losers' half
    _fanLabel(`😇 ${w.label} WON ${w.score}`, 25, "happy");
    _fanLabel(`😭 ${l.label} LOST ${l.score}`, 75, "sad");
  } else {
    const s = shows[0];
    _fanSpawn(s.won ? _HAPPY : _SAD, 70, 0, 100, !s.won);
    _fanLabel(s.won ? `🎉 ${s.label} WON ${s.score}!` : `💔 ${s.label} LOST ${s.score}`,
              50, s.won ? "happy" : "sad");
  }
}

async function checkFanfare() {
  if (Date.now() - _fanfareLast < 5 * 60 * 1000) return;   // once per reopen, not per poll
  _fanfareLast = Date.now();
  try {
    const d = await (await fetch("/api/fanfare")).json();
    const shows = [];
    for (const [team, r] of Object.entries(d || {})) {
      if (!r || r.won == null || !r.id) continue;
      const key = `fanfare_${team}_${r.id}`;
      let seen = null;
      try { seen = localStorage.getItem(key); } catch (e) { return; }
      if (seen) continue;
      try {
        localStorage.setItem(key, String(Date.now()));
        // prune celebration keys older than a week
        for (const k of Object.keys(localStorage)) {
          if (k.startsWith("fanfare_") && Date.now() - (+localStorage.getItem(k) || 0) > 7 * 86400 * 1000)
            localStorage.removeItem(k);
        }
      } catch (e) {}
      shows.push(r);
    }
    if (shows.length) runFanfare(shows);
  } catch (e) {}
}

// The 🎯 floating button: one tap lands on a combo maker from anywhere. If
// the tab you're reading has its own maker (baseball, NFL, combos...), scroll
// to that one; otherwise switch to the baseball board and wait for its maker
// to render (it may still be loading) before scrolling.
function jumpToComboMaker() {
  const visible = document.querySelector("main > .page:not(.hidden) .view:not(.hidden) .combomaker");
  if (visible) { visible.scrollIntoView({ behavior: "smooth", block: "start" }); return; }
  // the page's own maker when it has a Combos view (NFL, UFC), else the cross-sport one
  if (_page && _pageViews(_page).includes("combos")) showPage(_page, "combos", { push: true });
  else showPage("combine", null, { push: true });
}

let _liveNavs = [];
// Jump from a live row to its game: switch to the right tab, wait for that
// board to render, then scroll the matching card into view and flash it.
function liveNavGo(nav) {
  if (!nav) return;
  const page = _PAGE_ALIAS[nav.tab] || nav.tab;
  if (!$("tab-" + page)) return;
  showPage(page, _pageViews(page)[0] || null, { push: true });
  if (nav.tab === "tennis") {
    const s = $("tnSearch");
    if (s) { s.value = nav.q || ""; }
  }
  const t0 = Date.now();
  const find = () => {
    let el = null;
    if (nav.pk) el = document.querySelector(`.bbgame[data-pk="${nav.pk}"]`);
    else if (nav.tab === "tennis") {
      if (_tnData) renderTennis();
      el = document.querySelector("#tnResults .tn-match");
    } else if (nav.q) {
      const root = $("tab-" + page);
      const words = nav.q.toLowerCase().split("|");
      el = Array.from(root ? root.querySelectorAll("div") : []).find((x) =>
        x.offsetHeight > 0 && x.offsetHeight < 500 && x.children.length &&
        words.every((w) => (x.textContent || "").toLowerCase().includes(w)));
    }
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      el.classList.add("nav-flash");
      setTimeout(() => el.classList.remove("nav-flash"), 3000);
    } else if (Date.now() - t0 < 15000) {
      setTimeout(find, 700);      // board may still be loading - retry
    }
  };
  setTimeout(find, 450);
}

let _boardData = null, _featMarket = null, _featSport = "nfl";
let _deepTimer = null, _featGenTime = 0;   // generation time of the board on screen
const _featIntro = {
  mlb: `Our season Monte Carlo vs the market - division / playoff / pennant / World Series odds and win totals, vs Kalshi & Polymarket. Click "Run deep sim" for the pitch-by-pitch engine.`,
  f1: `Deep F1 season sim - every remaining weekend we simulate qualifying (the grid/pole), the race, and sprints, award points, and roll the season forward. Title odds, projected points, expected wins/poles/podiums + constructors.`,
  nfl: `NFL season Monte Carlo - every remaining game simulated 4,000 times off roster-aware team projections → Super Bowl / conference / division / playoff odds and win totals vs Kalshi's futures. Click a team for its Sleeper-projected player stat lines (real stats blend in as the season plays).`,
  nascar: `Deep NASCAR Cup sim - pace + points from this season's races, then the full playoff bracket (Round of 16 → 12 → 8 → Championship 4). The winner-take-all finale keeps title odds flat, as in real NASCAR.`,
  nba: `NBA season sim - every remaining game played through the real format: top six in, the 7-10 play-in, the bracket, the NBA's two-club and multi-club tiebreakers. Every Kalshi NBA season market: title, conference, division, playoffs, play-in, exact seeds, seed-or-better, best / worst record, win totals. The team level is Kalshi's own win-total ladder, so the edges are where its other markets disagree with it.`,
  nhl: `NHL season sim - every remaining game played through the real format: three per division plus two wildcards, the division bracket, points, regulation wins and the rest of the NHL's tiebreakers, overtime and shootouts. Each game at the board's own blend of the production model and the deep engine. Every Kalshi NHL season market: Cup, conference, division, playoffs, Presidents' Trophy, worst record.`,
};
function setFeatSport(s) {
  _featSport = s;
  document.querySelectorAll("#featCard .sportbtn").forEach((b) =>
    b.classList.toggle("active", b.dataset.fsport === s));
  const intro = $("featuredIntro"); if (intro) intro.innerHTML = _featIntro[s];
  loadFeatured();
}

let _featReq = 0;   // increments on every load; a stale fetch can't paint over a newer sport
async function loadFeatured(force) {
  const box = $("featuredResults");
  const sport = _featSport;                 // pin the sport this request is for
  const my = ++_featReq;                    // this request's token
  // `force` (Refresh button) appends a cache-buster so the browser re-fetches
  // from the server instead of serving a stale HTTP-cached response. The server
  // board itself is still its normal cached run (fast) - this fixes a wrong/
  // stale board on screen without kicking a slow recompute.
  const bust = force ? `_=${Date.now()}` : "";
  box.innerHTML = `<div class="empty">Simulating the season…</div>`;
  $("featuredSummary").innerHTML = "";
  // A stale render finished for a DIFFERENT sport (or a newer request superseded
  // this one) -> drop it on the floor instead of painting the wrong board.
  const stale = () => my !== _featReq || sport !== _featSport;
  try {
    if (sport === "mlb") {
      const d = await (await fetch("/api/baseball/futures" + (bust ? "?" + bust : ""))).json();
      if (stale()) return;
      if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
      _boardData = d; _featGenTime = _genTime(d.age_sec); renderFeatured(d);
    } else if (sport === "nfl") {
      const d = await (await fetch("/api/nfl/futures" + (bust ? "?" + bust : ""))).json();
      if (stale()) return;
      if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
      _boardData = d; _featGenTime = d.age_sec != null ? _genTime(d.age_sec) : 0; renderFeatured(d);
    } else if (sport === "nba" || sport === "nhl") {
      const d = await (await fetch(`/api/pro/season/${sport}` + (bust ? "?" + bust : ""))).json();
      if (stale()) return;
      if (d.error) { box.innerHTML = `<div class="empty">${escapeHtml(d.error)}</div>`; watchFeatured(); return; }
      _boardData = d; _featGenTime = d.age_sec != null ? _genTime(d.age_sec) : 0; renderFeatured(d);
    } else {
      const d = await (await fetch(`/api/racing/${sport}` + (bust ? "?" + bust : ""))).json();
      if (stale()) return;
      if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
      _featGenTime = _genTime(d.age_sec); renderRacing(d);
    }
    watchFeatured();   // drive the progress bar + auto-reload when a newer run lands
  } catch (e) {
    if (!stale()) box.innerHTML = `<div class="empty">Season sim failed.</div>`;
  }
}

function agoStr(sec) {
  if (sec == null) return "never";
  if (sec < 90) return "just now";
  if (sec < 5400) return `${Math.round(sec / 60)} min ago`;
  if (sec < 172800) return `${Math.round(sec / 3600)} h ago`;
  return `${Math.round(sec / 86400)} d ago`;
}
async function rerunSim(sport, after) {
  await fetch(`/api/sim/rerun?sport=${sport}`, { method: "POST" });
  const tick = async () => {
    const s = (await (await fetch("/api/sim/status")).json())[{ mlb: "mlb_deep", nba: "nba_season", nhl: "nhl_season" }[sport] || sport];
    if (s && s.running) { setTimeout(tick, 2500); return; }
    if (after) after();
  };
  setTimeout(tick, 2000);
}

let _raceData = null, _raceMarket = "drivers";
function renderRacing(d) {
  _raceData = d;
  const isF1 = d.sport === "f1";
  const fresh = `updated <b>${agoStr(d.age_sec)}</b> · reruns nightly (auto-updates here)`;
  $("featuredSummary").innerHTML =
    `<div class="small" style="margin-bottom:8px">Simulated <b>${d.n_sims.toLocaleString()}</b> seasons · <b>${d.races_left}</b> races left · ${isF1 ? "qualifying + race + sprints, with grid penalties / DNFs / time penalties" : "pace + the playoff bracket, with wrecks / incidents / penalties"}.
     <span style="color:var(--muted)">${fresh}</span>
     <button class="track-mini" style="margin-left:6px" onclick="rerunSim('${d.sport}', loadFeatured)">↻ rerun now</button></div>`;
  const races = d.races || [];
  // Validate the remembered market against this sport's data.
  if (_raceMarket === "constructors" && !isF1) _raceMarket = "drivers";
  if (/^(win|pole):/.test(_raceMarket) && !races[+_raceMarket.split(":")[1]]) _raceMarket = "drivers";
  let opts = `<optgroup label="Championship"><option value="drivers">Drivers' Championship</option>`;
  if (isF1) opts += `<option value="constructors">Constructors' Championship</option>`;
  opts += `</optgroup><optgroup label="Race winner">`
    + races.map((r, i) => `<option value="win:${i}">${r.name}${r.sprint ? " (sprint wknd)" : ""}</option>`).join("")
    + `</optgroup><optgroup label="Pole position">`
    + races.map((r, i) => `<option value="pole:${i}">${r.name}</option>`).join("") + `</optgroup>`;
  $("featuredResults").innerHTML = `
    <div class="futctl"><label class="small">Market</label>
      <select id="raceMarket" onchange="_raceMarket=this.value;renderRaceMarket()">${opts}</select></div>
    <div id="raceTable"></div>`;
  $("raceMarket").value = _raceMarket;
  renderRaceMarket();
}

// ---- NFL futures projection ----
let _nflData = null, _nflSub = "futures", _nflPoll = null;
// The Football tab holds two leagues. NFL is the default; College is the
// same board shape on the college slate (cfb_board), with a pick'em rank.
let _fbLeague = "nfl";
function setFbLeague(lg) {
  _fbLeague = lg;            // the College page's FBS / FCS views (showPage shows the one opened)
  // Each division owns its section; the filter is set BEFORE anything renders
  // so every _cx lookup lands in the tab being opened.
  cfbDivFilter = lg === "fcs" ? "fcs" : "fbs";
  cfbComboGameSel = null;         // a selection from the other division is gone
  initCFB();
  if (_cfbWeekData) renderCFBWeek();
  loadCfbRecord();
}
let _nflWired = false;
function initNFL() {
  if (_nflWired) return;
  _nflWired = true;
  document.querySelectorAll("#nflSimModes .subtab").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll("#nflSimModes .subtab").forEach((x) => x.classList.toggle("active", x === b));
    _nflPlayersMode = b.dataset.nflsim === "best" ? "best" : "sim";
    _nflSimView = _nflPlayersMode;
    initNFLSim();
  }));
  document.querySelectorAll("#nflFutModes .subtab").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll("#nflFutModes .subtab").forEach((x) => x.classList.toggle("active", x === b));
    _nflSub = b.dataset.nflfut === "wins" ? "wins" : "futures";     // "futures" | "wins" share the projection load
    if (!$("nflResults").dataset.loaded) { $("nflResults").dataset.loaded = "1"; loadNFL(); }
    else renderNFL();
  }));
}

// ---- NFL week board (modeled scores / yards / TDs) -------------------------
let _nflWeekData = null;
// August or not, decided ONCE here and sent explicitly on every NFL request, so
// the week board, the combo maker and the DFS builder can never disagree about
// which season type they are looking at.
let nflPreseason = (() => {
  const m = new Date().getMonth() + 1;
  return m === 8 || (m === 7 && new Date().getDate() >= 25);
})();
function nflPreQuery() { return nflPreseason ? "&preseason=1" : "&preseason=0"; }
// THE one place the flag changes. Three checkboxes show it (week board, sim
// board, DFS builder) and they used to each keep their own copy wired their own
// way: toggling one moved at most one sibling, and the DFS box never followed
// at all -- so the tab could be simulating exhibitions while the lineup builder
// quietly built a regular-season slate. Every box now reports here, and every
// box is re-synced from the single variable.
function setNflPreseason(v) {
  v = !!v;
  if (v === nflPreseason) { syncNflPreBoxes(); return; }
  nflPreseason = v;
  syncNflPreBoxes();
  _nflWeekData = null;
  if (typeof _nflSimData !== "undefined") _nflSimData = null;
  const wkBox = $("nflWeekResults"), simBox = $("nflSimResults");
  if (wkBox) { wkBox.dataset.loaded = "1"; loadNFLWeek(0); }
  if (simBox) { simBox.dataset.loaded = "1"; loadNFLSim(0); }
  renderNFLComboMaker();
}
function syncNflPreBoxes() {
  for (const id of ["nflPre", "nflSimPre", "dfsNflPre"]) {
    const cb = $(id);
    if (cb) cb.checked = nflPreseason;
  }
}
function initNFLWeek() {
  const sel = $("nflWeek");
  if (sel && !sel.dataset.filled) {
    sel.dataset.filled = "1";
    let opts = "";
    for (let w = 1; w <= 18; w++) opts += `<option value="${w}">Week ${w}</option>`;
    sel.innerHTML = opts;
    sel.addEventListener("change", () => {
      sel.dataset.userSet = "1";   // an explicit choice beats the auto week
      _nflWeekData = null;
      $("nflWeekResults").dataset.loaded = "";
      loadNFLWeek(0);
    });
  }
  const pre = $("nflPre");
  if (pre && !pre.dataset.wired) {
    pre.dataset.wired = "1";
    pre.addEventListener("change", () => setNflPreseason(pre.checked));
  }
  if (pre) pre.checked = nflPreseason;   // re-sync on every init, not just once
  if (!$("nflWeekResults").dataset.loaded) { $("nflWeekResults").dataset.loaded = "1"; loadNFLWeek(0); }
  renderNFLComboMaker();
  loadNflWall();            // the recipes' wall of wins rides under the maker
}
async function loadNFLWeek(attempt) {
  attempt = attempt || 0;
  // week=0 until the user touches the dropdown: the server picks the first week
  // with games still to play (week 1 is the right default a few days a year -
  // the morning after the HOF game it served one finished exhibition while the
  // whole next slate sat under week 2).
  const box = $("nflWeekResults"), sel = $("nflWeek");
  const userPicked = sel && sel.dataset.userSet;
  const wk = userPicked ? sel.value : 0;
  if (!attempt) box.innerHTML = `<div class="empty">Simulating ${userPicked ? `Week ${wk}` : "the current week"} - drive-level engine${nflPreseason ? ", anchored to Kalshi's ladder (preseason)" : " off Sleeper's matchup projections"}, priced vs live Kalshi moneylines (~10s). Auto-refreshes.</div>`;
  try {
    // Drive-engine slate first; the older ESPN closed-form board is the fallback
    // (deep offseason, Sleeper gap). Slate payloads carry engine:"drive".
    let d = null;
    try { d = await (await fetch(`/api/nfl/slate?week=${wk}${nflPreQuery()}`)).json(); } catch (e) { d = null; }
    if (d && d.week && sel && !userPicked) sel.value = d.week;  // reflect the auto pick
    if (!d || d.error || !(d.games && d.games.length)) {
      const f = await (await fetch(`/api/nfl/week?week=${wk || 1}`)).json();
      if (!(f.error) && f.games && f.games.length) { _nflWeekData = f; renderNFLWeek(); return; }
      if (attempt < 9) { setTimeout(() => loadNFLWeek(attempt + 1), 6000); return; }
      box.innerHTML = `<div class="empty">${(d && d.error) || (f && f.error) || "No games for this week."}</div>`;
      return;
    }
    _nflWeekData = d;
    renderNFLWeek();
    loadNflRecord();          // the graded track record rides under the board
  } catch (e) {
    if (attempt < 9) { setTimeout(() => loadNFLWeek(attempt + 1), 6000); return; }
    box.innerHTML = `<div class="empty">NFL week board unavailable.</div>`;
  }
}
function _nflPlayers(v) {
  return (v.players || []).map((p) =>
    `<span class="nfl-pl"><span class="nfl-plrole">${p.role}</span> ${p.name} <b>${p.proj_yds}</b> yds</span>`).join("");
}
function nflGameCard(g) {
  return `<div class="bbgame nflcard">
    <div class="top"><div>
      <div class="matchup">${g.away_name} @ ${g.home_name} <span class="small" style="color:var(--muted)">${nflGameWhen(g)}</span></div>
      <div class="pick">${nflStatusChip(g)} Model: <b>${g.fav}</b> by ${g.spread} · total ${g.exp_total}</div>
    </div></div>
    <div class="nfl-score"><span class="nfl-sc">${g.away} <b>${g.score_away}</b></span><span class="nfl-scsep">-</span><span class="nfl-sc"><b>${g.score_home}</b> ${g.home}</span></div>
    <div class="winbar"><div class="fill" style="width:${g.p_home}%"></div>
      <div class="lbl">${g.away} ${g.p_away}% - ${g.p_home}% ${g.home}</div></div>
    <div class="matchgrid">
      <div>
        <div class="teamhdr">${g.away} ${g.away_rec} · away</div>
        <div class="small">${g.away_view.pass_yds} pass · ${g.away_view.rush_yds} rush yds · <b>${g.away_view.tds}</b> TD <span style="color:var(--muted)">(${g.away_view.pass_td} pass / ${g.away_view.rush_td} rush)</span></div>
        <div class="nfl-pls">${_nflPlayers(g.away_view)}</div>
      </div>
      <div>
        <div class="teamhdr">${g.home} ${g.home_rec} · home</div>
        <div class="small">${g.home_view.pass_yds} pass · ${g.home_view.rush_yds} rush yds · <b>${g.home_view.tds}</b> TD <span style="color:var(--muted)">(${g.home_view.pass_td} pass / ${g.home_view.rush_td} rush)</span></div>
        <div class="nfl-pls">${_nflPlayers(g.home_view)}</div>
      </div>
    </div>
  </div>`;
}
function _nflEdgeChip(cents, edge) {
  if (cents == null) return "";
  const e = edge != null ? ` <b class="${edge >= 0 ? "ev pos" : "ev neg"}">${edge >= 0 ? "+" : ""}${edge}</b>` : "";
  return `<span class="kmkt">Kalshi <b>${cents}¢</b>${e}</span>`;
}
function nflSlateCard(g) {
  const ph = Math.round(g.p_home * 1000) / 10, pa = Math.round(g.p_away * 1000) / 10;
  const kx = g.kalshi || {};
  const ladder = (g.total_ladder || []).slice(0, 4).map((r) =>
    `<span class="chip">O${r.line} <b>${r.over_pct}%</b></span>`).join(" ");
  const sh = g.spread_ladder || {};
  const spreads = ["3", "7", "10"].map((m) =>
    `<span class="chip">${g.home} −${m === "3" ? "2.5" : m === "7" ? "6.5" : "9.5"} <b>${(sh.home || {})[m] ?? "-"}%</b></span>`).join(" ");
  const props = (g.props || []).slice(0, 6).map((p) =>
    `<li><span class="legtag">${p.stat}</span> ${p.player} ${p.stat === "anytime TD" ? "" : `${p.line}+`} <span style="color:var(--muted)">(${p.over_pct}%)</span></li>`).join("");
  let sgp = "";
  if (g.sgp && g.sgp.legs) {
    // Each leg is one of Kalshi's own rungs now, so the ask rides along where
    // the market has an offer (the legs used to be invented lines, priceless).
    const legs = g.sgp.legs.map((l) => `<li><span class="legtag">${l.type}</span> ${l.pick} <span style="color:var(--muted)">(${l.prob_pct}%${l.market_cents ? ` · ${l.market_cents}¢` : ""})</span></li>`).join("");
    sgp = `<details class="simdetail"><summary>🎰 Same-game parlay - joint <b>${g.sgp.combined_prob_pct}%</b> (${g.sgp.fair_payout_x}×, corr ${g.sgp.corr_delta_pct >= 0 ? "+" : ""}${g.sgp.corr_delta_pct}%)</summary><ul class="legs">${legs}</ul></details>`;
  }
  const players = (g.players || []).slice(0, 6).map((p) => {
    const bits = [];
    if (p.pass_yd != null) bits.push(`${p.pass_yd} pass`);
    if (p.rush_yd != null) bits.push(`${p.rush_yd} rush`);
    if (p.rec_yd != null) bits.push(`${p.rec_yd} rec`);
    if (p.td1_pct != null) bits.push(`TD ${p.td1_pct}%`);
    return `<span class="nfl-pl"><span class="nfl-plrole">${p.pos}</span> ${p.name} <b>${bits.join(" · ")}</b></span>`;
  }).join("");
  // Both teams on the pick line: the pick's number and the other side's, so a
  // card never reads as one team's probability alone.
  const pickHome = g.pick && g.pick.team === g.home;
  const otherName = pickHome ? (g.away_name || g.away) : (g.home_name || g.home);
  const otherPct = g.pick ? Math.round((100 - g.pick.pct) * 10) / 10 : null;
  const pct1 = (x) => (Math.round(x * 1000) / 10).toFixed(1);
  const twoModels = g.p_home_deep != null
    // A small two-row table (model, away, home) instead of one run-on line: on
    // a phone the line wrapped to four rows with the numbers split from their
    // teams (the owner, 2026-11-26: "make the website easier to read").
    ? `<div class="nfl-models" title="${(g.deep_weight || 0) > 0 ? "The win% above blends two models." : "Two models; the win% above is the drive model's alone."} Drive model: Sleeper's matchup projections through the alternating-possession engine (the graded record behind the pick). Deep engine: the play-by-play simulation (nfl_deep_sim) -- every snap, both units against each other, this week's roster signal, levels anchored to Kalshi's win totals. ${(g.deep_weight || 0) > 0 ? `Blended at ${Math.round(g.deep_weight * 100)}% deep until the deep engine's own graded record earns more.` : "Shown beside it, NOT blended in: the registered 100-game read (2026-12-04) did not establish that it improves the drive model (not evidence that it does not). Its probability is graded on its own, and only a registered test on new games can give it weight again."} The deep figure is from the simulated games shown beside it: 5,000 when the PC built the board, 600 when the server did. The plus-or-minus is one standard error of those games' dice alone, not a range the result must fall in."><div class="nm-grid">
        <span class="nm-name">🧬 Drive model</span><span class="nm-p">${g.away} <b>${pct1(g.p_away_model)}%</b></span><span class="nm-p">${g.home} <b>${pct1(g.p_home_model)}%</b></span>
        <span class="nm-name">Deep engine</span><span class="nm-p">${g.away} <b>${pct1(g.p_away_deep)}%</b></span><span class="nm-p">${g.home} <b>${pct1(g.p_home_deep)}%</b></span></div>
        <div class="nm-foot">deep score ${g.away} ${g.exp_away_deep} – ${g.exp_home_deep} ${g.home}${g.p_tie_deep ? ` · tie ${pct1(g.p_tie_deep)}%` : ""}${g.deep_n_sims > 0 ? ` · ${Number(g.deep_n_sims).toLocaleString()} sims, ±${(100 * Math.sqrt(g.p_home_deep * (1 - g.p_home_deep) / g.deep_n_sims)).toFixed(1)} pts` : ""}</div>
      </div>`
    : "";
  return `<div class="bbgame nflcard">
    <div class="top"><div>
      <div class="matchup">${g.away_name || g.away}${g.away_rec ? ` (${g.away_rec})` : ""} @ ${g.home_name || g.home}${g.home_rec ? ` (${g.home_rec})` : ""} <span class="small" style="color:var(--muted)">${nflGameWhen(g)}</span></div>
      <div class="pick">${nflStatusChip(g)} Pick: <b>${g.pick.name || g.pick.team}</b> ${g.pick.pct}%${otherPct != null ? ` <span style="color:var(--muted)">· ${otherName} ${otherPct}%</span>` : ""} · total <b>${g.exp_total}</b></div>
    </div></div>
    <div class="nfl-score"><span class="nfl-sc">${g.away} <b>${g.exp_away}</b></span><span class="nfl-scsep">-</span><span class="nfl-sc"><b>${g.exp_home}</b> ${g.home}</span></div>
    <div class="winbar"><div class="fill" style="width:${ph}%"></div>
      <div class="lbl">${g.away} ${pa}% - ${ph}% ${g.home}</div></div>
    ${kx.away_cents != null || kx.home_cents != null ? `<div class="nfl-kx">${g.away} ${_nflEdgeChip(kx.away_cents, g.edge_away) || "-"} <span class="nfl-kxsep">·</span> ${g.home} ${_nflEdgeChip(kx.home_cents, g.edge_home) || "-"}</div>` : ""}
    ${twoModels}
    <div class="small" style="margin:4px 0">${ladder} ${spreads}</div>
    <div class="nfl-pls">${players}</div>
    ${props ? `<details class="simdetail"><summary>📊 Top props</summary><ul class="legs">${props}</ul></details>` : ""}
    ${sgp}
    ${(g.p_home_deep != null && g.state !== "post") || g.state === "in" || (g.state === "post" && g.date && Date.now() - Date.parse(g.date) < 7 * 86400e3) ? `<button type="button" class="nv-open" data-nv="open" data-nv-home="${escapeHtml(g.home)}" data-nv-away="${escapeHtml(g.away)}">${g.state === "in" || g.state === "post" ? "▶ The pre-game simulation: typical game and player means" : "▶ Watch the typical game, play by play"}</button>` : ""}
  </div>`;
}
function renderNFLWeek() {
  const d = _nflWeekData; if (!d) return;
  if (d.engine === "drive") {
    $("nflWeekSummary").innerHTML = nflProjLine(d) + `<b>${d.n_games}</b> games · Week ${d.week} · ${(d.n_sims || 0).toLocaleString()} sims/game · <i style="color:var(--muted)">${d.note}</i><div class="small" style="color:var(--muted);margin-top:2px">${nflAsofLine(d.asof)} · kickoffs in Mountain time · records are this season's (ESPN standings)${d.byes && d.byes.length ? ` · on bye: ${d.byes.join(", ")}` : ""}</div>`;
    $("nflWeekResults").innerHTML = d.games.map(nflSlateCard).join("");
    // The maker's game grid is built FROM this data, and the maker usually
    // renders before the first slate load lands -- without this the grid
    // simply never appeared, however long you stared at the maker.
    if (!document.querySelector("#nflComboMaker .gamegrid")) renderNFLComboMaker();
    return;
  }
  $("nflWeekSummary").innerHTML = nflProjLine(d) + `<b>${d.n}</b> games · Week ${d.week} · ratings from the ${d.ratings_season} season, records from ${d.rec_season || d.season}. <i style="color:var(--muted)">${d.note}</i><div class="small" style="color:var(--muted);margin-top:2px">${nflAsofLine(d.asof)} · kickoffs in Mountain time${d.byes && d.byes.length ? ` · on bye: ${d.byes.join(", ")}` : ""}</div>`;
  $("nflWeekResults").innerHTML = d.games.map(nflGameCard).join("");
}

// ---- NFL combo maker -------------------------------------------------------
// Deliberately the same controls, the same slip renderer and the same combo
// engine as baseball's: only the candidate source differs, so a band or an
// objective means exactly what it means on the other tab.
let nflComboLegs = 3, nflComboTarget = 55, nflComboCap = 0, nflComboPayout = 0;
let nflComboObjective = "balanced", nflComboLegsMode = "prefer";
let nflComboPayoutMode = "off", nflComboConn = "or", nflComboSameGame = true;
// null/empty = ALL games; else {key: true|teamAbbr} where key = "AWY@HOM" --
// exactly baseball's picker: tap a card for the whole game, tap one team for
// that club's legs only.
let nflComboGameSel = null;
function nflGameGridHtml() {
  const d = _nflWeekData;
  if (!d || d.engine !== "drive" || !(d.games || []).length) return "";
  const allOn = !nflComboGameSel || !Object.keys(nflComboGameSel).length;
  const esc = (s) => (s || "").replace(/'/g, "\\'");
  let cards = `<div class="gg-card gg-all${allOn ? " on" : ""}" onclick="nflComboAllGames()">ALL<br>GAMES</div>`;
  // Every game on the week board. The college grid filters its `d.games`
  // by division into a `mine` list; that name leaked into this function
  // when the two were split (0b1024b) with nothing defining it here, so the
  // first render after the week data arrived threw ReferenceError and the
  // whole NFL combo maker -- grid, knobs, Build, and now the preset tabs
  // above it -- never painted (JS-error ledger, 2026-09-09 13:37 ET).
  cards += (d.games || []).map((g) => {
    const key = `${g.away}@${g.home}`;
    const started = g.state === "post" || g.state === "in";
    const sel = nflComboGameSel ? nflComboGameSel[key] : undefined;
    const aOn = sel === true || sel === g.away;
    const hOn = sel === true || sel === g.home;
    let when = "";
    // MT, not the viewer's device zone: "Sun 6:20 PM MT" whatever the phone says
    try {
      when = g.date ? (g.date_approx ? nflGameWhen(g) : `${new Date(g.date).toLocaleDateString("en-US", { weekday: "short", timeZone: "America/Denver" })} ${fmtStartTime(g.date)}`) : "";
    } catch (e) { when = ""; }
    if (started) {
      return `<div class="gg-card" style="opacity:.4" title="already started - excluded from pre-game combos">
        ${g.state === "in" ? '<span class="gg-live">🔴 LIVE</span>' : ""}
        <span class="gg-team">${escapeHtml(g.away)}</span><span class="gg-vs">@</span><span class="gg-team">${escapeHtml(g.home)}</span>
        <span class="gg-when">${g.state === "post" ? "final" : "live"}</span>
      </div>`;
    }
    return `<div class="gg-card${sel === true ? " on" : ""}" onclick="nflComboToggleGame('${esc(key)}')" title="${escapeHtml(g.away_name || g.away)} @ ${escapeHtml(g.home_name || g.home)}${when ? ` - ${when}` : ""}">
      <span class="gg-team${aOn ? " on" : ""}" onclick="event.stopPropagation();nflComboToggleTeam('${esc(key)}','${esc(g.away)}')">${escapeHtml(g.away)}</span>
      <span class="gg-vs">@</span>
      <span class="gg-team${hOn ? " on" : ""}" onclick="event.stopPropagation();nflComboToggleTeam('${esc(key)}','${esc(g.home)}')">${escapeHtml(g.home)}</span>
      ${when ? `<span class="gg-when">${when}</span>` : ""}
    </div>`;
  }).join("");
  return `<div class="gamegrid">${cards}</div>`;
}
window.nflComboToggleGame = (key) => {
  if (!nflComboGameSel) nflComboGameSel = {};
  if (nflComboGameSel[key] === true) delete nflComboGameSel[key];
  else nflComboGameSel[key] = true;
  renderNFLComboMaker();
};
window.nflComboToggleTeam = (key, team) => {
  if (!nflComboGameSel) nflComboGameSel = {};
  if (nflComboGameSel[key] === team) delete nflComboGameSel[key];
  else nflComboGameSel[key] = team;
  renderNFLComboMaker();
};
window.nflComboAllGames = () => { nflComboGameSel = null; renderNFLComboMaker(); };
function nflComboSelParam() {
  if (!nflComboGameSel) return "";
  const parts = [];
  for (const k in nflComboGameSel) {
    const v = nflComboGameSel[k];
    parts.push(v === true ? k : `${k}:${v}`);
  }
  return parts.join(",");
}
function renderNFLComboMaker() {
  const box = $("nflComboMaker");
  if (!box) return;
  const prev = (() => { const el = $("nflComboOut"); return el ? el.innerHTML : ""; })();
  const sel = (id, opts, cur) => `<select id="${id}" style="width:auto;padding:2px 4px">`
    + opts.map(([v, l]) => `<option value="${v}"${v === cur ? " selected" : ""}>${l}</option>`).join("") + `</select>`;
  box.innerHTML = `${nflPresetTabsHtml()}
    <div class="combomaker" id="nflCustomMaker">
    🎯 <b>Combo maker</b>${nflPreseason ? ` <span class="chip">🏟️ preseason</span>` : ""}
    <div style="margin-top:8px">each leg ≥
      <input id="nflComboTarget" type="number" min="20" max="97" value="${cfv("nflComboTarget", nflComboTarget)}" style="width:54px"/>%
      and ≤ <input id="nflComboCap" type="number" min="0" max="99" value="${cfv("nflComboCap", nflComboCap || "")}" placeholder="-" style="width:54px"/>% likely</div>
    <div class="small" style="margin-top:2px;color:var(--muted)">Leave the ceiling blank for no upper limit. Set one and each ladder walks to the line that lands in the band - Kalshi books two dozen spreads and nineteen totals a game, so there is almost always a line that fits.</div>
    <div class="small" style="margin-top:6px">goal
      ${sel("nflComboObjective", [["balanced", "⚖️ best odds that aren't -EV"], ["safe", "🛡️ likeliest, any price"], ["value", "💰 best value"]], cfv("nflComboObjective", nflComboObjective))}
    </div>
    <div class="small" style="margin-top:6px">
      ${sel("nflComboLegsMode", [["prefer", "recommend"], ["require", "require"], ["off", "off"]], cfv("nflComboLegsMode", nflComboLegsMode))}
      <input id="nflComboN" type="number" min="2" max="30" value="${cfv("nflComboN", nflComboLegs)}" style="width:50px"/> legs
      &nbsp;${sel("nflComboConn", [["or", "OR"], ["and", "AND"]], cfv("nflComboConn", nflComboConn))}&nbsp;
      ${sel("nflComboPayoutMode", [["off", "off"], ["prefer", "recommend"], ["require", "require"]], cfv("nflComboPayoutMode", nflComboPayoutMode))}
      reach <input id="nflComboPayout" type="number" min="0" step="any" value="${cfv("nflComboPayout", nflComboPayout)}" style="width:60px"/>× payout
    </div>
    <label class="small" style="display:inline-block;margin-top:6px"><input type="checkbox" id="nflComboSameGame"${cfv("nflComboSameGame", nflComboSameGame) ? " checked" : ""} style="width:auto"/> allow same-game parlays ${lockTag("mixed_parlay")}</label>
    ${nflGameGridHtml()}
    <div style="margin-top:6px">
      <button class="track-mini primary-mini" onclick="buildNFLCombo()">Build</button>
      <button class="track-mini" style="margin-left:6px" onclick="buildNFLCombo(true)" title="Ignore the settings above and build the likeliest slip that still pays Kalshi's ${MAX_BET_X}× ceiling">🎰 Max bet (${MAX_BET_X}×)</button>
      <button class="track-mini" style="margin-left:6px" onclick="buildNFLCombo(false, true)" title="One input: the payout in the × box above. The maker chooses the leg count, the confidence level and the games on its own - the likeliest slip that reaches your number and isn't priced against you.">⚡ Optimal for my ×</button>
    </div>
    <div class="small" style="margin-top:4px">Moneylines, every booked spread and total, and${nflPreseason ? "" : " (once Kalshi lists them)"} player props are all candidates. <b>Same-game on</b> may stack correlated legs from one game; off keeps one leg per game.</div>
    <div id="nflComboOut"></div>
  </div>`;
  if (prev) { const el = $("nflComboOut"); if (el) el.innerHTML = prev; }
  applyNflPresetTab();      // a re-render must not un-hide the maker under a preset tab
}
async function buildNFLCombo(maxBet, optimal) {
  const out = $("nflComboOut");
  if (!out) return;
  const num = (id, dflt) => { const v = parseFloat(($(id) || {}).value); return isNaN(v) ? dflt : v; };
  nflComboLegs = Math.max(2, Math.min(12, num("nflComboN", 3)));
  nflComboTarget = Math.max(20, Math.min(97, num("nflComboTarget", 55)));
  let cap = parseInt(($("nflComboCap") || {}).value, 10);
  nflComboCap = (isNaN(cap) || cap <= 0) ? 0 : cap;
  nflComboPayout = num("nflComboPayout", 0);
  if (optimal && !(nflComboPayout > 1)) {
    out.innerHTML = `<div class="small">⚡ Optimal mode needs the one thing it optimizes for: type the payout you want in the <b>×</b> box (e.g. <b>10</b>), then hit the button again. Legs, confidence and games are chosen for you.</div>`;
    return;
  }
  nflComboObjective = ($("nflComboObjective") || {}).value || "balanced";
  nflComboLegsMode = ($("nflComboLegsMode") || {}).value || "prefer";
  nflComboPayoutMode = ($("nflComboPayoutMode") || {}).value || "off";
  nflComboConn = ($("nflComboConn") || {}).value || "or";
  nflComboSameGame = !!(($("nflComboSameGame") || {}).checked);
  const wk = ($("nflWeek") || {}).value || 1;
  out.innerHTML = `<div class="empty">${maxBet
    ? `Searching for the likeliest slip that pays ${MAX_BET_X}×…`
    : optimal ? `Solving for the likeliest slip that pays ${nflComboPayout}×…`
    : "Simulating the slate and searching combos…"}</div>`;
  const q = `week=${wk}${nflPreQuery()}&legs=${nflComboLegs}&target=${nflComboTarget}`
    + (nflComboCap ? `&cap=${nflComboCap}` : "")
    + `&payout=${nflComboPayout}&objective=${nflComboObjective}`
    + `&legs_mode=${nflComboLegsMode}&payout_mode=${nflComboPayoutMode}`
    + `&conn=${nflComboConn}&same_game=${nflComboSameGame ? 1 : 0}`
    + (nflComboSelParam() ? `&sel=${encodeURIComponent(nflComboSelParam())}` : "")
    + (maxBet ? "&max_bet=1" : "")
    + (optimal ? "&optimal=1" : "");
  // The build runs SERVER-SIDE under this click's token and the result is
  // served idempotently -- the phone only watches, so suspending the tab
  // costs nothing: reattach (automatic on return) collects the finished slip.
  const ptok = "nfl" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  window._comboResume = null;
  try {
    const poll = () => fetch(`/api/nfl/parlay?${q}&ptok=${ptok}`).then((r) => r.json());
    let d = null;
    const attach = async () => {
      let misses = 0;
      for (let i = 0; i < 400; i++) {
        try {
          d = await poll();
          if (d && d.offline) {
            if (!document.hidden && ++misses > 8) return false;
          } else {
            misses = 0;
            if (!(d && d.status === "building")) return true;
          }
        } catch (e) {
          if (!document.hidden && ++misses > 8) return false;
        }
        await new Promise((r) => setTimeout(r, 1500));
      }
      return d && d.status !== "building";
    };
    const finish = (dd) => { _renderNflComboResult(dd, out); if (dd && dd.parlay) out.insertAdjacentHTML("beforeend", nflProjLine(dd)); };
    if (!await attach()) {
      const resume = async () => {
        out.innerHTML = `<div class="empty">Reattaching to the build…</div>`;
        if (await attach() && d) { finish(d); }
        else {
          window._comboResume = resume;
          out.innerHTML = `<div class="empty">Still can't reach the server - <a href="#" onclick="event.preventDefault();_comboResume && _comboResume()">try again</a>.</div>`;
        }
      };
      window._comboResume = resume;
      out.innerHTML = `<div class="empty">${(d && d.offline)
        ? "Connection dropped mid-build. The build keeps running on the server - "
        : "Still building - "}<a href="#" onclick="event.preventDefault();_comboResume && _comboResume()">tap to reattach</a>.</div>`;
      return;
    }
    finish(d);
  } catch (e) {
    out.innerHTML = `<div class="empty">Combo build failed.</div>`;
  }
}

// The NFL maker's finished-build renderer, shared by the watched and the
// reattached paths exactly like baseball's.
function _renderNflComboResult(d, out) {
  {
    noteMaxBetCap(d);
    if (d.error) { out.innerHTML = `<div class="empty">${escapeHtml(d.error)}</div>`; return; }
    if (!d.parlay) {
      out.innerHTML = (d.hint === "single_game_no_stack")
        ? `<div class="empty">Only <b>${d.n_games_available || 1}</b> game on this board, and <b>same-game parlays are off</b> - one leg per game can't make a multi-leg slip. Tick <b>allow same-game parlays</b>, or wait for more of the week to open.</div>`
        : (d.hint === "all_started")
        ? `<div class="empty">Every game on this week's board has already kicked off (${d.n_started || "all"} started). Pre-game combos need games that haven't begun - try the next week.</div>`
        : (d.hint === "max_bet_unreachable")
        ? `<div class="empty">No slip on this week's board can pay <b>${d.cap_x || MAX_BET_X}×</b>. Every leg needs a real Kalshi quote behind it, and a thin board runs out of them long before the ceiling.</div>`
        : (d.hint === "optimal_unbuildable")
        ? `<div class="empty">Couldn't build anything toward <b>${d.target_payout_x}×</b> - this week's priced pool is too thin (Kalshi fills the ladders as games approach). Try closer to kickoff, or with more games in the week.</div>`
        : `<div class="empty">No combo fits those targets on this week's board.${nflComboCap ? " The band may be too narrow - widen it, or drop the ceiling." : " Try a lower per-leg %."}</div>`;
      return;
    }
    out.innerHTML = renderMixed(d.parlay)
      + (d.parlay.excluded_started
         ? `<div class="small" style="color:var(--muted);margin-top:4px">🔴 ${d.parlay.excluded_started} game${d.parlay.excluded_started > 1 ? "s" : ""} already under way - excluded (pre-game pricing only).</div>`
         : "");
  }
}

// ---- Basketball slate cards (shared renderer) -----------------------------
// These came in with the WNBA board and outlived it: the NBA slate renders
// through exactly the same card, so they are named for the sport rather than
// the league that happened to introduce them.
function _basketEdges(rows, kind) {
  if (!rows || !rows.length) return "";
  const chips = rows.slice(0, 4).map((r) => {
    const lbl = kind === "total" ? `O${r.line}` : `${r.team} −${r.line}`;
    // `pct`: the model weighed against Kalshi's price by its measured trust (model_trust.anchor);
    // the model's own figure stays in the tooltip
    const shown = r.pct != null ? r.pct : r.model_pct;
    return `<span class="chip" title="our model alone: ${r.model_pct}%">${lbl} <b>${shown}%</b> vs ${r.cents}¢ <b class="${r.edge >= 0 ? "ev pos" : "ev neg"}">${r.edge >= 0 ? "+" : ""}${r.edge}</b></span>`;
  }).join(" ");
  return `<div class="small" style="margin:3px 0">${kind === "total" ? "Totals" : "Spreads"} (Kalshi lines): ${chips}</div>`;
}
function basketGameCard(g) {
  const ph = Math.round(g.p_home * 1000) / 10, pa = Math.round(g.p_away * 1000) / 10;
  const pct1 = (x) => (Math.round(x * 1000) / 10).toFixed(1);
  const kx = g.kalshi || {};
  const live = g.state === "in" ? `<span style="color:#e0566a">🔴 ${g.detail || "live"} · ${g.away} ${g.away_score}–${g.home_score} ${g.home}</span> · ` : "";
  const done = g.state === "post" ? `<b>Final: ${g.away} ${g.away_score}–${g.home_score} ${g.home}</b> · ` : "";
  const players = (g.players || []).slice(0, 6).map((p) => {
    const bits = [`${p.pts} pts`];
    if (p.reb != null) bits.push(`${p.reb} reb`);
    if (p.ast != null) bits.push(`${p.ast} ast`);
    return `<span class="nfl-pl"><span class="nfl-plrole">${p.team}</span> ${p.name} <b>${bits.join(" · ")}</b></span>`;
  }).join("");
  const props = (g.props || []).slice(0, 6).map((p) =>
    `<li><span class="legtag">${p.stat}</span> ${p.player} ${p.line}+ <span style="color:var(--muted)">(${p.over_pct}%)</span></li>`).join("");
  let sgp = "";
  if (g.sgp && g.sgp.legs) {
    const legs = g.sgp.legs.map((l) => `<li><span class="legtag">${l.type}</span> ${l.pick} <span style="color:var(--muted)">(${l.prob_pct}%)</span></li>`).join("");
    sgp = `<details class="simdetail"><summary>🎰 Same-game parlay - joint <b>${g.sgp.combined_prob_pct}%</b> (${g.sgp.fair_payout_x}×, corr ${g.sgp.corr_delta_pct >= 0 ? "+" : ""}${g.sgp.corr_delta_pct}%)</summary><ul class="legs">${legs}</ul></details>`;
  }
  return `<div class="bbgame nflcard">
    <div class="top"><div>
      <div class="matchup">${g.away_name || g.away} @ ${g.home_name || g.home} <span class="small" style="color:var(--muted)">${fmtStartTime(g.date)}</span></div>
      <div class="pick">${done}${live}Pick: <b>${g.pick.name || g.pick.team}</b> ${g.pick.pct}% · total <b>${g.exp_total}</b> · recs ${g.away_rec} / ${g.home_rec}</div>
    </div></div>
    <div class="nfl-score"><span class="nfl-sc">${g.away} <b>${g.exp_away}</b></span><span class="nfl-scsep">-</span><span class="nfl-sc"><b>${g.exp_home}</b> ${g.home}</span></div>
    <div class="winbar"><div class="fill" style="width:${ph}%"></div>
      <div class="lbl">${g.away} ${pa}% ${_nflEdgeChip(kx.away_cents, g.edge_away)} - ${_nflEdgeChip(kx.home_cents, g.edge_home)} ${ph}% ${g.home}</div></div>
    ${g.p_home_deep != null ? `<div class="small" style="color:var(--muted);margin-top:2px" title="Two models. Possession model: points for/against and pace from the standings through the possession Monte Carlo (the graded record behind the pick). Deep engine: the play-by-play simulation (nba_deep_sim) -- possession by possession on the real clock, how the ball came deciding the shot, offensive rebounds, free-throw trips, the clutch and garbage time, the period's last possession, both teams' units from this season's play-by-play. Shown beside the board's model, NOT blended into the win% above: the frozen 2025-26 test did not earn it a weight. Its probability is graded on its own (shadow bucket nba_deep).">🧬 possession model ${g.away} <b>${pct1(g.p_away_model)}%</b> – <b>${pct1(g.p_home_model)}%</b> ${g.home} · play-by-play deep engine ${g.away} <b>${pct1(g.p_away_deep)}%</b> – <b>${pct1(g.p_home_deep)}%</b> ${g.home} <span class="small">(OT ${pct1(g.p_ot_deep)}%)</span> · deep score ${g.away} ${g.exp_away_deep} – ${g.exp_home_deep} ${g.home}</div>` : ""}
    ${g.anchor ? `<div class="small" style="color:var(--muted);margin-top:2px" title="The win% above weighs our model against Kalshi's de-vigged price by the trust the model has MEASURED against closing prices (model_trust, point-in-time backtests; the weight moves only with that measurement). Our model's own number is beside it and is what the record grades.">⚖️ our model ${g.away} <b>${pct1(g.p_away_ours)}%</b> – <b>${pct1(g.p_home_ours)}%</b> ${g.home} · Kalshi ${g.home} ${pct1(g.anchor.p_home_market)}% · the headline weighs our model at ${Math.round(g.anchor.w_model * 100)}%</div>` : ""}
    ${_basketEdges(g.spread_edges, "spread")}
    ${_basketEdges(g.total_edges, "total")}
    <div class="nfl-pls">${players}</div>
    ${props ? `<details class="simdetail"><summary>📊 Top props (points / rebounds / assists)</summary><ul class="legs">${props}</ul></details>` : ""}
    ${sgp}
  </div>`;
}
// ---- NBA possession-engine slate (shares the basketball card renderer) ------
let _nbaData = null;
function initNBA() {
  const dt = $("nbaDate");
  if (dt && !dt.dataset.wired) {
    dt.dataset.wired = "1";
    dt.value = todayET();
    dt.addEventListener("change", () => { _nbaData = null; $("nbaResults").dataset.loaded = ""; loadNBA(0); });
  }
  if (!$("nbaResults").dataset.loaded) { $("nbaResults").dataset.loaded = "1"; loadNBA(0); }
}
async function loadNBA(attempt) {
  attempt = attempt || 0;
  const box = $("nbaResults"), dt = ($("nbaDate") || {}).value || "";
  if (!attempt) box.innerHTML = `<div class="empty">Simulating the slate - possession engine + live Kalshi ML/spread/total pricing (~5s). Auto-refreshes.</div>`;
  try {
    const d = await (await fetch(`/api/nba/slate${dt ? `?date=${dt}` : ""}`)).json();
    if (d.error) {
      if (attempt < 9) { setTimeout(() => loadNBA(attempt + 1), 5000); return; }
      box.innerHTML = `<div class="empty">${d.error}</div>`;
      return;
    }
    _nbaData = d;
    renderNBA();
  } catch (e) {
    if (attempt < 9) { setTimeout(() => loadNBA(attempt + 1), 5000); return; }
    box.innerHTML = `<div class="empty">NBA slate unavailable.</div>`;
  }
}
function renderNBA() {
  const d = _nbaData; if (!d) return;
  if (!d.games || !d.games.length) {
    $("nbaSummary").innerHTML = "";
    $("nbaResults").innerHTML = `<div class="empty">${d.note || "No NBA games for this date."}</div>`;
    return;
  }
  $("nbaSummary").innerHTML = `<b>${d.n_games}</b> games · ${(d.n_sims || 0).toLocaleString()} sims/game · <i style="color:var(--muted)">${d.note}</i>`;
  $("nbaResults").innerHTML = d.games.map(basketGameCard).join("");
}

// ---- NHL shot-event slate --------------------------------------------------
let _nhlData = null;
function initNHL() {
  const dt = $("nhlDate");
  if (dt && !dt.dataset.wired) {
    dt.dataset.wired = "1";
    dt.value = todayET();
    dt.addEventListener("change", () => { _nhlData = null; $("nhlResults").dataset.loaded = ""; loadNHL(0); });
  }
  if (!$("nhlResults").dataset.loaded) { $("nhlResults").dataset.loaded = "1"; loadNHL(0); }
}
async function loadNHL(attempt) {
  attempt = attempt || 0;
  const box = $("nhlResults"), dt = ($("nhlDate") || {}).value || "";
  if (!attempt) box.innerHTML = `<div class="empty">Simulating the slate - shot-event engine + live Kalshi ML/spread/total pricing (~5s). Auto-refreshes.</div>`;
  try {
    const d = await (await fetch(`/api/nhl/slate${dt ? `?date=${dt}` : ""}`)).json();
    if (d.error) {
      if (attempt < 9) { setTimeout(() => loadNHL(attempt + 1), 5000); return; }
      box.innerHTML = `<div class="empty">${d.error}</div>`;
      return;
    }
    _nhlData = d;
    renderNHL();
  } catch (e) {
    if (attempt < 9) { setTimeout(() => loadNHL(attempt + 1), 5000); return; }
    box.innerHTML = `<div class="empty">NHL slate unavailable.</div>`;
  }
}
function nhlGameCard(g) {
  const ph = Math.round(g.p_home * 1000) / 10, pa = Math.round(g.p_away * 1000) / 10;
  const pct1 = (x) => (Math.round(x * 1000) / 10).toFixed(1);
  const kx = g.kalshi || {};
  const live = g.state === "in" ? `<span style="color:#e0566a">🔴 ${g.detail || "live"} · ${g.away} ${g.away_score}–${g.home_score} ${g.home}</span> · ` : "";
  const done = g.state === "post" ? `<b>Final: ${g.away} ${g.away_score}–${g.home_score} ${g.home}</b> · ` : "";
  const players = (g.players || []).slice(0, 6).map((p) => {
    const bits = [];
    if (p.goals != null) bits.push(`${p.goals} G`);
    if (p.pts != null) bits.push(`${p.pts} P`);
    return `<span class="nfl-pl"><span class="nfl-plrole">${p.team}</span> ${p.name} <b>${bits.join(" · ")}</b></span>`;
  }).join("");
  const props = (g.props || []).slice(0, 6).map((p) =>
    `<li><span class="legtag">${p.stat}</span> ${p.player} <span style="color:var(--muted)">(${p.over_pct}%)</span></li>`).join("");
  let sgp = "";
  if (g.sgp && g.sgp.legs) {
    const legs = g.sgp.legs.map((l) => `<li><span class="legtag">${l.type}</span> ${l.pick} <span style="color:var(--muted)">(${l.prob_pct}%)</span></li>`).join("");
    sgp = `<details class="simdetail"><summary>🎰 Same-game parlay - joint <b>${g.sgp.combined_prob_pct}%</b> (${g.sgp.fair_payout_x}×, corr ${g.sgp.corr_delta_pct >= 0 ? "+" : ""}${g.sgp.corr_delta_pct}%)</summary><ul class="legs">${legs}</ul></details>`;
  }
  return `<div class="bbgame nflcard">
    <div class="top"><div>
      <div class="matchup">${g.away_name || g.away} @ ${g.home_name || g.home} <span class="small" style="color:var(--muted)">${fmtStartTime(g.date)}</span></div>
      <div class="pick">${done}${live}Pick: <b>${g.pick.name || g.pick.team}</b> ${g.pick.pct}% · total goals <b>${g.exp_total}</b></div>
    </div></div>
    <div class="nfl-score"><span class="nfl-sc">${g.away} <b>${g.exp_away}</b></span><span class="nfl-scsep">-</span><span class="nfl-sc"><b>${g.exp_home}</b> ${g.home}</span></div>
    <div class="winbar"><div class="fill" style="width:${ph}%"></div>
      <div class="lbl">${g.away} ${pa}% ${_nflEdgeChip(kx.away_cents, g.edge_away)} - ${_nflEdgeChip(kx.home_cents, g.edge_home)} ${ph}% ${g.home}</div></div>
    ${g.p_home_deep != null ? `<div class="small" style="color:var(--muted);margin-top:2px" title="The win% above blends two models. Shot-event model: goals for/against from the standings through the shot-event engine (the graded record behind the pick). Deep engine: the play-by-play simulation (nhl_deep_sim) -- every shot attempt and penalty in continuous time, strength states, delayed penalties, the goalie pull, 3-on-3 and the shootout, both teams' units from this season's play-by-play. Blended at ${Math.round((g.deep_weight || 0) * 100)}% deep, the weight a rule written before the runs chose on 2024-25 and a frozen 2025-26 test confirmed.">🧬 shot-event model ${g.away} <b>${pct1(g.p_away_model)}%</b> – <b>${pct1(g.p_home_model)}%</b> ${g.home} · play-by-play deep engine ${g.away} <b>${pct1(g.p_away_deep)}%</b> – <b>${pct1(g.p_home_deep)}%</b> ${g.home} <span class="small">(OT ${pct1(g.p_ot_deep)}%)</span> · deep score ${g.away} ${g.exp_away_deep} – ${g.exp_home_deep} ${g.home}</div>` : ""}
    ${g.anchor ? `<div class="small" style="color:var(--muted);margin-top:2px" title="The win% above weighs our model against Kalshi's de-vigged price by the trust the model has MEASURED against closing prices (model_trust, point-in-time backtests; the weight moves only with that measurement). Our model's own number is beside it and is what the record grades.">⚖️ our model ${g.away} <b>${pct1(g.p_away_ours)}%</b> – <b>${pct1(g.p_home_ours)}%</b> ${g.home} · Kalshi ${g.home} ${pct1(g.anchor.p_home_market)}% · the headline weighs our model at ${Math.round(g.anchor.w_model * 100)}%</div>` : ""}
    ${_basketEdges(g.spread_edges, "spread")}
    ${_basketEdges(g.total_edges, "total")}
    <div class="nfl-pls">${players}</div>
    ${props ? `<details class="simdetail"><summary>📊 Top props (anytime goal / 1+ point)</summary><ul class="legs">${props}</ul></details>` : ""}
    ${sgp}
  </div>`;
}
function renderNHL() {
  const d = _nhlData; if (!d) return;
  if (!d.games || !d.games.length) {
    $("nhlSummary").innerHTML = "";
    $("nhlResults").innerHTML = `<div class="empty">${d.note || "No NHL games for this date."}</div>`;
    return;
  }
  $("nhlSummary").innerHTML = `<b>${d.n_games}</b> games · ${(d.n_sims || 0).toLocaleString()} sims/game · <i style="color:var(--muted)">${d.note}</i>`;
  $("nhlResults").innerHTML = d.games.map(nhlGameCard).join("");
}

// ---- Soccer: every Kalshi match, NO on the underdog ------------------------
// The board is Kalshi-driven (every open three-way soccer event, ~900 in
// October across ~80 leagues), so the tab has no date picker: the two
// buttons are the owner's two views -- every match, or only the heavy
// underdogs (underdog YES ask at least 5c under the tie's, in Kalshi's own
// prices). The card leads with the leg the owner bets: NO on the underdog,
// which pays on the favourite's win and on the tie.
let _soccerData = null, _soccerView = "all", _soccerSortKey = "kickoff";
function initSoccer() {
  if (!$("soccerResults").dataset.loaded) { $("soccerResults").dataset.loaded = "1"; loadSoccer(0); }
}
// each view keeps the order it always had (All by kickoff, Heavy by the
// edge) until the owner picks another from the sort menu
function soccerView(v) {
  _soccerView = v;
  _soccerSortKey = v === "heavy" ? "edge" : "kickoff";
  const s = $("soccerSort"); if (s) s.value = _soccerSortKey;
  renderSoccer();
}
function soccerSort(k) { _soccerSortKey = k; renderSoccer(); }
// the sort keys: a number, higher first (null = the match has no such
// figure and sits at the bottom), ties by kickoff
const _soccerKeys = {
  nodog: (g) => (g.no_dog || {}).model_pct ?? null,
  edge: (g) => (g.no_dog || {}).edge ?? null,
  noask: (g) => ((g.no_dog || {}).no_ask != null ? -(g.no_dog.no_ask) : null),
  gap: (g) => (g.dog && g.tie_ask != null && ((g[g.dog] || {}).kalshi || {}).yes_ask != null
    ? g.tie_ask - g[g.dog].kalshi.yes_ask : null),
  draw: (g) => (g.model ? g.model.p_draw : null),
  // both teams score: the model's scoreline grid, P(home >= 1 and away >= 1)
  btts: (g) => (g.model && g.model.btts != null ? g.model.btts : null),
  // Kalshi's own BTTS figure: the mid of a readable book (none on a dead one)
  bttsk: (g) => (g.btts && g.btts.mid != null ? g.btts.mid : null),
};
function _soccerOrder(games, key) {
  // the Kalshi (Eastern) date first, then the kickoff: a late kickoff is the
  // next day in UTC, and ordering on it alone split a day's header in two
  const when = (g) => `${g.date || ""}|${g.kickoff || ""}`;
  if (key === "kickoff") return games.slice().sort((a, b) => when(a).localeCompare(when(b)));
  if (key === "league") return games.slice().sort((a, b) => String(a.league).localeCompare(String(b.league)) || when(a).localeCompare(when(b)));
  const f = _soccerKeys[key];
  if (!f) return games;
  return games.slice().sort((a, b) => {
    const x = f(a), y = f(b);
    if (x == null || y == null) return (x == null) - (y == null) || when(a).localeCompare(when(b));
    return (y - x) || when(a).localeCompare(when(b));
  });
}
async function loadSoccer(attempt) {
  attempt = attempt || 0;
  const box = $("soccerResults");
  if (!attempt) box.innerHTML = `<div class="empty">Pricing every Kalshi soccer match - eighty leagues read from Kalshi, two years of results from ESPN, the goals model fitted (~1 min cold, ~20s warm). Auto-refreshes.</div>`;
  try {
    const d = await (await fetch("/api/soccer/board")).json();
    if (d.paused) {                       // sport_pause: nothing to sort, find or build from
      document.querySelectorAll("#tab-soccer .row, #tab-soccer .combomaker, #tab-soccer .sub").forEach((x) => x.classList.add("hidden"));
      box.innerHTML = `<div class="empty">${escapeHtml(d.error)}</div>`;
      return;
    }
    if (d.error) {
      if (attempt < 40) { setTimeout(() => loadSoccer(attempt + 1), 6000); return; }
      box.innerHTML = `<div class="empty">${escapeHtml(d.error)}</div>`;
      return;
    }
    _soccerData = d;
    const sel = $("soccerLeague");
    if (sel && sel.options.length <= 1) {
      sel.innerHTML = `<option value="">every league</option>` + (d.leagues || []).map((l) => `<option value="${escapeHtml(l)}">${escapeHtml(l)}</option>`).join("");
    }
    renderSoccer();
  } catch (e) {
    if (attempt < 40) { setTimeout(() => loadSoccer(attempt + 1), 6000); return; }
    box.innerHTML = `<div class="empty">Soccer board unavailable.</div>`;
  }
}
function _soccerKick(g) {
  // Kalshi's ticker carries the Eastern date; ESPN the kickoff. Show the
  // kickoff in the browser's local time when it is known, else the date.
  if (g.kickoff) {
    const t = new Date(g.kickoff);
    return t.toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  }
  return g.date || "";
}
function soccerGameCard(g) {
  const pct = (v, dp) => (v == null ? "-" : (100 * v).toFixed(dp == null ? 0 : dp) + "%");
  const m = g.model, f = g.fair, dk = g.dk, nd = g.no_dog || {};
  const kx = (side) => (g[side] || {}).kalshi || {};
  const dogName = g.dog ? (g[g.dog].name) : null;
  const favName = g.dog ? (g[g.dog === "home" ? "away" : "home"].name) : null;
  const e = g.espn || {};
  const live = e.state === "in" ? `<span style="color:#e0566a">🔴 ${escapeHtml(e.detail || "live")} · ${escapeHtml(g.home.name)} ${e.home_score}–${e.away_score} ${escapeHtml(g.away.name)}</span> · ` : "";
  const done = e.state === "post" ? `<b>Final: ${escapeHtml(g.home.name)} ${e.home_score}–${e.away_score} ${escapeHtml(g.away.name)}</b> · ` : "";
  // the three-way line: model / Kalshi fair / DraftKings fair
  const row3 = (lbl, p, title) => p ? `<div class="small" title="${escapeHtml(title || "")}"><span style="display:inline-block;width:92px;color:var(--muted)">${lbl}</span> ${escapeHtml(g.home.name)} <b>${pct(p.home)}</b> · tie <b>${pct(p.draw)}</b> · ${escapeHtml(g.away.name)} <b>${pct(p.away)}</b></div>` : "";
  let lead;
  if (!g.quoted && g.book_sum != null) {
    lead = `<div class="pick"><span style="color:var(--muted)">Kalshi's book on this match is empty - the three YES asks add up to ${g.book_sum}¢ for outcomes of which exactly one happens - so there is no price to read and no underdog to pick yet.</span></div>`;
  } else if (!g.quoted) {
    lead = `<div class="pick"><span style="color:var(--muted)">Kalshi has no two-sided quote on this match yet.</span></div>`;
  } else if (m && nd.model_pct != null && nd.live) {
    lead = `<div class="pick">NO on <b>${escapeHtml(dogName)}</b> (the underdog): model <b>${nd.model_pct}%</b> before kick-off · <span class="kmkt">NO ask now <b>${nd.no_ask}¢</b></span> <span class="small" style="color:var(--muted)">· under way or finished: the model knows nothing of the match in progress, so no edge is shown against a live price</span></div>`;
  } else if (m && nd.model_pct != null) {
    // the edge is the headline chance's (soccer.MODEL_WEIGHT): the model
    // lost to the closing market in every league tested, so at weight 0 this
    // is what a bet at the NO ask costs if Kalshi's own price is right
    const edge = nd.edge;
    const cls = edge == null ? "" : (edge >= 0 ? "ev pos" : "ev neg");
    const chance = nd.chance_pct != null ? nd.chance_pct : nd.fair_pct;
    lead = `<div class="pick">NO on <b>${escapeHtml(dogName)}</b> (the underdog): chance <b>${chance != null ? chance + "%" : "-"}</b> it does not win <span class="small" style="color:var(--muted)">(Kalshi's price, de-vigged)</span> · model ${nd.model_pct}% · <span class="kmkt">NO ask <b>${nd.no_ask}¢</b></span>${edge != null ? ` <b class="${cls}" title="the headline chance minus the NO ask minus Kalshi's taker fee (${nd.fee}¢). The headline is Kalshi's own de-vigged price: the model lost to the closing market in every league tested, so its figure is not what this edge reads">${edge >= 0 ? "+" : ""}${edge}</b>` : ""}</div>`;
  } else {
    lead = `<div class="pick">NO on <b>${escapeHtml(dogName)}</b> (the underdog): <span class="kmkt">NO ask <b>${nd.no_ask != null ? nd.no_ask + "¢" : "-"}</b></span>${nd.fair_pct != null ? ` · Kalshi fair ${nd.fair_pct}%` : ""} <span class="small" style="color:var(--muted)">· no model: ${escapeHtml(g.why || "")}</span></div>`;
  }
  const prices = `<div class="small" style="margin-top:3px"><span style="display:inline-block;width:92px;color:var(--muted)">Kalshi YES ask</span> ${escapeHtml(g.home.name)} <b>${kx("home").yes_ask ?? "-"}¢</b> · tie <b>${kx("draw").yes_ask ?? "-"}¢</b> · ${escapeHtml(g.away.name)} <b>${kx("away").yes_ask ?? "-"}¢</b>${g.heavy ? ` <span class="chip" title="the underdog's YES ask is at least ${(_soccerData || {}).heavy_gap || 5}¢ under the tie's">🐶 heavy underdog</span>` : ""}</div>`;
  // both teams to score: Kalshi's own market beside the model's figure. The
  // figure carries no edge -- on held-out matches it did worse than the
  // league's own BTTS rate (research/soccer_btts_validation.py)
  const b = g.btts;
  const bEdge = (v) => (v == null ? "" : ` <b class="${v >= 0 ? "ev pos" : "ev neg"}">${v >= 0 ? "+" : ""}${v}</b>`);
  const bttsHtml = b ? `<div class="small" style="margin-top:3px"><span style="display:inline-block;width:92px;color:var(--muted)">both score</span> Kalshi YES <b>${b.yes_ask ?? "-"}¢</b> · NO <b>${b.no_ask ?? "-"}¢</b>${b.readable ? ` <span style="color:var(--muted)">(mid ${b.mid}%)</span>` : ` <span style="color:var(--muted)">- book too thin to read</span>`}${b.model_pct != null ? ` · model <b>${b.model_pct}%</b> <span style="color:var(--muted);cursor:help" title="the goals model's figure pulled toward the league's own both-teams-score rate: the raw figure was too extreme (said 26%, happened 36%), the recalibrated one beat the league average on 2025 and 2026 held out and is calibrated within about a point. Not yet tested against Kalshi's price - the live record grades that.">ⓘ</span>` : ""}${b.edge_shown ? `${b.edge_yes != null ? ` YES${bEdge(b.edge_yes)}` : ""}${b.edge_no != null ? ` NO${bEdge(b.edge_no)}` : ""}` : (b.model_pct != null ? ` <span style="color:var(--muted)" title="tested on 2025 and 2026 out of sample: worse than the league's own both-teams-score rate, and too extreme both ways (said 26%, happened 36%; said 73%, happened 66%)">- information only: the model's both-teams-score figure did worse than the league average on held-out matches, so no edge is shown</span>` : "")}</div>` : "";
  const weak = (m && m.weak) ? `<div class="small" style="color:#e0a040;margin-top:2px">⚠️ on every held-out week of 2024-2026 the model did worse than this competition's own base rate - read the price, not the edge.</div>` : "";
  const scorelines = m ? `<div class="small" style="color:var(--muted);margin-top:2px">expected goals ${escapeHtml(g.home.name)} <b>${m.exp_home}</b> – <b>${m.exp_away}</b> ${escapeHtml(g.away.name)} · over 2.5 ${pct(m.over25)} · both score ${pct(m.btts)} · likeliest ${(m.scorelines || []).slice(0, 4).map((s) => `${s.score} (${s.pct}%)`).join(", ")}${(m.known && !(m.known.home && m.known.away)) ? ` · <i>${!m.known.home ? escapeHtml(g.home.name) : escapeHtml(g.away.name)} has no results in the fit: rated at the league's average</i>` : ""}</div>` : "";
  // recent form and head-to-head: always shown; whether they move the
  // number is the validation's call (soccer.W_FORM / W_H2H), said beside them
  const fm = m && m.form, hh = m && m.h2h;
  const fchip = (r) => `<span class="chip" title="${escapeHtml(r.date)} · ${escapeHtml(r.comp)}" style="color:${r.res === "W" ? "#4c4" : r.res === "L" ? "#e0566a" : "var(--muted)"}">${r.res} ${r.gf}-${r.ga} ${r.venue === "A" ? "@" : "v"} ${escapeHtml(r.opp)}</span>`;
  const wtxt = (w, mv, what) => w ? `<span style="color:var(--muted)">in the model (weight ${w}): ${escapeHtml(g.home.name)} ${mv.home >= 0 ? "+" : ""}${mv.home} pts · tie ${mv.draw >= 0 ? "+" : ""}${mv.draw} · ${escapeHtml(g.away.name)} ${mv.away >= 0 ? "+" : ""}${mv.away}</span>`
    : `<span style="color:var(--muted)" title="tested on 2025 out of sample by a rule written first; it did not earn a weight (research/reports/soccer_form.md)">for information - ${what} did not improve the model on held-out matches, so it carries no weight</span>`;
  const formHtml = fm && (fm.home.length || fm.away.length) ? `<div class="small" style="margin-top:3px"><span style="display:inline-block;width:92px;color:var(--muted)">form (last 5)</span> ${escapeHtml(g.home.name)} ${fm.home.map(fchip).join(" ") || "-"}<br><span style="display:inline-block;width:92px"></span> ${escapeHtml(g.away.name)} ${fm.away.map(fchip).join(" ") || "-"}<br><span style="display:inline-block;width:92px"></span> ${wtxt(fm.weight, fm.moved, "recent form")}</div>` : "";
  const h2hHtml = hh ? `<div class="small" style="margin-top:3px"><span style="display:inline-block;width:92px;color:var(--muted)">head-to-head</span> ${hh.n ? hh.meetings.map((x) => `<span class="chip" title="${escapeHtml(x.comp)}">${escapeHtml(x.date.slice(0, 7))} ${escapeHtml(x.home)} ${x.hg}-${x.ag} ${escapeHtml(x.away)}</span>`).join(" ") : `<span style="color:var(--muted)">no meeting since ${escapeHtml(String(new Date().getFullYear() - 1))}</span>`}${hh.n ? `<br><span style="display:inline-block;width:92px"></span> ${wtxt(hh.weight, hh.moved, "head-to-head")}` : ""}</div>` : "";
  return `<div class="bbgame nflcard">
    <div class="top"><div>
      <div class="matchup">${escapeHtml(g.home.name)} <span class="small" style="color:var(--muted)">v</span> ${escapeHtml(g.away.name)} <span class="small" style="color:var(--muted)">· ${escapeHtml(g.league)} · ${escapeHtml(_soccerKick(g))}</span></div>
      ${done}${live}${lead}
    </div></div>
    ${row3("Kalshi fair", f, "Kalshi's three YES prices with the overround stripped (bid-ask midpoints) - the card's headline chance: against the closing market the model lost in every league tested")}
    ${row3("model", m ? { home: m.p_home, draw: m.p_draw, away: m.p_away } : null, "the goals model: attack and defence rates from two years of results (goals, and a quarter weight on shots on target), a home advantage per league, the exact scoreline grid. Tested against the closing market (Pinnacle, 24,841 matches, 27 leagues): worse in every league, and no blend with the market helped")}
    ${row3("DraftKings", dk, "DraftKings' three-way line as ESPN shows it, de-vigged - a sharper book's opinion, for reference")}
    ${prices}
    ${bttsHtml}
    ${weak}
    ${scorelines}
    ${formHtml}
    ${h2hHtml}
  </div>`;
}
// The quick combo: N legs for Kalshi's combo builder off the board already
// built (soccer.quick_combo), the owner's today in Mountain time first, by
// the tier rule both quick picks share (combo_engine.quick_tier).
const QUICK_TIER_LBL = { lock: "🔒 lock", "90+": "90%+", "80+": "80%+" };
function _quickBlockedHtml(n, list, what) {
  // the legs the rule refused, so a short slip explains itself
  if (!n) return "";
  return `<div class="small" style="color:var(--muted);margin-top:4px">⛔ ${n} leg${n === 1 ? "" : "s"} Kalshi rates 80%+ blocked: the model and Kalshi are 15+ points apart${n > list.length ? ` (the ${list.length} widest)` : ""}: `
    + list.map((b) => `${escapeHtml(b[what] || b.label)} (model ${b.model_pct}%, Kalshi ${b.kalshi_pct}%)`).join(" · ") + `</div>`;
}
function soccerQuickAll(n) {
  const el = $("soccerQuickN");
  if (el) el.value = n;
  soccerQuick();
}
function _mtDay(iso) {
  // an ISO date as the owner's calendar names it ("Sat Oct 17")
  const d = new Date(`${iso}T12:00:00Z`);
  return isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
}
function _soccerQuickDays(d) {
  // the day menu learns the days that can take a combo leg from each answer
  const s = $("soccerQuickDay");
  if (!s || !d || !d.days) return;
  const cur = s.value;
  s.innerHTML = `<option value="">next up (today first)</option>` + Object.keys(d.days).sort().map((k) =>
    `<option value="${escapeHtml(k)}"${k === cur ? " selected" : ""}>${escapeHtml(_mtDay(k))}${k === d.today ? " (today)" : ""} - ${d.days[k]} matches</option>`).join("");
}
async function soccerQuick() {
  const out = $("soccerQuickOut");
  if (!out) return;
  const n = Math.max(2, Math.min(12, parseInt(($("soccerQuickN") || {}).value, 10) || 4));
  const day = ($("soccerQuickDay") || {}).value || "";
  const btts = ($("soccerQuickBtts") || {}).checked ? 1 : 0;
  out.innerHTML = `<div class="empty">Picking the surest ${n} legs…</div>`;
  let d = null;
  for (let i = 0; i < 20; i++) {
    try {
      const r = await fetch(`/api/soccer/combo?n=${n}&btts=${btts}${day ? `&day=${encodeURIComponent(day)}` : ""}`);
      d = await r.json();
      if (r.status !== 502) break;
    } catch (e) { d = null; }
    await new Promise((res) => setTimeout(res, 6000));
  }
  if (!d) { out.innerHTML = `<div class="empty">Quick combo unavailable.</div>`; return; }
  _soccerQuickDays(d);
  if (d.error) {
    out.innerHTML = `<div class="empty">${escapeHtml(d.error)}${d.n_matches >= 2
      ? ` <a href="#" onclick="event.preventDefault();soccerQuickAll(${d.n_matches})">Pick all ${d.n_matches}</a>` : ""}</div>`
      + _quickBlockedHtml(d.n_blocked, d.blocked || [], "match");
    return;
  }
  const win = (d.window || []).map(_mtDay).join(" + ");
  const where = d.window && d.window.length && d.window[0] === d.today
    ? (d.extended ? `today had too few, so this reaches into ${escapeHtml(win)}` : `from today's matches (${escapeHtml(win)}, Mountain time)`)
    : `${escapeHtml(win)} - nothing left today that can go on a combo`;
  const rows = d.legs.map((l) => `<tr>
      <td><b>${escapeHtml(QUICK_TIER_LBL[l.tier] || l.tier || "")}</b></td>
      <td>${escapeHtml(fmtStartTime(l.kickoff))}</td>
      <td>${escapeHtml(l.match)}<div class="small" style="color:var(--muted)">${escapeHtml(l.league)}</div></td>
      <td><b>${escapeHtml(l.label)}</b><div class="small" style="color:var(--muted)">${escapeHtml(l.side.toUpperCase())} on ${escapeHtml(l.ticker)}</div></td>
      <td style="text-align:right">${l.ask}¢</td>
      <td style="text-align:right">${l.model_pct.toFixed(1)}%</td>
      <td style="text-align:right">${l.kalshi_pct == null ? "-" : l.kalshi_pct.toFixed(1) + "%"}</td></tr>`).join("");
  const ev = d.ev_pct == null ? "" : ` · EV <b style="color:${d.ev_pct >= 0 ? "var(--pos)" : "var(--neg)"}">${d.ev_pct >= 0 ? "+" : ""}${d.ev_pct.toFixed(1)}%</b> by the model`;
  const q = d.quote && d.quote.unquoted && d.quote.unquoted.length
    ? `<div class="small" style="color:var(--muted)">${d.quote.unquoted.length} of ${d.quote.events} legs have no market maker quoting combos yet - Kalshi shows "payout unavailable" until one does (they turn up nearer kickoff).</div>` : "";
  out.innerHTML = `<div style="margin-top:8px">
    <div><b>${d.legs.length} legs</b> · chance all hit <b>${d.prob_pct.toFixed(1)}%</b> <span class="small" style="color:var(--muted)">(the cards' headline chance: Kalshi's price, de-vigged${d.model_prob_pct != null ? `; the model says ${d.model_prob_pct.toFixed(1)}%` : ""})</span> · pays about <b>${d.payout_x.toFixed(2)}×</b> <span class="small" style="color:var(--muted)">(the asks multiply to ${d.asks_x.toFixed(2)}×; Kalshi's one combo fee in)</span>${ev}${d.kelly_pct ? ` · Kelly ${d.kelly_pct.toFixed(1)}%` : ""}</div>
    <div class="small" style="color:var(--muted)">${where}; ${d.n_matches} matches could take a leg.</div>
    <div class="small">${Object.entries(d.tiers || {}).filter(([, k]) => k).map(([t, k]) => `${escapeHtml(QUICK_TIER_LBL[t] || t)} ×${k}`).join(" · ")}</div>
    ${d.ev_ok === false ? `<div class="small" style="color:var(--neg)">-EV by the model at these prices: the slip is the surest legs, not the best value.</div>` : ""}
    ${d.eligibility_known ? "" : `<div class="small" style="color:var(--neg)">Kalshi's list of combo-eligible matches could not be read; a leg here may be one the combo builder refuses.</div>`}
    <table class="small" style="width:100%;margin-top:6px;border-collapse:collapse">
      <tr style="color:var(--muted)"><th style="text-align:left">tier</th><th style="text-align:left">kickoff</th><th style="text-align:left">match</th><th style="text-align:left">leg</th><th style="text-align:right">ask</th><th style="text-align:right">model</th><th style="text-align:right">Kalshi</th></tr>
      ${rows}</table>
    ${_quickBlockedHtml(d.n_blocked, d.blocked || [], "match")}
    ${q}
    <div class="small" style="color:var(--muted);margin-top:4px">A leg's tier is the lower of the model's chance and Kalshi's, so a lock is a lock to both. Kalshi prices a combo by a market maker's quote, usually a little under what the asks multiply to, so read the payout as a ceiling. The model's figures were tested against results, not against Kalshi's prices; the gap between the two columns is the model disagreeing with the market, and the record has not yet said which is right.</div>
  </div>`;
}
function renderSoccer() {
  const d = _soccerData; if (!d) return;
  const heavy = _soccerView === "heavy";
  for (const [id, on] of [["soccerAllBtn", !heavy], ["soccerHeavyBtn", heavy]]) {
    const b = $(id); if (b) b.style.fontWeight = on ? "bold" : "normal";
  }
  const lg = ($("soccerLeague") || {}).value || "";
  const q = (($("soccerFind") || {}).value || "").trim().toLowerCase();
  const modelOnly = !!(($("soccerModelOnly") || {}).checked);
  const bttsOnly = !!(($("soccerBttsOnly") || {}).checked);
  let games = (d.games || []).filter((g) => (!heavy || g.heavy) && (!lg || g.league === lg)
    && (!q || `${g.home.name} ${g.away.name} ${g.league}`.toLowerCase().includes(q)) && (!modelOnly || g.model)
    && (!bttsOnly || g.btts));
  games = _soccerOrder(games, _soccerSortKey);
  const sortLbl = { kickoff: "kickoff", nodog: "the model's chance the underdog does not win", edge: "the model's edge on NO-the-underdog (pre-game only)",
    noask: "the NO ask, cheapest first", gap: "how far the underdog's YES ask sits under the tie's", draw: "the model's tie chance",
    btts: "the model's chance both teams score", bttsk: "Kalshi's both-teams-score price (mid of a readable book)",
    league: "league" }[_soccerSortKey] || "";
  $("soccerBuilt").textContent = d.built_ts ? `built ${agoStr(Math.max(0, Date.now() / 1000 - d.built_ts))}` : "";
  const fit = d.fit || {};
  const bs = d.btts_spread;
  // what the headline chance rests on (research/soccer_market_validation.py)
  const mt = d.market_test;
  const marketNote = mt ? `<div class="small" style="color:#e0a040;margin-top:2px">⚠️ Tested against the closing market (Pinnacle's closing price, ${mt.matches.toLocaleString()} matches in ${mt.leagues} leagues, 2024-2026): the model was worse in every league (2025 by ${mt.worse_2025} log loss a match, 2026 by ${mt.worse_2026}), and no blend with the market helped. So each card's <b>chance</b> is Kalshi's own price, de-vigged, and the edge reads that - what a bet at the ask costs if Kalshi is right. The model's figure is shown beside it; a gap between the two is more often the model's error than Kalshi's. The record keeps grading the model against Kalshi's pre-game price, a thinner market than Pinnacle's close.</div>` : "";
  const bttsNote = d.n_btts ? `<div class="small" style="color:#e0a040;margin-top:2px">⚠️ Both teams to score (${d.n_btts} matches with a Kalshi market): the model's figure is pulled toward each league's own rate - the raw figure was too extreme - and that version beat the league average on 2025 and 2026 held out. It has <b>not</b> been tested against Kalshi's price, and it is flatter than Kalshi's${bs ? ` (spread ${bs.model_sd} points against Kalshi's ${bs.kalshi_sd} over ${bs.n} readable books)` : ""}: its biggest edges sit where Kalshi is most extreme, which is where a flatter model is most likely the one that is wrong. The record grades every figure against Kalshi from here.</div>` : "";
  $("soccerSummary").innerHTML = `<b>${d.n_games}</b> matches on Kalshi · <b>${d.n_model}</b> modelled · <b>${d.n_heavy}</b> heavy underdogs · showing <b>${games.length}</b> · fit: ${(fit.teams || 0).toLocaleString()} teams from ${(fit.n || 0).toLocaleString()} results as of ${fit.asof || "-"} <span style="color:var(--muted)">(half-life ${Math.round(Math.log(2) / (fit.xi || 0.005))} days, ${fit.kappa} matches of shrinkage, ρ ${fit.rho})</span>${_soccerSortKey !== "kickoff" ? ` · <i style="color:var(--muted)">ranked by ${sortLbl}; matches without that figure sit at the bottom</i>` : ""}<div class="small" style="color:var(--muted);margin-top:2px" title="held out, weekly refits: the model's chance that the underdog does not win on heavy-underdog matches, by bucket, against how often it did not">Calibration of the NO-the-underdog figure on held-out heavy underdogs - 2025: ${((d.calibration || {}).heavy || []).map((c) => `said ${(100 * c.pred).toFixed(1)}% → happened ${(100 * c.hit).toFixed(1)}% (n ${c.n.toLocaleString()})`).join(" · ")}; 2026 so far: ${((d.calibration || {}).heavy_2026 || []).map((c) => `${(100 * c.pred).toFixed(1)}% → ${(100 * c.hit).toFixed(1)}%`).join(" · ")}. It ran about a point and a half high in 2025 and within about a point in 2026.</div>${marketNote}${bttsNote}`;
  if (!games.length) {
    $("soccerResults").innerHTML = `<div class="empty">${heavy ? "No heavy underdogs match the filter." : "No matches match the filter."}</div>`;
    return;
  }
  // grouped by the Kalshi (Eastern) date when the order is by kickoff
  let html = "", day = null;
  for (const g of games) {
    if (_soccerSortKey === "kickoff" && g.date !== day) { day = g.date; html += `<div class="small" style="margin:10px 0 4px;color:var(--muted)"><b>${escapeHtml(day)}</b></div>`; }
    html += soccerGameCard(g);
  }
  $("soccerResults").innerHTML = html;
}

// ---- NFL Sleeper-seeded sim (Sim cards / Best ball / Pick 6) ---------------
// ---- College football week board + pick'em + combo maker ------------------
// The NFL week board's twin on /api/cfb/slate. Same card, minus the player
// lines (nothing projects college players game by game), plus the pick'em
// table and the ATS pick at Kalshi's line.
let _cfbWeekData = null;
function initCFB() {
  const sel = $(_cx("cfbWeek"));
  if (sel && !sel.dataset.filled) {
    sel.dataset.filled = "1";
    let opts = "";
    for (let w = 1; w <= 16; w++) opts += `<option value="${w}">Week ${w}</option>`;
    sel.innerHTML = opts;
    sel.addEventListener("change", () => {
      sel.dataset.userSet = "1";
      _cfbWeekData = null;
      $(_cx("cfbWeekResults")).dataset.loaded = "";
      loadCFBWeek(0);
    });
  }
  if (!$(_cx("cfbWeekResults")).dataset.loaded) { $(_cx("cfbWeekResults")).dataset.loaded = "1"; loadCFBWeek(0); }
  renderCFBComboMaker();
}
async function loadCFBWeek(attempt) {
  attempt = attempt || 0;
  const box = $(_cx("cfbWeekResults")), sel = $(_cx("cfbWeek"));
  const userPicked = sel && sel.dataset.userSet;
  const wk = userPicked ? sel.value : 0;
  if (!attempt) box.innerHTML = `<div class="empty">Simulating ${userPicked ? `Week ${wk}` : "the current week"} - every FBS game through the drive engine, priced vs live Kalshi moneylines (~15s). Auto-refreshes.</div>`;
  try {
    const d = await (await fetch(`/api/cfb/slate?week=${wk}`)).json();
    if (d && d.week && sel && !userPicked) sel.value = d.week;
    if (!d || d.error || !(d.games && d.games.length)) {
      // A 502 is the build in flight: poll. A 200 that names the week is the
      // server's answer that the week is empty: show it now, and clear the
      // pick'em and summary so a previous week's table never sits above a
      // "no games" box (the first thing the owner saw on the college tab).
      const settled = d && d.week && !(d.games && d.games.length);
      if (!settled && attempt < 9) { setTimeout(() => loadCFBWeek(attempt + 1), 6000); return; }
      _cfbWeekData = null;
      $(_cx("cfbPickem")).innerHTML = "";
      $(_cx("cfbWeekSummary")).innerHTML = settled ? `Week ${d.week} · no FBS games on the feed` : "";
      box.innerHTML = `<div class="empty">${(d && d.error) || "No games for this week."}</div>`;
      renderCFBComboMaker();
      return;
    }
    _cfbWeekData = d;
    renderCFBWeek();
    loadCfbRecord();
  } catch (e) {
    if (attempt < 9) { setTimeout(() => loadCFBWeek(attempt + 1), 6000); return; }
    box.innerHTML = `<div class="empty">College board unavailable.</div>`;
  }
}
function _cfbMarginTxt(m) {
  if (m == null) return "-";
  return m > 0 ? `home −${m}` : m < 0 ? `away −${(-m).toFixed(1)}` : "pick";
}
function cfbSlateCard(g) {
  const ph = Math.round(g.p_home * 1000) / 10, pa = Math.round(g.p_away * 1000) / 10;
  const kx = g.kalshi || {};
  const ladder = (g.total_ladder || []).slice(0, 4).map((r) =>
    `<span class="chip">O${r.line} <b>${r.over_pct}%</b></span>`).join(" ");
  const sh = g.spread_ladder || {};
  const spreads = ["3", "7", "14"].map((m) =>
    `<span class="chip">${g.home} −${m === "3" ? "2.5" : m === "7" ? "6.5" : "13.5"} <b>${(sh.home || {})[m] ?? "-"}%</b></span>`).join(" ");
  const started = g.state === "in" || g.state === "post";
  const score = started && g.home_score != null
    ? `<span class="small" style="color:var(--muted)">${g.state === "post" ? "final" : "🔴 live"}: ${g.away} ${g.away_score} - ${g.home_score} ${g.home}</span>` : "";
  const divChip = g.division && g.division !== "fbs"
    ? ` <span class="chip" style="font-size:.7rem">${g.division === "cross" ? "FBS vs FCS" : "FCS"}</span>` : "";
  const ats = (g.ats
    ? `<div class="small">ATS at Kalshi's rung: <b>${escapeHtml(g.ats.name)} ${escapeHtml(g.ats.spread || "")}</b> covers <b>${g.ats.pct}%</b>${g.ats.mkt_pct != null ? ` <span style="color:var(--muted)">(market ${g.ats.mkt_pct}%${g.ats.ask != null ? `, ${g.ats.ask}¢` : ""}; its line ${_cfbMarginTxt(g.market_margin)})</span>` : ""}</div>` : "")
    + (g.total
    ? `<div class="small">Kalshi's total ${g.total.line}: over <b>${g.total.mkt_over_pct}%</b>${g.total.ask_over != null ? ` <span style="color:var(--muted)">(over ${g.total.ask_over}¢ · under ${g.total.ask_under != null ? `${g.total.ask_under}¢` : "-"})</span>` : ""} <span style="color:var(--muted)">· no lean: the sim's own total carried no information</span></div>` : "");
  const level = g.market_margin != null
    ? `<div class="small" style="color:var(--muted)">margin: model ${g.model_margin > 0 ? "+" : ""}${g.model_margin} · market ${g.market_margin > 0 ? "+" : ""}${g.market_margin} (${g.market_src}) · blended ${g.fair_margin > 0 ? "+" : ""}${g.fair_margin} (model weight ${Math.round((g.model_weight || 0) * 100)}%)</div>`
    : `<div class="small" style="color:var(--muted)">margin: model ${g.model_margin > 0 ? "+" : ""}${g.model_margin} · no Kalshi line yet</div>`;
  return `<div class="bbgame nflcard">
    <div class="top"><div>
      <div class="matchup">${escapeHtml(g.away_name || g.away)} @ ${escapeHtml(g.home_name || g.home)}${divChip} <span class="small" style="color:var(--muted)">${mtWhen(g.date)}${g.neutral ? " · neutral" : ""}</span> ${score}</div>
      <div class="pick">Pick: <b>${escapeHtml(g.pick.name || g.pick.team)}</b> ${g.pick.pct}% <span class="small" style="color:var(--muted)">(#${g.pick.rank} · ${g.pick.confidence} pts)</span> · total <b>${g.exp_total}</b>${g.exp_total_src === "kalshi" ? ` <span class="small" style="color:var(--muted)">(Kalshi's)</span>` : ""}</div>
    </div></div>
    <div class="nfl-score"><span class="nfl-sc">${g.away} <b>${g.exp_away}</b></span><span class="nfl-scsep">-</span><span class="nfl-sc"><b>${g.exp_home}</b> ${g.home}</span></div>
    <div class="winbar"><div class="fill" style="width:${ph}%"></div>
      <div class="lbl">${g.away} ${pa}% ${_nflEdgeChip(kx.away_cents, g.edge_away)} - ${_nflEdgeChip(kx.home_cents, g.edge_home)} ${ph}% ${g.home}</div></div>
    <div class="small" style="margin:4px 0">${ladder} ${spreads}</div>
    ${level}${ats}
    <div class="small" style="color:var(--muted)">ratings: ${g.home} ${g.rating_home > 0 ? "+" : ""}${g.rating_home} · ${g.away} ${g.rating_away > 0 ? "+" : ""}${g.rating_away}${g.conf_home ? ` · ${escapeHtml(g.conf_home)}` : ""}</div>
  </div>`;
}
function renderCFBPickem(d) {
  const box = $(_cx("cfbPickem"));
  if (!box) return;
  const games = _cfbDivGames(d).filter((g) => g.state !== "post");
  if (!games.length) { box.innerHTML = ""; return; }
  const rows = games.slice().sort((a, b) => a.pick.rank - b.pick.rank).map((g) => {
    const kx = g.kalshi || {};
    const cents = g.pick.team === g.home ? kx.home_cents : kx.away_cents;
    const edge = g.pick.team === g.home ? g.edge_home : g.edge_away;
    const ats = g.ats
      ? `${escapeHtml(g.ats.team)} ${escapeHtml(g.ats.spread || "")} <b>${g.ats.pct}%</b>${g.ats.mkt_pct != null ? ` <span style="color:var(--muted)">(mkt ${g.ats.mkt_pct}%)</span>` : ""}`
      : `<span style="color:var(--muted)">no line</span>`;
    const ou = g.total
      ? `${g.total.line} <span style="color:var(--muted)">(Kalshi: over ${g.total.mkt_over_pct}%)</span>`
      : `<span style="color:var(--muted)">-</span>`;
    return `<tr><td>${g.pick.rank}</td><td><b>${g.pick.confidence}</b></td>
      <td>${escapeHtml(g.away)} @ ${escapeHtml(g.home)}${g.division && g.division !== "fbs" ? ` <span style="color:var(--muted)">${g.division === "cross" ? "·fbs/fcs" : "·fcs"}</span>` : ""}${g.state === "in" ? ' <span class="gg-live">🔴</span>' : ""}</td>
      <td><b>${escapeHtml(g.pick.name || g.pick.team)}</b></td><td>${g.pick.pct}%</td>
      <td>${cents != null ? `${cents}¢` : "-"}${edge != null ? ` <span class="${edge >= 0 ? "ev pos" : "ev neg"}">${edge >= 0 ? "+" : ""}${edge}</span>` : ""}</td>
      <td>${_cfbMarginTxt(g.market_margin)}</td><td>${ats}</td><td>${ou}</td></tr>`;
  }).join("");
  box.innerHTML = `<details class="simdetail" open><summary>🎯 <b>Pick'em</b> - ${games.length} games ranked by confidence</summary>
    <div style="overflow-x:auto"><table class="seasontbl"><thead><tr><th>#</th><th>pts</th><th>game</th><th>pick</th><th>win%</th><th>Kalshi</th><th>line</th><th>ATS pick</th><th>O/U</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="small" style="color:var(--muted);margin-top:4px">pts = confidence-pool points (surest pick gets the most). win% is the blended margin through the ratings' own curve (25% model, 75% Kalshi's line where it has one); Kalshi is the pick's ask with the model's edge beside it. line = the market's own line off its traded rungs. ATS = who covers at the rung Kalshi books nearest that line, read off the simulated margins (centred on the blended margin), with the market's own cover chance beside it; O/U = Kalshi's own total -- the sim's total carried no information, so there is no lean. Early in the season the ratings are a regressed prior, so treat a big ATS lean on an underdog as the model's opinion, not a given.</div>
  </details>`;
}
// Which division's tab is open. One build carries both, so the tab is a
// filter over the same board rather than a second fetch. A cross-division
// buy game belongs to both tabs: it is an FBS team's game and an FCS team's
// game, and hiding it from either would lose a card that is really there.
let cfbDivFilter = "fbs";
// FBS and FCS each have their OWN section in the page -- their own board,
// pick'em, record, slip ledger and combo maker -- so nothing of one division
// sits in the other's tab. The renderers are shared, and `_cx` points them at
// the open division's copy of an element ("cfbPickem" -> "fcsPickem"). The
// board payload behind both is one build, so the second tab costs a render.
function _cx(id) { return cfbDivFilter === "fcs" ? id.replace(/^cfb/, "fcs") : id; }
function _cfbDivGames(d) {
  const gs = d.games || [];
  if (cfbDivFilter === "fcs") return gs.filter((g) => (g.division || "fbs") !== "fbs");
  return gs.filter((g) => (g.division || "fbs") !== "fcs");
}
function renderCFBWeek() {
  const d = _cfbWeekData; if (!d) return;
  const mine = _cfbDivGames(d);
  const cross = mine.filter((g) => g.division === "cross").length;
  const own = mine.length - cross;
  const lbl = cfbDivFilter === "fcs" ? "FCS" : "FBS";
  $(_cx("cfbWeekSummary")).innerHTML = `<b>${mine.length}</b> ${lbl} games (<b>${own}</b> all-${lbl}, <b>${cross}</b> against ${cfbDivFilter === "fcs" ? "FBS" : "FCS"}) · Week ${d.week} · ${(d.n_sims || 0).toLocaleString()} sims/game · ratings: ${escapeHtml(d.ratings || "")} (${d.games_played || 0} games played) · <i style="color:var(--muted)">${d.stale ? "⚠ " : ""}${escapeHtml(d.note || "")}</i>`;
  renderCFBPickem(d);
  $(_cx("cfbWeekResults")).innerHTML = _cfbDivGames(d).map(cfbSlateCard).join("");
  if (!document.querySelector("#" + _cx("cfbComboMaker") + " .gamegrid")) renderCFBComboMaker();
}
// One book of the college record on a line: W-L, fee-in ROI at the entry
// price, the edge-filtered ROI (bets you'd actually place), CLV, Brier.
function _cfbBookHtml(r, what) {
  if (!r || !r.graded) return `<span style="color:var(--muted)">${r && r.pending ? `${r.pending} ${what} awaiting results` : `no ${what} recorded yet`}</span>`;
  const pct = (v) => (v >= 0 ? "+" : "") + v + "%";
  let s = `<b>${r.wins}-${r.losses}</b> (${r.accuracy_pct}%)`;
  if (r.roi_pct != null) s += ` · ROI <b class="${r.roi_pct >= 0 ? "ev pos" : "ev neg"}">${pct(r.roi_pct)}</b>`;
  if (r.roi_edge_pct != null) s += ` · edge bets (≥${r.edge_threshold}¢) <b class="${r.roi_edge_pct >= 0 ? "ev pos" : "ev neg"}">${pct(r.roi_edge_pct)}</b> <span style="color:var(--muted)">(${r.edge_bets})</span>`;
  if (r.clv_avg != null) s += ` · CLV <b class="${r.clv_avg >= 0 ? "ev pos" : "ev neg"}">${r.clv_avg >= 0 ? "+" : ""}${r.clv_avg}¢</b> <span style="color:var(--muted)">(${r.clv_positive_pct}% beat close)</span>`;
  if (r.brier != null) s += ` · Brier <b style="color:${r.brier < 0.25 ? "#3ad17a" : "#e0566a"}">${r.brier}</b>`;
  if (r.pending) s += ` · ${r.pending} pending`;
  return s;
}
function cfbRecordHtml(d) {
  const reg = d.regular || {}, ats = d.ats || {}, tot = d.totals || {};
  const lean = tot.lean || {}, mk = d.market || {};
  const rows = [];
  rows.push(`<div>Straight up: ${_cfbBookHtml(reg, "picks")}</div>`);
  rows.push(`<div>ATS at Kalshi's rung: ${_cfbBookHtml(ats, "spread picks")}</div>`);
  let t = `<div>Totals at Kalshi's line: ${_cfbBookHtml(tot, "total picks")}`;
  if (lean.n) t += ` <span style="color:var(--muted)">· leaned Over on ${lean.over_pick_pct}% of ${lean.n}${lean.overs_hit_pct != null ? `, Overs hit ${lean.overs_hit_pct}% of ${lean.graded}` : ""}${lean.vs_line_avg != null ? `, model total ${lean.vs_line_avg >= 0 ? "+" : ""}${lean.vs_line_avg} vs the line` : ""}</span>`;
  rows.push(t + `</div>`);
  const vm = mk.vs_market, cr = mk.close, bits = [];
  if (vm && vm.ready) bits.push(`Brier <b>${vm.model_brier}</b> vs the price's <b>${vm.market_brier}</b> on ${vm.n} graded - ${vm.beats_market ? `<b class="ev pos">the model beats the price</b>` : `<span class="ev neg">the price is sharper</span>`}`);
  else if (vm) bits.push(`${vm.n}/30 graded before it can say who was sharper`);
  if (cr && cr.ready) bits.push(`the close moved our way ${cr.toward_pct}% of the time (${cr.n} disagreements)`);
  if (bits.length) rows.push(`<div>Moneyline vs the price: ${bits.join(" · ")}</div>`);
  const ta = reg.totals_accuracy;
  if (ta) rows.push(`<div style="color:var(--muted)">Sim totals: predicted ${ta.predicted_avg} vs actual ${ta.actual_avg} (off by ${ta.mean_abs_error} points avg, bias ${ta.bias >= 0 ? "+" : ""}${ta.bias}, ${ta.n} games)</div>`);
  if (reg.calibration && reg.calibration.length)
    rows.push(`<div style="color:var(--muted)">Calibration ` + reg.calibration.map((b) =>
      `${b.range}: ${b.predicted}→<b style="color:${Math.abs(b.actual - b.predicted) <= 8 ? "#3ad17a" : "var(--muted)"}">${b.actual}%</b>`).join(" · ") + `</div>`);
  const x = d.cross;
  if (x && ((x.regular.graded || 0) + (x.regular.pending || 0)
            + (x.ats.graded || 0) + (x.ats.pending || 0)
            + (x.totals.graded || 0) + (x.totals.pending || 0))) {
    const b = (r) => (r && r.graded ? `${r.wins}-${r.losses}` : (r && r.pending ? `${r.pending} pending` : "-"));
    rows.push(`<div style="margin-top:3px">Buy games <span style="color:var(--muted)">(FBS vs FCS - graded in neither book: the FBS side wins ~86% of them, so they would flatter one record and bury the other)</span>: SU <b>${b(x.regular)}</b> · ATS <b>${b(x.ats)}</b> · O/U <b>${b(x.totals)}</b></div>`);
  }
  const n = (reg.graded || 0) + (ats.graded || 0) + (tot.graded || 0);
  const warn = n < 50 ? `<div class="small" style="color:var(--muted);margin-top:2px">⚠️ ${n} graded so far - W-L is mostly noise until ~100+; watch Brier (&lt;0.25 = real signal), edge-bet ROI and CLV.</div>` : "";
  const dl = cfbDivFilter === "fcs" ? "FCS" : "FBS";
  return `<div><b>🎓 ${dl} model record</b> <span class="small" style="color:var(--muted)">${dl} picks only, graded apart from the other division (they are not one population - an FCS rating is a heavier regressed prior for longer, so pooling would let easy favourites flatter the other book) · pre-game picks only · straight up graded off the finals, spreads and totals off Kalshi's own settlement of the rung it books · ROI is one contract at the entry ask, fees in</span></div>
    <div class="small" style="margin-top:3px">${rows.join("")}</div>${warn}`;
}
async function loadCfbRecord() {
  if (!isOwner()) return;
  loadSlipLog(_cx("cfbSlipLog"), cfbDivFilter === "fcs" ? "cfb_fcs" : "cfb");
  const el = $(_cx("cfbRecord"));
  if (!el) return;
  try {
    const d = await (await fetch(`/api/cfb/record?div=${cfbDivFilter === "fcs" ? "fcs" : "fbs"}`)).json();
    el.innerHTML = cfbRecordHtml(d);
    el.style.display = "";
  } catch (e) { /* ignore */ }
}

// ---- College combo maker: the NFL maker on the college slate ---------------
let cfbComboLegs = 3, cfbComboTarget = 55, cfbComboCap = 0, cfbComboPayout = 0;
let cfbComboObjective = "balanced", cfbComboLegsMode = "prefer";
let cfbComboPayoutMode = "off", cfbComboConn = "or", cfbComboSameGame = true;
let cfbComboGameSel = null;
let cfbQuickN = 4;            // the quick pick's one number
let cfbComboBuilding = false;
function cfbGameGridHtml() {
  const d = _cfbWeekData;
  if (!d || !(d.games || []).length) return "";
  const mine = _cfbDivGames(d);
  const allOn = !cfbComboGameSel || !Object.keys(cfbComboGameSel).length;
  const esc = (s) => (s || "").replace(/'/g, "\\'");
  let cards = `<div class="gg-card gg-all${allOn ? " on" : ""}" onclick="cfbComboAllGames()">ALL<br>GAMES</div>`;
  cards += d.games.map((g) => {
    const key = `${g.away}@${g.home}`;
    const started = g.state === "post" || g.state === "in";
    const sel = cfbComboGameSel ? cfbComboGameSel[key] : undefined;
    const aOn = sel === true || sel === g.away;
    const hOn = sel === true || sel === g.home;
    let when = "";
    try { when = g.date ? `${new Date(g.date).toLocaleDateString("en-US", { weekday: "short", timeZone: "America/Denver" })} ${fmtStartTime(g.date)}` : ""; } catch (e) { when = ""; }
    if (started) {
      return `<div class="gg-card" style="opacity:.4" title="already started - excluded from pre-game combos">
        ${g.state === "in" ? '<span class="gg-live">🔴 LIVE</span>' : ""}
        <span class="gg-team">${escapeHtml(g.away)}</span><span class="gg-vs">@</span><span class="gg-team">${escapeHtml(g.home)}</span>
        <span class="gg-when">${g.state === "post" ? "final" : "live"}</span></div>`;
    }
    return `<div class="gg-card${sel === true ? " on" : ""}" onclick="cfbComboToggleGame('${esc(key)}')" title="${escapeHtml(g.away_name || g.away)} @ ${escapeHtml(g.home_name || g.home)}${when ? ` - ${when}` : ""}">
      <span class="gg-team${aOn ? " on" : ""}" onclick="event.stopPropagation();cfbComboToggleTeam('${esc(key)}','${esc(g.away)}')">${escapeHtml(g.away)}</span>
      <span class="gg-vs">@</span>
      <span class="gg-team${hOn ? " on" : ""}" onclick="event.stopPropagation();cfbComboToggleTeam('${esc(key)}','${esc(g.home)}')">${escapeHtml(g.home)}</span>
      ${when ? `<span class="gg-when">${when}</span>` : ""}
    </div>`;
  }).join("");
  return `<div class="gamegrid">${cards}</div>`;
}
window.cfbComboAllGames = () => { cfbComboGameSel = null; renderCFBComboMaker(); };
window.cfbComboToggleGame = (key) => {
  if (!cfbComboGameSel) cfbComboGameSel = {};
  if (cfbComboGameSel[key] === true) delete cfbComboGameSel[key];
  else cfbComboGameSel[key] = true;
  renderCFBComboMaker();
};
window.cfbComboToggleTeam = (key, team) => {
  if (!cfbComboGameSel) cfbComboGameSel = {};
  if (cfbComboGameSel[key] === team) delete cfbComboGameSel[key];
  else cfbComboGameSel[key] = team;
  renderCFBComboMaker();
};
function cfbComboSelParam() {
  if (!cfbComboGameSel) return "";
  const parts = [];
  for (const k in cfbComboGameSel) {
    const v = cfbComboGameSel[k];
    parts.push(v === true ? k : `${k}:${v}`);
  }
  return parts.join(",");
}
function renderCFBComboMaker() {
  const box = $(_cx("cfbComboMaker"));
  if (!box || cfbComboBuilding) return;
  const prev = (() => { const el = $(_cx("cfbComboOut")); return el ? el.innerHTML : ""; })();
  const sel = (id, opts, cur) => `<select id="${id}" style="width:auto;padding:2px 4px">`
    + opts.map(([v, l]) => `<option value="${v}"${v === cur ? " selected" : ""}>${l}</option>`).join("") + `</select>`;
  box.innerHTML = `<div class="combomaker">
    🎯 <b>Combo maker</b>
    <div style="margin-top:8px;padding:6px 9px;border:1px dashed rgba(91, 140, 255, 0.45);border-radius:9px">⚡ <b>Quick pick</b>
      <input id="${_cx("cfbQuickN")}" type="number" min="2" step="1" value="${cfbQuickN}" style="width:60px"/> legs
      <button class="track-mini primary-mini" style="margin-left:4px" onclick="buildCFBCombo(false, false, true)">Pick my slip</button>
      <div class="small" style="color:var(--muted)">One number, as big as you like: that many <b>moneylines</b>, one per game, filled from the surest down - 🔒 locks (95%+), then 90%+, then 80%+, nothing under - and any game where the ratings model and Kalshi are 15+ points apart is skipped. Games starting next (today in Mountain time first, the next day only if today runs short), only markets Kalshi's combo accepts. Everything else here is ignored.</div>
    </div>
    <div style="margin-top:8px">each leg ≥
      <input id="${_cx("cfbComboTarget")}" type="number" min="20" max="97" value="${cfbComboTarget}" style="width:54px"/>%
      and ≤ <input id="${_cx("cfbComboCap")}" type="number" min="0" max="99" value="${cfbComboCap || ""}" placeholder="-" style="width:54px"/>% likely</div>
    <div class="small" style="margin-top:2px;color:var(--muted)">Leave the ceiling blank for no upper limit. Set one and each ladder walks to the line that lands in the band.</div>
    <div class="small" style="margin-top:6px">goal
      ${sel(_cx("cfbComboObjective"), [["balanced", "⚖️ best odds that aren't -EV"], ["safe", "🛡️ likeliest, any price"], ["value", "💰 best value"]], cfbComboObjective)}
    </div>
    <div class="small" style="margin-top:6px">
      ${sel(_cx("cfbComboLegsMode"), [["prefer", "recommend"], ["require", "require"], ["off", "off"]], cfbComboLegsMode)}
      <input id="${_cx("cfbComboN")}" type="number" min="2" max="30" value="${cfbComboLegs}" style="width:50px"/> legs
      &nbsp;${sel(_cx("cfbComboConn"), [["or", "OR"], ["and", "AND"]], cfbComboConn)}&nbsp;
      ${sel(_cx("cfbComboPayoutMode"), [["off", "off"], ["prefer", "recommend"], ["require", "require"]], cfbComboPayoutMode)}
      reach <input id="${_cx("cfbComboPayout")}" type="number" min="0" step="any" value="${cfbComboPayout}" style="width:60px"/>× payout
    </div>
    <label class="small" style="display:inline-block;margin-top:6px"><input type="checkbox" id="${_cx("cfbComboSameGame")}"${cfbComboSameGame ? " checked" : ""} style="width:auto"/> allow same-game parlays ${lockTag("mixed_parlay")}</label>
    ${cfbGameGridHtml()}
    <div style="margin-top:6px">
      <button class="track-mini primary-mini" onclick="buildCFBCombo()">Build</button>
      <button class="track-mini" style="margin-left:6px" onclick="buildCFBCombo(true)" title="Ignore the settings above and build the likeliest slip that still pays Kalshi's ${MAX_BET_X}× ceiling">🎰 Max bet (${MAX_BET_X}×)</button>
      <button class="track-mini" style="margin-left:6px" onclick="buildCFBCombo(false, true)" title="One input: the payout in the × box above. The maker chooses the leg count, the confidence level and the games on its own.">⚡ Optimal for my ×</button>
    </div>
    <div class="small" style="margin-top:4px">Moneylines and every booked spread and total are candidates. <b>Same-game on</b> may stack correlated legs from one game; off keeps one leg per game.</div>
    <div id="${_cx("cfbComboOut")}"></div>
  </div>`;
  if (prev) { const el = $(_cx("cfbComboOut")); if (el) el.innerHTML = prev; }
}
function cfbQuickAll(n) {
  // the "build with all N" link: the box takes the count, the pick reruns
  const el = $(_cx("cfbQuickN"));
  if (el) el.value = n;
  buildCFBCombo(false, false, true);
}
async function buildCFBCombo(maxBet, optimal, quick) {
  const out = $(_cx("cfbComboOut"));
  if (!out) return;
  const num = (id, dflt) => { const v = parseFloat(($(id) || {}).value); return isNaN(v) ? dflt : v; };
  // no ceiling: the server takes as many as the games left allow
  if (quick) cfbQuickN = Math.max(2, Math.round(num(_cx("cfbQuickN"), 4)));
  cfbComboLegs = Math.max(2, Math.min(12, num(_cx("cfbComboN"), 3)));
  cfbComboTarget = Math.max(20, Math.min(97, num(_cx("cfbComboTarget"), 55)));
  let cap = parseInt(($(_cx("cfbComboCap")) || {}).value, 10);
  cfbComboCap = (isNaN(cap) || cap <= 0) ? 0 : cap;
  cfbComboPayout = num(_cx("cfbComboPayout"), 0);
  if (optimal && !(cfbComboPayout > 1)) {
    out.innerHTML = `<div class="small">⚡ Optimal mode needs the one thing it optimizes for: type the payout you want in the <b>×</b> box (e.g. <b>10</b>), then hit the button again.</div>`;
    return;
  }
  cfbComboObjective = ($(_cx("cfbComboObjective")) || {}).value || "balanced";
  cfbComboLegsMode = ($(_cx("cfbComboLegsMode")) || {}).value || "prefer";
  cfbComboPayoutMode = ($(_cx("cfbComboPayoutMode")) || {}).value || "off";
  cfbComboConn = ($(_cx("cfbComboConn")) || {}).value || "or";
  cfbComboSameGame = !!(($(_cx("cfbComboSameGame")) || {}).checked);
  const wk = (_cfbWeekData && _cfbWeekData.week) || ($(_cx("cfbWeek")) || {}).value || 1;
  out.innerHTML = `<div class="empty">${maxBet
    ? `Searching for the likeliest slip that pays ${MAX_BET_X}×…`
    : optimal ? `Solving for the likeliest slip that pays ${cfbComboPayout}×…`
    : quick ? `Picking the best ${cfbQuickN} legs from the games starting next…`
    : "Reading the week's simulated games and searching combos…"}</div>`;
  // the quick pick sends its one number; the server fixes the rest
  // (one leg per game, exactly N, combo-eligible, the next game day)
  const q = quick ? `week=${wk}&div=${cfbDivFilter === "fcs" ? "fcs" : "fbs"}&legs=${cfbQuickN}&target=50`
    + `&payout=0&objective=${cfbComboObjective}&legs_mode=require&payout_mode=off&conn=or&same_game=0&quick=1`
    : `week=${wk}&div=${cfbDivFilter === "fcs" ? "fcs" : "fbs"}`
    + `&legs=${cfbComboLegs}&target=${cfbComboTarget}`
    + (cfbComboCap ? `&cap=${cfbComboCap}` : "")
    + `&payout=${cfbComboPayout}&objective=${cfbComboObjective}`
    + `&legs_mode=${cfbComboLegsMode}&payout_mode=${cfbComboPayoutMode}`
    + `&conn=${cfbComboConn}&same_game=${cfbComboSameGame ? 1 : 0}`
    + (cfbComboSelParam() ? `&sel=${encodeURIComponent(cfbComboSelParam())}` : "")
    + (maxBet ? "&max_bet=1" : "")
    + (optimal ? "&optimal=1" : "");
  const ptok = "cfb" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  window._comboResume = null;
  cfbComboBuilding = true;
  try {
    const poll = () => fetch(`/api/cfb/parlay?${q}&ptok=${ptok}`).then((r) => r.json());
    let d = null;
    const attach = async () => {
      let misses = 0;
      for (let i = 0; i < 400; i++) {
        try {
          d = await poll();
          if (d && d.offline) {
            if (!document.hidden && ++misses > 8) return false;
          } else {
            misses = 0;
            if (!(d && d.status === "building")) return true;
          }
        } catch (e) {
          if (!document.hidden && ++misses > 8) return false;
        }
        await new Promise((r) => setTimeout(r, 1500));
      }
      return d && d.status !== "building";
    };
    if (!await attach()) {
      const resume = async () => {
        out.innerHTML = `<div class="empty">Reattaching to the build…</div>`;
        cfbComboBuilding = true;
        try {
          if (await attach() && d) { _renderCfbComboResult(d, out); }
          else {
            window._comboResume = resume;
            out.innerHTML = `<div class="empty">Still can't reach the server - <a href="#" onclick="event.preventDefault();_comboResume && _comboResume()">try again</a>.</div>`;
          }
        } finally { cfbComboBuilding = false; }
      };
      window._comboResume = resume;
      out.innerHTML = `<div class="empty">${(d && d.offline) ? "Connection dropped mid-build. The build keeps running on the server - " : "Still building - "}<a href="#" onclick="event.preventDefault();_comboResume && _comboResume()">tap to reattach</a>.</div>`;
      return;
    }
    _renderCfbComboResult(d, out);
  } catch (e) {
    out.innerHTML = `<div class="empty">Combo build failed.</div>`;
  } finally {
    cfbComboBuilding = false;
  }
}
function _renderCfbComboResult(d, out) {
  noteMaxBetCap(d);
  if (d.error === "upgrade_required") { out.innerHTML = upgradeNote(d); return; }
  if (d.error) { out.innerHTML = `<div class="empty">${escapeHtml(d.error)}</div>`; return; }
  if (!d.parlay) {
    out.innerHTML = (d.hint === "building")
      ? `<div class="empty">The week's simulations are still being built - give it ~15s and hit Build again.</div>`
      : (d.hint === "single_game_no_stack")
      ? `<div class="empty">Only <b>${d.n_games_available || 1}</b> game fits your selection, and <b>same-game parlays are off</b>. Tick <b>allow same-game parlays</b>, or pick more games.</div>`
      : (d.hint === "all_started")
      ? `<div class="empty">Every game on this week's board has already kicked off (${d.n_started || "all"} started). Try the next week.</div>`
      : (d.hint === "quick_short")
      ? `<div class="empty">Only <b>${d.n_games_available || 0}</b> game${d.n_games_available === 1 ? "" : "s"} left on this week's board have a moneyline at 80%+ that the ratings model and Kalshi agree on (within 15 points; not started, combo-eligible).${d.n_games_available >= 2
          ? ` <a href="#" onclick="event.preventDefault();cfbQuickAll(${d.n_games_available})">Build with all ${d.n_games_available}</a>, or ask for fewer.` : " Try the next week."}</div>`
        + _quickBlockedHtml((d.quick || {}).n_blocked, (d.quick || {}).blocked || [], "pick")
        + ((d.quick || {}).no_model ? `<div class="small" style="color:var(--neg)">The week's board (the model's own numbers) is still building, so no leg could be checked against Kalshi yet - try again in a minute.</div>` : "")
      : (d.hint === "max_bet_unreachable")
      ? `<div class="empty">No slip on this week's board can pay <b>${d.cap_x || MAX_BET_X}×</b> - every leg needs a real Kalshi quote behind it.</div>`
      : (d.hint === "optimal_unbuildable")
      ? `<div class="empty">Couldn't build anything toward <b>${d.target_payout_x}×</b> - the priced pool is too thin (Kalshi fills the ladders as kickoff approaches).</div>`
      : `<div class="empty">No combo fits those targets on this week's board.${cfbComboCap ? " The band may be too narrow - widen it, or drop the ceiling." : " Try a lower per-leg %."}</div>`;
    return;
  }
  const qk = d.parlay.quick;
  const qlegs = qk ? (d.parlay.groups || []).flatMap((g) => g.legs || []).filter((l) => l.tier) : [];
  const qTable = qlegs.length ? `<table class="small" style="width:100%;border-collapse:collapse;margin-bottom:4px">
      <tr style="color:var(--muted)"><th style="text-align:left">tier</th><th style="text-align:left">pick</th><th style="text-align:right" title="the ratings model's own number, before any blend with Kalshi">model</th><th style="text-align:right" title="Kalshi's moneyline, overround stripped">Kalshi</th><th style="text-align:right">ask</th></tr>
      ${qlegs.map((l) => `<tr><td><b>${escapeHtml(QUICK_TIER_LBL[l.tier] || l.tier)}</b></td><td>${escapeHtml(l.pick)}</td><td style="text-align:right">${l.model_raw_pct}%</td><td style="text-align:right">${l.kalshi_pct}%</td><td style="text-align:right">${l.market_cents == null ? "-" : l.market_cents + "¢"}</td></tr>`).join("")}</table>` : "";
  const qkHtml = qk ? `<div class="small" style="color:var(--muted);margin-bottom:4px">⚡ Quick pick, moneylines only, surest first, from ${qk.window[0] === qk.today
      ? (qk.extended ? `today and ${qk.window.slice(1).map(_mtDay).join(", ")} (today had too few games left)` : `today's games (${_mtDay(qk.today)}, Mountain time)`)
      : `${qk.window.map(_mtDay).join(", ")} - nothing left today`}.${qk.eligibility_known ? "" : " Kalshi's combo-eligible list could not be read, so a leg may be one the combo builder refuses."} A leg's tier is the lower of the model's number and Kalshi's, so a lock is a lock to both.</div>`
    + qTable + _quickBlockedHtml(qk.n_blocked, qk.blocked || [], "pick")
    + (d.parlay.combined_prob_pct != null && d.parlay.combined_prob_pct < 0.1 && d.parlay.fair_payout_x
      ? `<div class="small" style="margin-bottom:4px">Chance all ${d.parlay.n_legs} win: about <b>1 in ${Math.round(d.parlay.fair_payout_x).toLocaleString()}</b> (the card's percentage rounds it to 0).</div>` : "")
    + (qk.legs_to_cap ? `<div class="small" style="color:var(--neg);margin-bottom:4px">⚠️ A Kalshi combo has been measured to pay at most about <b>${qk.cap_x}×</b>. The safest <b>${qk.legs_to_cap}</b> of these legs already multiply past that, so the other ${d.parlay.n_legs - qk.legs_to_cap} add ways to lose without adding payout. Kalshi's combo builder shows what it will actually pay.</div>` : "") : "";
  out.innerHTML = qkHtml + renderMixed(d.parlay)
    + (d.parlay.excluded_started
       ? `<div class="small" style="color:var(--muted);margin-top:4px">🔴 ${d.parlay.excluded_started} game${d.parlay.excluded_started > 1 ? "s" : ""} already under way - excluded (pre-game pricing only).</div>` : "");
}

let _nflSimData = null, _nflSimView = "sim";
// when the list was fetched: a page left open keeps its list, and a list from before a slate's kickoffs kept every
// game on it all day (2026-12-07), so a view opened 15+ minutes later fetches again behind the old one
let _nflSimAt = 0, _nflSimGen = 0;   // _nflSimGen: only the latest request may land (a week change mid-refresh)
function initNFLSim() {
  const sel = $("nflSimWeek");
  if (sel && !sel.dataset.filled) {
    sel.dataset.filled = "1";
    let opts = "";
    for (let w = 1; w <= 18; w++) opts += `<option value="${w}">Week ${w}</option>`;
    sel.innerHTML = opts;
    sel.addEventListener("change", () => { sel.dataset.userSet = "1"; _nflSimData = null; $("nflSimResults").dataset.loaded = ""; loadNFLSim(0); });
  }
  // Same flag the week board and the combo maker use, so the three views of one
  // slate can never end up looking at different season types.
  const pre = $("nflSimPre");
  if (pre && !pre.dataset.wired) {
    pre.dataset.wired = "1";
    pre.addEventListener("change", () => setNflPreseason(pre.checked));
  }
  if (pre) pre.checked = nflPreseason;
  if (_nflSimData) { renderNFLSim(); if (Date.now() - _nflSimAt > 15 * 60e3) loadNFLSim(0, true); return; }
  if (!$("nflSimResults").dataset.loaded) { $("nflSimResults").dataset.loaded = "1"; loadNFLSim(0); }
}
async function loadNFLSim(attempt, quiet) {
  attempt = attempt || 0;
  const gen = ++_nflSimGen;
  // week 0 until the owner picks one: the server takes the first week with games still to play (as the week board)
  const box = $("nflSimResults"), sel = $("nflSimWeek"), userPicked = sel && sel.dataset.userSet;
  const wk = userPicked ? sel.value : 0;
  if (!attempt && !quiet) box.innerHTML = `<div class="empty">Simulating ${userPicked ? `Week ${wk}` : "the current week"} in the background - ${nflPreseason ? "measured preseason usage" : "Sleeper projections"} + correlated game sims (~10s). Auto-refreshes.</div>`;
  try {
    const d = await (await fetch(`/api/nfl/sim?week=${wk}${nflPreQuery()}`)).json();
    if (gen !== _nflSimGen) return;          // a newer request (another week, a retry) owns the view
    if (d.error || !(d.games && d.games.length)) {
      if (quiet && _nflSimData) return;      // a background refresh that missed keeps the list on screen
      if (attempt < 9) { setTimeout(() => { if (gen === _nflSimGen) loadNFLSim(attempt + 1); }, 6000); return; }
      box.innerHTML = `<div class="empty">${d.error || d.note || "No sim available."}</div>`;
      return;
    }
    if (d.week && sel && !userPicked) sel.value = d.week;   // reflect the auto pick
    _nflSimData = d;
    _nflSimAt = Date.now();
    renderNFLSim();
  } catch (e) {
    if (gen !== _nflSimGen || (quiet && _nflSimData)) return;
    if (attempt < 9) { setTimeout(() => { if (gen === _nflSimGen) loadNFLSim(attempt + 1); }, 6000); return; }
    box.innerHTML = `<div class="empty">NFL sim unavailable.</div>`;
  }
}
// The week board (nfl_dfs_sim.simulate_game, a continuous model) measured against 257 real games, 2025
// weeks 1-12 and 2026 weeks 1-5 (research/reports/nfl_discrete_alloc.md; figures from
// research/data/nfl_discrete_alloc_eval.json -- the prop text is pick6_ledger.WEEK_BOARD_CAVEAT word for
// word, the card text reads its "card" block: the board's OWN floor / ceiling / boom). Labels only: every
// figure on these views is unchanged. Guard P15 holds the wording to the JSON.
const NFL_WEEK_PROP_CAVEAT = "From the week board's continuous model, measured overconfident: against 257 real 2025-26 games its spreads run too narrow (real variance 3.4-4.4x its own for receptions, receiving and rushing yards; passing yards 0.88x), so its More / Less figures are too extreme (research/reports/nfl_discrete_alloc.md).";
const NFL_WEEK_CARD_CAVEAT = "From the week board's continuous model, measured overconfident: against 257 real 2025-26 games, 37.5% of real DraftKings scores fell under its floor and 19.3% over its ceiling (10% each if calibrated), and a boom game came 22.5% of the time against 11.7% shown (research/reports/nfl_discrete_alloc.md).";
function _nflWeekCaveat(text) {
  return `<div class="small nfl-week-caveat" style="color:var(--muted);margin:2px 0 8px">${escapeHtml(text)}</div>`;
}
function renderNFLSim() {
  const d = _nflSimData; if (!d) return;
  $("nflSimSummary").innerHTML = `Week ${d.week} · <b>${d.n_games}</b> games · ${nf(d.n_sims)} sims each. <i style="color:var(--muted)">${d.note}</i>${nflProjLine(d)}`;
  if (_nflSimView === "best") return renderNFLBest(d);
  if (_nflSimView === "pick6") return renderNFLPick6(d);
  renderNFLSimCards(d);
}
function renderNFLSimCards(d) {
  $("nflSimResults").innerHTML = _nflWeekCaveat(NFL_WEEK_CARD_CAVEAT) + d.games.map((g) => {
    const rows = g.players.slice(0, 12).map((p) => `<div class="nfl-simrow">
      <span class="nfl-srpos">${p.pos}</span>
      <span class="nfl-srname">${p.name} <span class="small" style="color:var(--faint)">${p.team}${p.opp ? " v " + p.opp : ""}</span></span>
      <span class="nfl-srnum">proj <b>${p.proj_pts}</b></span>
      <span class="nfl-srnum">floor ${p.floor}</span>
      <span class="nfl-srnum">ceil <b class="ev pos">${p.ceiling}</b></span>
      <span class="nfl-srnum">boom ${p.boom_pct}%</span></div>`).join("");
    return `<div class="bbgame nflcard"><div class="matchup" style="margin-bottom:6px">${g.label} <span class="small" style="color:var(--muted)">${nf(g.n_sims)} sims</span></div>${rows}</div>`;
  }).join("");
}
function renderNFLBest(d) {
  const adp = (p) => p.adp != null ? `<span class="small" style="color:var(--faint)" title="our draft-board rank (model value blended toward Sleeper consensus)">#${p.adp}</span>` : "";
  const rows = d.ceilings.slice(0, 40).map((p, i) => `<div class="futrow nflbestrow">
      <span class="fr-rank">${i + 1}</span>
      <span class="fr-team">${p.pos} ${p.name} <span class="small" style="color:var(--muted)">${p.team} · ${p.matchup}</span> ${adp(p)}</span>
      <span class="fr-num">${p.proj_pts}</span>
      <span class="fr-num"><b class="ev pos">${p.ceiling}</b></span>
      <span class="fr-num">${p.boom_pct}%</span></div>`).join("");
  const stacks = (d.stacks || []).slice(0, 8).map((s) => `<div class="nfl-stack">
      <b>${s.team}</b> ${s.qb} <span style="color:var(--faint)">+</span> ${s.receivers.join(" + ")}
      <span class="nfl-stnum">combined ceiling <b class="ev pos">${s.combined_ceiling}</b></span>
      <span class="small" style="color:var(--muted)">QB↔WR corr ${s.qb_wr_corr}</span></div>`).join("");
  $("nflSimResults").innerHTML =
    `<div class="small" style="margin:2px 0 6px"><b>🥇 Ceiling board</b> - best-ball values the 90th-percentile game. ${d.has_adp ? "ADP = your Sleeper consensus rank." : ""} <span style="color:var(--muted)">One week's ceiling list from the week board, for drafting. Vigil has no season-long best-ball tracker: no standings, advancement, playoff-week scoring or tiebreakers.</span></div>
     ${_nflWeekCaveat(NFL_WEEK_CARD_CAVEAT)}
     <div class="futrow nflbestrow rchead"><span class="fr-rank">#</span><span class="fr-team">Player</span><span class="fr-num">proj</span><span class="fr-num">ceil</span><span class="fr-num">boom</span></div>
     ${rows}
     <div class="small" style="margin:14px 0 6px"><b>🔗 Top stacks</b> - a QB + his two best pass-catchers, combined 90th-percentile ceiling (the correlation is why stacking wins best ball).</div>
     ${stacks}`;
}
// The Pick 6 list (2026-11-29, the owner): highest modeled chance first, the 50 strongest, and a game drops out
// once it has kicked off (the route marks each prop `started` off ESPN's schedule; unknown stays). A stat filter
// keeps the lowest-variance stat from being the whole list once it is sorted by the figure alone.
let _nflP6Stat = "";
// "tested": the share of the week board's calls like a row's that hit in its 257-game test (pick6_ledger.tested_rate,
// the route's `tested`); the owner can sort by it -- the figure itself never moves (2026-11-29)
let _nflP6Sort = "vigil";
const _NFL_P6_TESTED_NOTE = "Tested = how often the week board's calls like this one hit in a 257-game test (2025-26): Higher picks on receptions and yards ran well under their figure, Lower picks near or above it, passing yards about right. Your figure is unchanged.";
// The deep sim beside a row (2026-12-07, the owner: "Show me what the simulator says ... what this mega deep Sim says
// over sleeper"): the game viewer's 5,000 pre-game games of the matchup, read at the row's own line -- its chance of
// the row's side, its median and mean. Shown beside the figure, never in it: its player numbers are untested.
const _NFL_P6_DEEP_NOTE = "Deep sim = the play-by-play engine's 5,000 pre-game simulations of the matchup (the game viewer's), read at each row's line: its chance of the row's side, its median and its mean. A second opinion, not the figure: its player numbers have never been tested against real games, and they can disagree with the week board (Sleeper's line) by a lot.";
function _nflP6Deep(p) {
  const dp = p.deep;
  if (!dp || dp.p_side == null) return "";
  // the shown figure decides the colour: 49.6 reads "50%", never "50% · leans the other side"
  const pct = Math.round(Number(dp.p_side));
  const against = pct < 50;
  // when the simulation was built: with the PC off a file refreshes only when the game's viewer is opened, so a
  // Sunday list can read a Wednesday simulation (an Opus review)
  const built = dp.built_ts ? mtStamp(dp.built_ts) : "";
  return `<span class="p6deep${against ? " p6deep-against" : ""}" title="the deep engine's ${Number(dp.n || 0).toLocaleString()} pre-game simulations of this game, read at ${escapeHtml(p.line)}${built ? `, built ${escapeHtml(built)}` : ""}">Deep sim: ${escapeHtml(p.side)} ${pct}% · median ${escapeHtml(dp.median)} · mean ${escapeHtml(dp.mean)}${against ? " · leans the other side" : ""}${built ? ` · sim built ${escapeHtml(built)}` : ""}</span>`;
}
// The games on the list, ticked on or off (2026-12-07, the owner: "a team picker ... just the dal sea game tonight and
// next Sunday's games ... completely taking over the board. Make it just like the battle Royale one"): every game on
// the list starts ticked; an unticked game's props are left out. Kept per season and week, in this browser only, so a
// game unticked this week never hides a later week's rematch; a browser that refuses storage keeps it for the visit.
let _nflP6Off = null;          // {key: "<season>-<week>[-pre]", off: [matchup, ...]}: one week remembered
let _nflP6GamesOpen = true;
function _nflP6OffFor(d) {
  const key = `${d.season || ""}-${d.week || ""}${d.preseason ? "-pre" : ""}`;
  if (!_nflP6Off || _nflP6Off.key !== key) {   // a new visit or another week: the stored week's ticks, if it is this one
    let got = null;
    try { got = JSON.parse(localStorage.getItem("vigil.nflP6Off") || "null"); } catch (e) { got = null; }
    _nflP6Off = got && got.key === key && Array.isArray(got.off) ? got : { key, off: [] };
  }
  return _nflP6Off;
}
function _nflP6OffSave() {
  try { localStorage.setItem("vigil.nflP6Off", JSON.stringify(_nflP6Off)); } catch (e) { /* kept for this visit only */ }
}
function renderNFLPick6(d) {
  const all = d.props || [];
  if (!all.length) { $("nflSimResults").innerHTML = `<div class="empty">No prop leans this week.</div>`; return; }
  // started: the route's mark when it was fetched, or the game's kickoff by this page's clock (a list fetched before
  // a kickoff hides that game once it starts)
  const nowS = Date.now() / 1000;
  const live = all.filter((p) => p.started !== true && !(p.kickoff != null && nowS >= p.kickoff));
  const gone = all.length - live.length;
  if (!live.length) { $("nflSimResults").innerHTML = `<div class="empty">Every game this week has kicked off: nothing left to pick (${gone} props hidden).</div>`; return; }
  const gameOf = (p) => p.matchup || "?";
  const perGame = {};
  live.forEach((p) => { perGame[gameOf(p)] = (perGame[gameOf(p)] || 0) + 1; });
  const games = Object.keys(perGame).sort();
  const gst = _nflP6OffFor(d);
  const off = new Set(gst.off.filter((g) => perGame[g]));
  const ticked = live.filter((p) => !off.has(gameOf(p)));
  const leftOut = live.length - ticked.length;
  const stats = [...new Set(ticked.map((p) => p.stat))];
  // the chosen stat is KEPT while the ticked games lack it (None, then a tick, used to clear it): applied only when
  // one of them carries it (an Opus review)
  const statOn = stats.includes(_nflP6Stat) ? _nflP6Stat : "";
  // Pick6 takes one pick a player (the owner, 2026-11-29): his best prop only, by the chosen sort
  const seen = new Set();
  const key = (p) => (_nflP6Sort === "tested" ? (p.tested == null ? -1 : p.tested) : p.prob);
  const shown = ticked.filter((p) => !statOn || p.stat === statOn).sort((a, b) => key(b) - key(a) || b.prob - a.prob)
    .filter((p) => { const k = p.player + "|" + p.team; if (seen.has(k)) return false; seen.add(k); return true; }).slice(0, 50);
  const gameBox = `<details id="nflP6Games" class="small" style="margin:0 0 6px"${_nflP6GamesOpen ? " open" : ""}><summary><b>Games</b> (${games.length - off.size} of ${games.length} ticked): untick a game to leave its props out</summary>
     <div style="margin:4px 0;line-height:1.9"><button type="button" class="track-mini" style="min-height:32px" data-p6games="all">All</button> <button type="button" class="track-mini" style="min-height:32px" data-p6games="none">None</button>
     ${games.map((g) => `<label class="small" style="display:inline-flex;align-items:center;gap:4px;margin-left:8px;white-space:nowrap"><input type="checkbox" data-p6game="${escapeHtml(g)}"${off.has(g) ? "" : " checked"}/> ${escapeHtml(g)} <span style="color:var(--muted)" title="props on the list from this game">(${perGame[g]})</span></label>`).join("")}</div></details>`;
  const rows = shown.map((p) => `<div class="p6row p6row-nfl" style="cursor:default">
      <span class="p6side ${p.side === "More" ? "more" : "less"}">${escapeHtml(p.side)} ${escapeHtml(p.line)}</span>
      <span class="p6name">${escapeHtml(p.player)} <span class="p6stat">${escapeHtml(p.stat)} · ${escapeHtml(p.team)}${p.rec && p.rec.n && typeof p6qRecText === "function" ? ` · <span class="p6rec">${escapeHtml(p6qRecText(p.side, p.line, p.rec))}</span>` : ""}</span>${_nflP6Deep(p)}</span>
      <span class="p6game">${escapeHtml(p.matchup)}</span>
      <span class="p6prob"><b>${p.prob}%</b>${p.tested != null ? `<span class="p6tested" title="how often calls like this hit in the 257-game test">tested ${Number(p.tested).toFixed(0)}%</span>` : ""}<span class="p6proj">proj ${escapeHtml(p.proj)}</span></span></div>`).join("");
  const pick = `<select id="nflP6Stat" aria-label="prop type"><option value="">Every prop</option>${stats.map((s) =>
    `<option value="${escapeHtml(s)}"${s === statOn ? " selected" : ""}>${escapeHtml(s)}</option>`).join("")}</select>`;
  $("nflSimResults").innerHTML =
    `<div class="small" style="margin:2px 0 8px">More/Less on each prop from the week board's game sim (yards &amp; receptions). DK &amp; PrizePicks set the line - take ours where it clears theirs. <b>Each row is that prop on its own.</b> Vigil does not combine your picks: props from one game move together, so an entry's chance is not the product of its rows (and the week board's teammates run more correlated than real ones, nfl_wb_dist).</div>
     ${_nflWeekCaveat(NFL_WEEK_PROP_CAVEAT)}
     ${gameBox}
     <div class="row" style="gap:8px;align-items:center;margin:0 0 6px;flex-wrap:wrap">${pick}<select id="nflP6Sort" aria-label="sort"><option value="vigil"${_nflP6Sort === "vigil" ? " selected" : ""}>Sort: Vigil's %</option><option value="tested"${_nflP6Sort === "tested" ? " selected" : ""}>Sort: tested hit rate</option></select><span class="small">${_nflP6Sort === "tested" ? "Highest tested hit rate first" : "Highest modeled chance first"}, one pick a player (his best: Pick6 takes one), the top ${shown.length}${gone ? ` · ${gone} props on games already kicked off are hidden` : ""}${leftOut ? ` · ${leftOut} props on unticked games left out` : ""}</span></div>
     <div class="small" style="color:var(--muted);margin:0 0 6px">${escapeHtml(_NFL_P6_TESTED_NOTE)}</div>
     ${shown.some((p) => p.deep) ? `<div class="small" style="color:var(--muted);margin:0 0 6px">${escapeHtml(_NFL_P6_DEEP_NOTE)}</div>` : ""}
     <div class="p6list">${rows || `<div class="empty">No game ticked: tick one above.</div>`}</div>`;
  $("nflP6Stat").addEventListener("change", (ev) => { _nflP6Stat = ev.target.value; renderNFLPick6(d); });
  $("nflP6Sort").addEventListener("change", (ev) => { _nflP6Sort = ev.target.value; renderNFLPick6(d); });
  const gb = $("nflP6Games");
  gb.addEventListener("toggle", () => { _nflP6GamesOpen = !!gb.open; });
  gb.addEventListener("change", (ev) => {
    const g = ev.target && ev.target.dataset ? ev.target.dataset.p6game : null;
    if (g == null) return;
    const s = new Set(gst.off);
    if (ev.target.checked) s.delete(g); else s.add(g);
    gst.off = [...s];
    _nflP6OffSave();
    renderNFLPick6(d);
  });
  gb.addEventListener("click", (ev) => {
    const a = ev.target && ev.target.dataset ? ev.target.dataset.p6games : null;
    if (!a) return;
    ev.preventDefault();
    gst.off = a === "none" ? games.slice() : [];
    _nflP6OffSave();
    renderNFLPick6(d);
  });
}
async function loadNFL() {
  try {
    const r = await fetch("/api/pro/nfl");
    if (r.status === 202) {       // projection warming up - poll until ready
      $("nflResults").innerHTML = `<div class="empty">Projecting the season (4,000 simulations)… this takes ~30s on a cold start.</div>`;
      if (!_nflPoll) _nflPoll = setInterval(loadNFL, 8000);
      return;
    }
    const d = await r.json();
    if (d.error) { $("nflResults").innerHTML = `<div class="empty">${d.error}</div>`; return; }
    if (_nflPoll) { clearInterval(_nflPoll); _nflPoll = null; }
    _nflData = d;
    renderNFL();
  } catch (e) { $("nflResults").innerHTML = `<div class="empty">Failed to load.</div>`; }
}
function _nflOut(t) {  // small note of who's out / rookies driving the roster modifier
  const outs = (t.out_list || []).filter((o) => o.reason === "suspended" || o.reason === "injured");
  if (!outs.length) return "";
  return ` <span class="small" style="color:var(--neg)" title="${outs.map((o) => o.pos + " " + o.name + " (" + o.reason + ")").join(", ")}">▾${outs.length} out</span>`;
}
function _nflQB(t) {
  const q = t.qb;
  if (!q || !q.starter) return "";
  const cls = q.adj >= 0.8 ? "ev pos" : q.adj <= -0.8 ? "ev neg" : "";
  const tag = q.unproven ? " (unproven)" : q.changed ? " (new)" : "";
  const tip = `Projected starter: ${q.starter}${tag} - last-season efficiency ${q.score} vs league ${q.lg_avg}` +
    (q.changed ? `; replaces a ${q.prev_score} passer` : "") +
    `. QB rating adjustment ${q.adj >= 0 ? "+" : ""}${q.adj} pts/gm.`;
  return `<span class="small" style="display:block;color:var(--muted)" title="${tip}">QB ${q.starter}${tag}${q.adj ? ` <b class="${cls}">${q.adj >= 0 ? "+" : ""}${q.adj}</b>` : ""}</span>`;
}
function renderNFL() {
  const d = _nflData; if (!d) return;
  const age = d.age_sec != null ? `updated ${agoStr(d.age_sec)} · ` : "";
  $("nflSummary").innerHTML = `Simulated <b>${(d.n_sims || 0).toLocaleString()}</b> seasons · prior-year point differential (regressed) + <b>projected-starter QB layer</b> (efficiency + QB-change swings) + live roster availability from ESPN. <span style="color:var(--muted)">${age}refreshes nightly. 🏆 = franchise Super Bowl titles ${d.titles_asof || ""} - shown for context, never used in the model (a 1975 ring predicts nothing).</span> <button class="track-mini" onclick="rerunPro('nfl')">↻ rerun</button>`;
  if (_nflSub === "wins") return renderNFLWins(d);
  const rows = d.teams.map((t, i) => `<div class="futrow nflrow">
      <span class="fr-rank">${i + 1}</span>
      <span class="fr-team">${t.name}${t.titles ? ` <span class="small" title="franchise Super Bowl titles ${d.titles_asof || ""} (display only)">🏆${t.titles}</span>` : ""} <span class="small" style="color:var(--muted)">${(t.division || "").replace(/^(AFC|NFC) /, "$1 ")}</span>${_nflOut(t)}${_nflQB(t)}</span>
      <span class="fr-num">${t.champ_pct}%</span>
      <span class="fr-num">${t.conf_pct}%</span>
      <span class="fr-num">${t.division_pct}%</span>
      <span class="fr-num">${t.playoff_pct}%</span>
      <span class="fr-num">${t.proj_wins}</span>
      <span class="fr-num small" style="color:var(--muted)">${t.prior}</span></div>`).join("");
  $("nflResults").innerHTML = `
    <div class="futrow nflrow rchead"><span class="fr-rank">#</span><span class="fr-team">Team</span>
      <span class="fr-num">SB</span><span class="fr-num">Conf</span><span class="fr-num">Div</span>
      <span class="fr-num">Playoff</span><span class="fr-num">Proj W</span><span class="fr-num">'25</span></div>
    ${rows}
    <div class="small" style="color:var(--muted);margin-top:8px">Super Bowl / conference / division markets light up here once Kalshi opens them. Win-total edges are live now - see the Win totals tab.</div>`;
}
function renderNFLWins(d) {
  // Teams with win-total markets, sorted by the biggest available edge.
  const teams = d.teams.filter((t) => (t.markets || {}).win_totals && t.markets.win_totals.length);
  if (!teams.length) { $("nflResults").innerHTML = `<div class="empty">No win-total markets matched right now.</div>`; return; }
  const rows = teams.map((t) => {
    const cells = t.markets.win_totals.map((w) => {
      const ec = w.edge == null ? "" : (w.edge >= 0 ? "pos" : "neg");
      return `<span class="nflwt ${ec}" title="model ${w.model}% vs ${w.cents}¢">${w.line}+ <b>${w.edge >= 0 ? "+" : ""}${w.edge == null ? "-" : w.edge}</b></span>`;
    }).join("");
    return `<div class="nflwtrow"><div class="nflwt-team"><b>${t.name}</b> <span class="small" style="color:var(--muted)">proj ${t.proj_wins}W</span></div><div class="nflwt-lines">${cells}</div></div>`;
  });
  $("nflResults").innerHTML = `<div class="small" style="color:var(--muted);margin-bottom:6px">Each chip = win-total line: <b>edge</b> (model% − Kalshi ¢). Green = model likes the over.</div>${rows.join("")}`;
}
async function rerunPro(lg) {
  try { await fetch(`/api/sim/rerun?sport=${lg}`, { method: "POST" }); } catch (e) {}
  $("nflResults").innerHTML = `<div class="empty">Rerun started - reloading shortly…</div>`;
  setTimeout(loadNFL, 6000);
}

// ---- UFC ----
let _ufcData = null, _ufcPoll = null;
function initUFC() {
  if (!$("ufcResults").dataset.loaded) { $("ufcResults").dataset.loaded = "1"; loadUFC(); }
}
async function loadUFC() {
  try {
    const r = await fetch("/api/ufc");
    if (r.status === 202) {
      $("ufcResults").innerHTML = `<div class="empty">Rating every fighter from their fight history & simulating the card… ~1 min on a cold start.</div>`;
      if (!_ufcPoll) _ufcPoll = setInterval(loadUFC, 8000);
      return;
    }
    const d = await r.json();
    if (d.paused) {                       // sport_pause: the slips' old record stays, nothing new is built
      if (_ufcPoll) { clearInterval(_ufcPoll); _ufcPoll = null; }
      for (const id of ["ufcResults", "ufcComboMaker"]) $(id).innerHTML = `<div class="empty">${escapeHtml(d.error)}</div>`;
      loadUfcWall();
      return;
    }
    if (d.error) { $("ufcResults").innerHTML = `<div class="empty">${d.error}</div>`; return; }
    if (_ufcPoll) { clearInterval(_ufcPoll); _ufcPoll = null; }
    _ufcData = d;
    renderUFC();
  } catch (e) { $("ufcResults").innerHTML = `<div class="empty">Failed to load.</div>`; }
}
function _ufcEdge(e) {
  if (e == null) return "-";
  return `<span class="ev ${e >= 0 ? "pos" : "neg"}">${e >= 0 ? "+" : ""}${e}</span>`;
}
function _ratingChip(f) {
  if (f.rating == null) return "";
  const rc = f.rating >= 60 ? "#3ad17a" : f.rating <= 40 ? "#e0566a" : "var(--muted)";
  const c = f.components || {};
  const tip = [`Power rating (league avg = 50) from our fight-history model - not an Elo.`,
    `Striking ${c.striking}`, `Strike def ${c.str_def}`, `Power/KD ${c.power}`,
    `Finishing ${c.finishing}`, `Takedowns ${c.takedowns}`, `TD def ${c.td_def}`,
    `Durability ${c.durability}`].join(" • ");
  let flag = "";
  if (f.debut) flag = ` <span class="ufc-debut" title="UFC debut - no Octagon box scores yet. Striking/grappling are league-average estimates; finishing & durability are seeded from the pro record (regional competition is softer than the UFC, so it's shrunk).">⚠️ UFC debut · pro ${f.career_record}</span>`;
  else if (f.defaulted) flag = ` <span class="ufc-debut" title="No fight history at all - a league-average placeholder (rating 50), not a real read">⚠️ no data</span>`;
  else if (f.thin) flag = ` <span class="ufc-debut" title="Few UFC fights - rating shrunk hard toward league average, treat with caution${f.career_record ? "; pro record " + f.career_record : ""}">⚠️ thin${f.career_record ? " · pro " + f.career_record : ""}</span>`;
  return ` <span class="ufc-rating" style="border-color:${rc};color:${rc}" title="${tip}">⚡${f.rating}</span>${flag}`;
}
// The model's share of the HEADLINE as the board SERVED it (ufc_prices.MODEL_WEIGHT,
// 0 since 2026-12-03), never a figure typed into the page: this text named a
// fixed share for months while the board blended at another.
function _ufcWeightTxt() {
  const w = _ufcData && _ufcData.model_weight;
  return w != null ? `${Math.round(w * 100)}%` : "0%";
}
// Where the big number came from (ufc_prices.attach's `headline_src`).
const _UFC_SRC = {
  kalshi: ["Kalshi", "Kalshi's own price: the de-vigged MID of both fighters' two-sided books. The model's weight in this number is 0 until it beats Kalshi in its registered test (300 graded fights, both figures frozen at the same pre-fight moment). No calibration is applied over it."],
  kalshi_wide: ["Kalshi · wide book", "Kalshi's price off the two ASKS, de-vigged: at least one fighter's book is not a usable price yet (no bid and ask within 20c, or nothing traded), so no edge is printed."],
  model: ["model only", "No pre-fight Kalshi price for this fighter (the bout has started, its start time is unknown, Kalshi did not answer, or it lists no market), so this is our fight-history model alone - the number that loses to the closing line."],
};
function _fighterRow(f) {
  // `buy` is Kalshi's YES ask: what a contract costs, a different number from the price's opinion (the mid)
  const px = f.kalshi_cents != null ? `buy ${f.kalshi_cents}¢` : "-";
  // The BIG number is the one the evidence backs: Kalshi's (see _UFC_SRC). The
  // fight-history model lost to the closing line on 1,107 bouts and its
  // held-out blend weight was 0.00, so it rides small beside the headline,
  // labelled for what it is. It used to be the headline itself, which is how
  // "the fighters we pick keep losing": the least trustworthy number on the
  // row was the loudest.
  const headline = f.fair_win != null ? f.fair_win : f.win_pct;
  const src = _UFC_SRC[f.headline_src] || _UFC_SRC.model;
  const tag = ` <span class="small" style="color:var(--muted)" title="${src[1]}">${src[0]}</span>`;
  const fair = f.headline_src === "kalshi" || f.headline_src === "kalshi_wide"
    ? `${tag} <span class="small" style="color:var(--muted)" title="Our fight-history model alone. Against the closing line it loses (log loss 0.68 vs 0.59 on 1,107 bouts), so its weight in the big number is ${_ufcWeightTxt()}. A big gap between this and Kalshi's price is a warning about the model, not a secret edge.">· Vigil model ${f.win_pct}%</span>`
    : tag;
  const recTxt = f.fights > 0
    ? `${f.record} · ${f.fights}f`
    : (f.career_record ? `pro ${f.career_record}` : `${f.record} · ${f.fights}f`);
  // Our pick disagrees with the book on who wins - the picks most likely to be
  // model error rather than edge, so say so on the card instead of hiding it.
  const fade = f.fades_market
    ? ` <span class="ufc-debut" title="Our model favours this fighter but the market has him as the underdog. Disagreeing with a liquid market is where model error shows up first - treat as a flag, not an edge, until the model has graded results behind it.">⚠️ fades the book</span>` : "";
  return `<div class="ufc-fighter">
      <div class="ufc-fname"><b>${escapeHtml(f.name || "")}</b>${_ratingChip(f)}${fade} <span class="small" style="color:var(--muted)">${recTxt}</span></div>
      <div class="ufc-fnums"><span class="ufc-win">${headline}%${fair}</span>
        <span class="fr-num" title="Kalshi's YES ask: what one contract costs">${px}</span><span class="fr-num" title="Kalshi's mid minus the ask: the cost of crossing the spread, so it sits at or under 0. Printed only off a usable two-sided book.">${_ufcEdge(f.edge)}</span>
        <span class="fr-num" title="DraftKings projection / ceiling">DK ${f.proj}<span style="color:var(--muted)">/${f.ceil}</span></span></div>
    </div>`;
}
function renderUFC() {
  const d = _ufcData; if (!d) return;
  // The card's first bell in MOUNTAIN time off ESPN's stamp; `d.date` is the UTC
  // day (a Saturday-evening card reads Sunday) and is only the fallback for a
  // board built before the start rode along.
  const when = d.start ? mtWhen(d.start) : (d.date || "");
  $("ufcSummary").innerHTML = `<b>${escapeHtml(d.event || "Upcoming card")}</b>${when ? " · " + when : ""} · ${d.bouts.length} bouts · the BIG % is <b>Kalshi's price</b>: the de-vigged mid of both fighters' books, with the model's weight at <b>${_ufcWeightTxt()}</b> until it beats Kalshi in its registered test (it lost to the closing line on 1,107 bouts). <b>Vigil model</b> beside it is our fight-history model alone. <b>buy</b> = Kalshi's YES ask. Edge = Kalshi's mid − the ask: the cost of crossing the spread, so it sits at or under 0 - this page no longer prints the model's disagreements with the market as edges. <span class="ufc-rating" style="border-color:var(--muted);color:var(--muted)">⚡</span> = 0-100 power rating (league avg 50; hover for the breakdown). ⚠️ flags no/thin history. A bout that has <b>started</b>, or whose start time is <b>unknown</b>, shows no Kalshi price and no edge.`;
  // No calibration note: the headline is Kalshi's own price and nothing is
  // calibrated over it (the "ufc" calibrator fits the record's model rows).
  const bouts = d.bouts.map((bt) => {
    const m = bt.method || {};
    const methodBar = `<div class="ufc-method">
        <span title="KO/TKO">KO ${m.ko ?? 0}%</span><span title="Submission">SUB ${m.sub ?? 0}%</span><span title="Decision">DEC ${m.dec ?? 0}%</span></div>`;
    const t = bt.start ? fmtStartTime(bt.start) : "";
    const live = bt.started
      ? ` · <span class="ufc-debut" title="This bout's part of the card has begun. Kalshi trades through the fight, so any price now is an in-fight price: none is shown, no edge is printed, and no combo or recipe can take a leg from it.">🔴 started - no pre-fight price</span>`
      : bt.start_unknown
      ? ` · <span class="ufc-debut" title="This board does not carry the bout's start time, so nothing can show the price is still pre-fight: none is shown, no edge is printed, and no combo or recipe takes a leg from it until the time is known.">🕓 start time unknown - no price shown</span>` : "";
    return `<div class="ufc-bout">
        <div class="ufc-bweight">${escapeHtml(bt.weight || "")} · ${bt.rounds || 3} rounds${t ? " · " + t : ""}${live}</div>
        ${_fighterRow(bt.a)}${_fighterRow(bt.b)}
        ${methodBar}
      </div>`;
  }).join("");
  $("ufcResults").innerHTML = bouts;
  renderUFCComboMaker();
  loadUfcWall();
}

// ---- UFC combo maker: the baseball maker on the fight card -----------------
// YES legs only (see ufc_combo.py): a fighter to win, or the fight ending
// before round N. Kalshi takes NO on these markets as a single bet but not
// inside a combo, so there is no side select here -- a NO leg you cannot
// place with the slip is not a leg. No live pricing either (no live engine
// for fights).
const _UFC_PRESET_TABS = [["custom", "⚙️ Custom"], ["fav5", "🥊 5 Favorites"],
  ["fin3", "💥 3 Finishes"], ["ml65", "💰 Winners 65%+"],
  ["rd60", "⏱️ Early finish 60%+"], ["targets", "⚡ 2-10×"]];
const _UFC_TARGET_IDS = ["x2", "x3", "x5", "x10"];
const _UFC_WALL_COLS = [["fav5", "🥊 5 Favorites"], ["fin3", "💥 3 Finishes"],
  ["ml65", "💰 Winners 65%+"], ["rd60", "⏱️ Early finish 60%+"],
  ["x2", "⚡ Pays 2×"], ["x3", "⚡ Pays 3×"], ["x5", "⚡ Pays 5×"], ["x10", "⚡ Pays 10×"]];
const _UFC_TYPES = [["UFC ML", "Fight winner"], ["Rounds", "Ends before round N"]];
let _ufcTypes = new Set();
let ufcComboLegs = 3, ufcComboTarget = 55, ufcComboCap = 0, ufcComboPayout = 0;
// Default goal "safe" (likeliest), unlike baseball's "balanced": the fair
// number here is blended ~95% to the book, so "isn't -EV" leaves only the
// same-fight stacks with correlation credit and the maker keeps answering
// with the same one. EV rides on the slip either way.
let ufcComboObjective = "safe", ufcComboLegsMode = "prefer";
let ufcComboPayoutMode = "off", ufcComboConn = "or", ufcComboSameFight = true;
let ufcComboMinEdge = "";
let ufcComboSel = null;            // {boutKey: true | fighterId}; null = every bout
let ufcComboBuilding = false;
let _ufcPresetSel = "custom";
let _ufcPresetData = null, _ufcPresetFetchTs = 0, _ufcPresetPoll = null;

function ufcBoutKey(bt) { return `${bt.a.id}_${bt.b.id}`; }
function ufcComboSelParam() {
  if (!ufcComboSel) return "";
  const parts = [];
  for (const k in ufcComboSel) {
    const v = ufcComboSel[k];
    parts.push(v === true ? k : `${k}:${v}`);
  }
  return parts.join(",");
}
window.ufcComboAllBouts = () => { ufcComboSel = null; renderUFCComboMaker(); };
window.ufcComboToggleBout = (key) => {
  if (!ufcComboSel) ufcComboSel = {};
  if (ufcComboSel[key] === true) delete ufcComboSel[key];
  else ufcComboSel[key] = true;
  if (!Object.keys(ufcComboSel).length) ufcComboSel = null;
  renderUFCComboMaker();
};
window.ufcComboToggleFighter = (key, fid) => {
  if (!ufcComboSel) ufcComboSel = {};
  if (ufcComboSel[key] === fid) delete ufcComboSel[key];
  else ufcComboSel[key] = fid;
  if (!Object.keys(ufcComboSel).length) ufcComboSel = null;
  renderUFCComboMaker();
};
function ufcGridHtml() {
  const d = _ufcData;
  if (!d || !(d.bouts || []).length) return "";
  const allOn = !ufcComboSel;
  const esc = (s) => String(s || "").replace(/'/g, "\\'");
  const last = (nm) => (nm || "").trim().split(/\s+/).slice(-1)[0] || nm;
  let cards = `<div class="gg-card gg-all${allOn ? " on" : ""}" onclick="ufcComboAllBouts()">ALL<br>FIGHTS</div>`;
  cards += d.bouts.map((bt) => {
    const key = ufcBoutKey(bt);
    const sel = ufcComboSel ? ufcComboSel[key] : undefined;
    const aOn = sel === true || sel === bt.a.id;
    const bOn = sel === true || sel === bt.b.id;
    return `<div class="gg-card${sel === true ? " on" : ""}" onclick="ufcComboToggleBout('${esc(key)}')" title="${escapeHtml(bt.a.name)} vs ${escapeHtml(bt.b.name)}${bt.weight ? ` - ${escapeHtml(bt.weight)}` : ""}">
      <span class="gg-team${aOn ? " on" : ""}" onclick="event.stopPropagation();ufcComboToggleFighter('${esc(key)}','${esc(bt.a.id)}')">${escapeHtml(last(bt.a.name))}</span>
      <span class="gg-vs">vs</span>
      <span class="gg-team${bOn ? " on" : ""}" onclick="event.stopPropagation();ufcComboToggleFighter('${esc(key)}','${esc(bt.b.id)}')">${escapeHtml(last(bt.b.name))}</span>
      <span class="gg-when">${bt.rounds || 3} rds</span>
    </div>`;
  }).join("");
  const nSel = allOn ? d.bouts.length : Object.keys(ufcComboSel).length;
  return `<div class="ggwrap"><div class="gamegrid">${cards}</div>
    <div class="small gg-count" style="color:var(--muted);margin:-2px 0 2px"><b>${d.bouts.length}</b> bouts on the card · <b>${nSel}</b> selected${allOn ? " (all)" : ""}</div></div>`;
}
function ufcTypeChipsHTML() {
  return `<span class="ptchips">` + _UFC_TYPES.map(([v, l]) =>
    `<span class="ptchip${_ufcTypes.has(v) ? " on" : ""}" onclick="toggleUfcType(this,'${v}')">${l}</span>`).join("") + `</span>`;
}
window.toggleUfcType = (el, t) => {
  if (_ufcTypes.has(t)) { _ufcTypes.delete(t); el.classList.remove("on"); }
  else { _ufcTypes.add(t); el.classList.add("on"); }
};
function showUfcPreset(pid) { _ufcPresetSel = pid; applyUfcPresetTab(); }

function renderUFCComboMaker() {
  const box = $("ufcComboMaker");
  if (!box || !_ufcData || !(_ufcData.bouts || []).length) return;
  // Never re-render mid-build: the progress element is live inside this box.
  if (ufcComboBuilding) return;
  const prev = (() => { const el = $("ufcComboOut"); return el ? el.innerHTML : ""; })();
  const sel = (id, opts, cur) => `<select id="${id}" style="width:auto;padding:2px 4px">`
    + opts.map(([v, l]) => `<option value="${v}"${v === cur ? " selected" : ""}>${l}</option>`).join("") + `</select>`;
  box.innerHTML = `<div class="small" id="ufcPresetTabs" style="margin:8px 0 2px">${_UFC_PRESET_TABS.map(([pid, lbl]) =>
      `<button class="leanchip preset-tab" data-pid="${pid}" onclick="showUfcPreset('${pid}')" style="cursor:pointer;margin-right:4px">${lbl}</button>`).join("")}</div>
    <div id="ufcPresetBestLine" class="small" style="margin:0 0 4px"></div>
    <div id="ufcPresetBox" class="hidden"></div>
    <div class="combomaker" id="ufcCustomMaker">
      🎯 <b>Combo maker</b> <span class="chip">✅ YES legs only</span>
      <div class="small" style="margin:4px 0 2px">Pick which fights (or a single fighter) the combo must come from - or <b>ALL FIGHTS</b>:</div>
      ${ufcGridHtml()}
      <div style="margin-top:8px">each leg ≥
        <input id="ufcComboTarget" type="number" min="2" max="97" value="${ufcComboTarget}" style="width:54px"/>%
        and ≤ <input id="ufcComboCap" type="number" min="0" max="99" value="${ufcComboCap || ""}" placeholder="-" style="width:54px"/>% likely</div>
      <div class="small" style="margin-top:2px;color:var(--muted)">Leave the ceiling blank for no upper limit. Set one and the round ladder walks to the rung that lands in the band - "before round 2" at 30% becomes "before round 3" at 55%.</div>
      <div class="small" style="margin-top:6px">goal
        ${sel("ufcComboObjective", [["safe", "🛡️ likeliest, any price"], ["balanced", "⚖️ best odds that aren't -EV"], ["value", "💰 best value"]], ufcComboObjective)}
        &nbsp;<span title="Edge mode: keep only legs where OUR raw model number beats the leg's Kalshi ask by at least this many cents. Blank = off. The raw fight model loses to the closing line on the backtest, so treat a big edge here as a flag, not a gift.">🎯 edge ≥
        <input id="ufcComboMinEdge" type="number" step="1" min="-20" max="30" value="${ufcComboMinEdge}" placeholder="-" style="width:52px"/>¢</span>
      </div>
      <div class="small" style="margin-top:6px">
        ${sel("ufcComboLegsMode", [["prefer", "recommend"], ["require", "require"], ["off", "off"]], ufcComboLegsMode)}
        <input id="ufcComboN" type="number" min="2" max="30" value="${ufcComboLegs}" style="width:50px"/> legs
        &nbsp;${sel("ufcComboConn", [["or", "OR"], ["and", "AND"]], ufcComboConn)}&nbsp;
        ${sel("ufcComboPayoutMode", [["off", "off"], ["prefer", "recommend"], ["require", "require"]], ufcComboPayoutMode)}
        reach <input id="ufcComboPayout" type="number" min="0" step="any" value="${ufcComboPayout}" style="width:60px"/>× payout
      </div>
      <label class="small" style="display:inline-block;margin-top:6px"><input type="checkbox" id="ufcComboSameFight"${ufcComboSameFight ? " checked" : ""} style="width:auto"/> allow same-fight stacks (a winner + the round it ends in) ${lockTag("mixed_parlay")}</label>
      <div class="small" style="margin-top:8px">Leg types <span style="color:var(--muted)">(none selected = both)</span>: ${ufcTypeChipsHTML()}</div>
      <div style="margin-top:6px">
        <button class="track-mini primary-mini" onclick="buildUFCCombo()">Build</button>
        <button class="track-mini" style="margin-left:6px" onclick="buildUFCCombo(true)" title="Ignore the settings above and build the likeliest slip that still pays Kalshi's ${MAX_BET_X}× ceiling">🎰 Max bet (${MAX_BET_X}×)</button>
        <button class="track-mini" style="margin-left:6px" onclick="buildUFCCombo(false, true)" title="One input: the payout in the × box above. The maker chooses the leg count, the confidence level and the fights on its own - the likeliest slip that reaches your number, with its EV at the asks shown beside it.">⚡ Optimal for my ×</button>
      </div>
      <div class="small" style="margin-top:4px">Each target (legs / payout) can be a hard <b>require</b>, a soft <b>recommend</b>, or <b>off</b>; combine them with <b>AND</b>/<b>OR</b>. Every leg is YES on its own Kalshi market. <b>Same-fight on</b> may stack a fighter with the round the fight ends in, priced off the same simulated fights; off keeps one leg per bout.</div>
      ${modelLegend()}
      <div id="ufcComboOut"></div>
    </div>`;
  if (prev) { const el = $("ufcComboOut"); if (el) el.innerHTML = prev; }
  applyUfcPresetTab();
}

async function buildUFCCombo(maxBet, optimal) {
  const out = $("ufcComboOut");
  if (!out) return;
  const num = (id, dflt) => { const v = parseFloat(($(id) || {}).value); return isNaN(v) ? dflt : v; };
  ufcComboLegs = Math.max(2, Math.min(30, num("ufcComboN", 3)));
  ufcComboTarget = Math.max(2, Math.min(97, num("ufcComboTarget", 55)));
  let cap = parseInt(($("ufcComboCap") || {}).value, 10);
  ufcComboCap = (isNaN(cap) || cap <= 0 || cap < ufcComboTarget) ? 0 : cap;
  ufcComboPayout = num("ufcComboPayout", 0);
  if (optimal && !(ufcComboPayout > 1)) {
    out.innerHTML = `<div class="small">⚡ Optimal mode needs the one thing it optimizes for: type the payout you want in the <b>×</b> box (e.g. <b>10</b>), then hit the button again. Legs, confidence and fights are chosen for you.</div>`;
    return;
  }
  ufcComboObjective = ($("ufcComboObjective") || {}).value || "balanced";
  ufcComboLegsMode = ($("ufcComboLegsMode") || {}).value || "prefer";
  ufcComboPayoutMode = ($("ufcComboPayoutMode") || {}).value || "off";
  ufcComboConn = ($("ufcComboConn") || {}).value || "or";
  ufcComboSameFight = !!(($("ufcComboSameFight") || {}).checked);
  ufcComboMinEdge = ($("ufcComboMinEdge") || {}).value ?? "";
  out.innerHTML = `<div class="empty">${maxBet
    ? `Searching for the likeliest slip that pays ${MAX_BET_X}×…`
    : optimal ? `Solving for the likeliest slip that pays ${ufcComboPayout}×…`
    : "Reading the card's simulated fights and searching combos…"}</div>`;
  const q = `legs=${ufcComboLegs}&target=${ufcComboTarget}`
    + (ufcComboCap ? `&cap=${ufcComboCap}` : "")
    + `&payout=${ufcComboPayout}&objective=${ufcComboObjective}`
    + `&legs_mode=${ufcComboLegsMode}&payout_mode=${ufcComboPayoutMode}`
    + `&conn=${ufcComboConn}&same_game=${ufcComboSameFight ? 1 : 0}`
    + (ufcComboMinEdge !== "" ? `&min_edge=${encodeURIComponent(ufcComboMinEdge)}` : "")
    + (ufcComboSelParam() ? `&sel=${encodeURIComponent(ufcComboSelParam())}` : "")
    + (_ufcTypes.size ? `&types=${[..._ufcTypes].map(encodeURIComponent).join(",")}` : "")
    + (maxBet ? "&max_bet=1" : "")
    + (optimal ? "&optimal=1" : "");
  // Server-side under this click's token, served idempotently -- the phone
  // only watches, exactly like the baseball and NFL makers.
  const ptok = "u" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  window._comboResume = null;
  ufcComboBuilding = true;
  try {
    const poll = () => fetch(`/api/ufc/parlay?${q}&ptok=${ptok}`).then((r) => r.json());
    let d = null;
    const attach = async () => {
      let misses = 0;
      for (let i = 0; i < 400; i++) {
        try {
          d = await poll();
          if (d && d.offline) {
            if (!document.hidden && ++misses > 8) return false;
          } else {
            misses = 0;
            if (!(d && d.status === "building")) return true;
          }
        } catch (e) {
          if (!document.hidden && ++misses > 8) return false;
        }
        await new Promise((r) => setTimeout(r, 1500));
      }
      return d && d.status !== "building";
    };
    if (!await attach()) {
      const resume = async () => {
        out.innerHTML = `<div class="empty">Reattaching to the build…</div>`;
        ufcComboBuilding = true;
        try {
          if (await attach() && d) { _renderUfcComboResult(d, out); }
          else {
            window._comboResume = resume;
            out.innerHTML = `<div class="empty">Still can't reach the server - <a href="#" onclick="event.preventDefault();_comboResume && _comboResume()">try again</a>.</div>`;
          }
        } finally { ufcComboBuilding = false; }
      };
      window._comboResume = resume;
      out.innerHTML = `<div class="empty">${(d && d.offline)
        ? "Connection dropped mid-build. The build keeps running on the server - "
        : "Still building - "}<a href="#" onclick="event.preventDefault();_comboResume && _comboResume()">tap to reattach</a>.</div>`;
      return;
    }
    _renderUfcComboResult(d, out);
  } catch (e) {
    out.innerHTML = `<div class="empty">Combo build failed.</div>`;
  } finally {
    ufcComboBuilding = false;
  }
}

function _renderUfcComboResult(d, out) {
  noteMaxBetCap(d);
  if (d.error === "upgrade_required") { out.innerHTML = upgradeNote(d); return; }
  if (d.error) { out.innerHTML = `<div class="empty">${escapeHtml(d.error)}</div>`; return; }
  if (!d.parlay) {
    out.innerHTML = (d.hint === "no_card")
      ? `<div class="empty">No card on the board yet - the simulator is still rating the fighters. Try again in a minute.</div>`
      : (d.hint === "card_started")
      ? `<div class="empty">Every bout on this card has <b>started</b>. A price taken now is an in-fight price, so the maker offers no leg from it.</div>`
      : (d.hint === "start_unknown")
      ? `<div class="empty">No bout left on this card has a <b>known start time</b>, so none can be shown to be pre-fight: the maker offers no leg until the card carries the times.</div>`
      : (d.hint === "single_bout_no_stack")
      ? `<div class="empty">Only <b>${d.n_bouts_available || 1}</b> bout fits your selection, and <b>same-fight stacks are off</b> - one leg per bout can't make a multi-leg slip. Tick <b>allow same-fight stacks</b>, or pick more fights.</div>`
      : (d.hint === "max_bet_unreachable")
      ? `<div class="empty">No slip on this card can pay <b>${d.cap_x || MAX_BET_X}×</b>. Every leg needs a real Kalshi quote behind it, and a card runs out of them long before the ceiling.</div>`
      : (d.hint === "optimal_unbuildable")
      ? `<div class="empty">Couldn't build anything toward <b>${d.target_payout_x}×</b> - the priced pool is too thin (Kalshi fills the round ladders as fight night approaches).</div>`
      : (d.hint === "edge_empty")
      ? `<div class="empty">No leg clears a <b>+${d.min_edge_c}¢</b> model edge under your filters. In MMA those are rare by design - the model is blended hard toward the book. Try <b>3-5¢</b>, or clear the box.</div>`
      : `<div class="empty">No combo fits those targets on this card.${ufcComboCap ? " The band may be too narrow - widen it, or drop the ceiling." : " Try a lower per-leg %, or ALL FIGHTS."}</div>`;
    return;
  }
  // the route files a slip only when it is provably pre-fight on real books; when it does not, say why
  out.innerHTML = renderMixed(d.parlay) + (d.parlay.not_logged
    ? `<div class="small" style="color:var(--muted);margin-top:6px">Shown, not filed in the slip record: ${escapeHtml(d.parlay.not_logged)}.</div>` : "");
}

// ---- UFC presets: the locked recipes, and the wall --------------------------
async function _fetchUfcPresets() {
  if (_ufcPresetData && Date.now() - _ufcPresetFetchTs < 60000) return _ufcPresetData;
  const r = await fetch("/api/ufc/presets");
  _ufcPresetData = await r.json();
  _ufcPresetFetchTs = Date.now();
  return _ufcPresetData;
}
async function decorateUfcBestBet() {
  try {
    const d = await _fetchUfcPresets();
    const b = d && d.best;
    const line = $("ufcPresetBestLine");
    const tabs = $("ufcPresetTabs");
    if (!b || !tabs) { if (line) line.innerHTML = ""; return; }
    const crownPid = _UFC_TARGET_IDS.includes(b.id) ? "targets" : b.id;
    tabs.querySelectorAll(".preset-tab").forEach((btn) => {
      const crowned = btn.dataset.pid === crownPid;
      btn.style.boxShadow = crowned ? "0 0 0 1px var(--yes)" : "";
      if (crowned && !btn.textContent.startsWith("👑")) btn.textContent = "👑 " + btn.textContent;
      if (!crowned) btn.textContent = btn.textContent.replace(/^👑 /, "");
    });
    if (line) {
      const neg = (b.ev_pct != null && b.ev_pct < 0);
      line.innerHTML = `👑 <b>${neg ? "Least-bad on this card" : "Best bet on this card"}: ${b.emoji || ""} ${b.label}</b> - EV <span class="ev ${b.ev_pct >= 0 ? "pos" : "neg"}">${b.ev_pct >= 0 ? "+" : ""}${b.ev_pct}%</span> · ${b.prob_pct}% to cash · pays ${b.payout_x}×${b.record_note ? ` · ${b.record_note}` : ""}${neg ? ` · <span style="color:var(--muted)">even the best recipe is -EV right now; passing is a position too</span>` : ""}`;
    }
  } catch (e) { /* decoration only */ }
}
function applyUfcPresetTab() {
  const tabs = $("ufcPresetTabs");
  if (!tabs) return;
  decorateUfcBestBet();
  tabs.querySelectorAll(".preset-tab").forEach((b) =>
    b.style.opacity = b.dataset.pid === _ufcPresetSel ? "1" : "0.55");
  const mk = $("ufcCustomMaker");
  const box = $("ufcPresetBox");
  if (_ufcPresetSel === "custom") {
    if (mk) mk.classList.remove("hidden");
    if (box) box.classList.add("hidden");
    if (_ufcPresetPoll) { clearInterval(_ufcPresetPoll); _ufcPresetPoll = null; }
    return;
  }
  if (mk) mk.classList.add("hidden");
  if (box) box.classList.remove("hidden");
  renderUfcPresetBox();
}
async function renderUfcPresetBox() {
  const box = $("ufcPresetBox");
  if (!box) return;
  try {
    await _fetchUfcPresets();
  } catch (e) { box.innerHTML = `<div class="small">Couldn't load the recipes - retrying…</div>`; }
  const d = _ufcPresetData;
  if (!d) return;
  if (d.status === "building" || d.error) {
    box.innerHTML = `<div class="small">${d.error || "Building the card's locked slips…"}</div>`;
    if (!_ufcPresetPoll) _ufcPresetPoll = setInterval(() => { _ufcPresetFetchTs = 0; renderUfcPresetBox(); }, 8000);
    return;
  }
  if (_ufcPresetPoll) { clearInterval(_ufcPresetPoll); _ufcPresetPoll = null; }
  const pids = _ufcPresetSel === "targets" ? _UFC_TARGET_IDS : [_ufcPresetSel];
  const sections = [];
  for (const pid of pids) {
    const p = (d.presets || {})[pid];
    if (!p) continue;
    sections.push(_presetSectionHtml(p, (d.records || {})[pid], null, null,
                                     (d.quoting || {})[pid]));
  }
  if (!sections.length) { box.innerHTML = `<div class="small">No such recipe.</div>`; return; }
  box.innerHTML = `<div class="combomaker">
    ${sections.join(`<hr style="border:none;border-top:1px solid var(--line,#333);margin:10px 0">`)}
    <div class="small" style="margin-top:6px;color:var(--muted)">${d.card_started ? "🔴 The card has started: the recipes are <b>frozen</b> at their last pre-fight build - nothing is rebuilt or filed off an in-fight price" : "Rebuilds every half hour as Kalshi's prices move, and whenever the card changes, until the first bout starts"} · built ${d.age_s != null ? Math.round(d.age_s / 60) + "m ago" : ""} for ${escapeHtml(d.event || "the card")}${d.start ? ` (${mtWhen(d.start)})` : d.date ? ` (${d.date})` : ""}</div>
  </div>`;
}
async function loadUfcWall() {
  const box = $("ufcWall");
  if (!box) return;
  try {
    const d = await _fetchUfcPresets();
    const wins = d.best_wins || {};
    const recs = d.records || {};
    const bestId = (d.best || {}).id;
    const cols = _UFC_WALL_COLS.map(([pid, lbl]) => {
      const w = wins[pid];
      const r = recs[pid];
      const crowned = pid === bestId;
      const recTxt = r && r.graded
        ? `<div class="small" style="color:var(--muted)">${r.won}-${r.graded - r.won} all time</div>` : "";
      const body = w
        ? `<div class="small"><b class="ev pos">WON ${w.payout_x ? w.payout_x + "×" : ""}</b> · claimed ${w.prob_pct}% · ${w.date || ""}</div>
           <ul style="margin:4px 0;padding-left:16px">${(w.legs || []).map((l) =>
             typeof l === "string"
               ? `<li class="small">✅ ${escapeHtml(l)}</li>`
               : `<li class="small">✅ <span class="legtag" style="color:var(--yes);border-color:var(--yes)">YES</span> <b>${escapeHtml(l.pick)}</b> <span style="color:var(--muted)">${escapeHtml(l.matchup || "")}${l.cents != null ? " · " + l.cents + "¢" : ""}</span></li>`).join("")}
           </ul>`
        : `<div class="empty" style="padding:12px 4px">No win yet - the recipe runs every card; its first cash lands here on its own.</div>`;
      return `<div class="combo" style="flex:1 1 230px;min-width:210px${crowned ? ";box-shadow:0 0 0 1px var(--yes)" : ""}">
        <div><b>${lbl}</b>${crowned ? ` <span class="small" title="the server scores every recipe's CURRENT slip - fee-aware EV adjusted by its own graded record - and crowns the card's best">👑 best bet</span>` : ""}</div>${recTxt}${body}</div>`;
    }).join("");
    box.innerHTML = `<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:flex-start">${cols}</div>
      <div class="small" style="margin-top:8px;color:var(--muted)">A slip only hangs here once EVERY leg settled the bought way on Kalshi - the payout shown is what it actually paid, fees in.</div>`;
  } catch (e) {
    box.innerHTML = `<div class="empty">Couldn't load the wall.</div>`;
  }
}

// ---- NFL locked recipes: the baseball preset tabs on the week's slate ----
// Same shape as the MLB and UFC ones: the recipes live server-side
// (nfl_presets.py), the tab only renders and polls. The owner: "I want nfl
// to have its own hits section and independent tabs like baseball for
// quick bets."
const _NFL_PRESET_TABS = [["custom", "⚙️ Custom"], ["td5", "🏈 5 Anytime TDs"],
  ["ml58", "💰 ML 58%+"], ["sp80", "📏 Spreads 80%+"], ["rec100", "🙌 100+ Rec Yds"],
  ["rush100", "🏃 100+ Rush Yds"], ["rec5", "🧤 5+ Receptions"],
  ["pass300", "🎯 300+ Pass Yds"], ["targets", "⚡ 1.5-200×"]];
// x15 is the -200 bankroll rung: on the tab, in the ledger, OFF the wall,
// as in baseball.
const _NFL_TARGET_IDS = ["x15", "x2", "x3", "x5", "x10", "x100", "x200"];
const _NFL_WALL_COLS = [["td5", "🏈 5 Anytime TDs"], ["ml58", "💰 ML 58%+"],
  ["sp80", "📏 Spreads 80%+"], ["rec100", "🙌 100+ Rec Yds"],
  ["rush100", "🏃 100+ Rush Yds"], ["rec5", "🧤 5+ Receptions"],
  ["pass300", "🎯 300+ Pass Yds"], ["x2", "⚡ Pays 2×"], ["x3", "⚡ Pays 3×"],
  ["x5", "⚡ Pays 5×"], ["x10", "⚡ Pays 10×"], ["x100", "⚡ Pays 100×"],
  ["x200", "⚡ Pays 200×"]];
let _nflPresetSel = "custom";
let _nflPresetData = null, _nflPresetFetchTs = 0, _nflPresetPoll = null;
function showNflPreset(pid) { _nflPresetSel = pid; applyNflPresetTab(); }
function nflPresetTabsHtml() {
  return `<div class="small" id="nflPresetTabs" style="margin:8px 0 2px">${_NFL_PRESET_TABS.map(([pid, lbl]) =>
      `<button class="leanchip preset-tab" data-pid="${pid}" onclick="showNflPreset('${pid}')" style="cursor:pointer;margin-right:4px">${lbl}</button>`).join("")}</div>
    <div id="nflPresetBestLine" class="small" style="margin:0 0 4px"></div>
    <div id="nflPresetBox" class="hidden"></div>`;
}
async function _fetchNflPresets() {
  if (_nflPresetData && Date.now() - _nflPresetFetchTs < 60000) return _nflPresetData;
  const r = await fetch("/api/nfl/presets");
  _nflPresetData = await r.json();
  _nflPresetFetchTs = Date.now();
  return _nflPresetData;
}
async function decorateNflBestBet() {
  try {
    const d = await _fetchNflPresets();
    const b = d && d.best;
    const line = $("nflPresetBestLine");
    const tabs = $("nflPresetTabs");
    if (!b || !tabs) { if (line) line.innerHTML = ""; return; }
    const crownPid = _NFL_TARGET_IDS.includes(b.id) ? "targets" : b.id;
    tabs.querySelectorAll(".preset-tab").forEach((btn) => {
      const crowned = btn.dataset.pid === crownPid;
      btn.style.boxShadow = crowned ? "0 0 0 1px var(--yes)" : "";
      if (crowned && !btn.textContent.startsWith("👑")) btn.textContent = "👑 " + btn.textContent;
      if (!crowned) btn.textContent = btn.textContent.replace(/^👑 /, "");
    });
    if (line) {
      const neg = (b.ev_pct != null && b.ev_pct < 0);
      line.innerHTML = `👑 <b>${neg ? "Least-bad this week" : "Best bet this week"}: ${b.emoji || ""} ${b.label}</b> - EV <span class="ev ${b.ev_pct >= 0 ? "pos" : "neg"}">${b.ev_pct >= 0 ? "+" : ""}${b.ev_pct}%</span> · ${b.prob_pct}% to cash · pays ${b.payout_x}×${b.record_note ? ` · ${b.record_note}` : ""}${neg ? ` · <span style="color:var(--muted)">even the best recipe is -EV right now; passing is a position too</span>` : ""}`;
      line.insertAdjacentHTML("beforeend", nflProjLine(d));
    }
  } catch (e) { /* decoration only */ }
}
function applyNflPresetTab() {
  const tabs = $("nflPresetTabs");
  if (!tabs) return;
  decorateNflBestBet();
  tabs.querySelectorAll(".preset-tab").forEach((b) =>
    b.style.opacity = b.dataset.pid === _nflPresetSel ? "1" : "0.55");
  const mk = $("nflCustomMaker");
  const box = $("nflPresetBox");
  if (_nflPresetSel === "custom") {
    if (mk) mk.classList.remove("hidden");
    if (box) box.classList.add("hidden");
    if (_nflPresetPoll) { clearInterval(_nflPresetPoll); _nflPresetPoll = null; }
    return;
  }
  if (mk) mk.classList.add("hidden");
  if (box) box.classList.remove("hidden");
  renderNflPresetBox();
}
async function renderNflPresetBox() {
  const box = $("nflPresetBox");
  if (!box) return;
  try {
    await _fetchNflPresets();
  } catch (e) { box.innerHTML = `<div class="small">Couldn't load the recipes - retrying…</div>`; }
  const d = _nflPresetData;
  if (!d) return;
  if (d.status === "building" || d.error) {
    box.innerHTML = `<div class="small">${d.error || "Building the week's locked slips - the slate sim runs first when nothing has warmed it (~30s)…"}</div>`;
    if (!_nflPresetPoll) _nflPresetPoll = setInterval(() => { _nflPresetFetchTs = 0; renderNflPresetBox(); }, 8000);
    return;
  }
  if (_nflPresetPoll) { clearInterval(_nflPresetPoll); _nflPresetPoll = null; }
  const pids = _nflPresetSel === "targets" ? _NFL_TARGET_IDS : [_nflPresetSel];
  const sections = [];
  for (const pid of pids) {
    const p = (d.presets || {})[pid];
    if (!p) continue;
    sections.push(_presetSectionHtml(p, (d.records || {})[pid],
                                     d.built_ts, (d.first_starts || {})[pid],
                                     (d.quoting || {})[pid]));
  }
  if (!sections.length) { box.innerHTML = `<div class="small">No such recipe.</div>`; return; }
  const wk = d.week ? `${d.preseason ? "preseason " : ""}week ${d.week}` : "the week";
  box.innerHTML = `<div class="combomaker">
    ${sections.join(`<hr style="border:none;border-top:1px solid var(--line,#333);margin:10px 0">`)}
    <div class="small" style="margin-top:6px;color:var(--muted)">Rebuilds every half hour as Kalshi's prices move, and when a game kicks off · built ${d.age_s != null ? Math.round(d.age_s / 60) + "m ago" : ""} for ${wk}${d.age_s > 3600 ? ` · <span title="the recorder rebuilds off sims the PC (or a Build click) already paid for; a stale card means neither has run lately - opening this tab kicks a fresh build">⏳ refreshing</span>` : ""}</div>
  </div>`;
}
async function loadNflWall() {
  const box = $("nflWall");
  if (!box) return;
  try {
    const d = await _fetchNflPresets();
    const wins = d.best_wins || {};
    const recs = d.records || {};
    const bestId = (d.best || {}).id;
    const cols = _NFL_WALL_COLS.map(([pid, lbl]) => {
      const w = wins[pid];
      const r = recs[pid];
      const crowned = pid === bestId;
      const recTxt = r && r.graded
        ? `<div class="small" style="color:var(--muted)">${r.won}-${r.graded - r.won} all time</div>` : "";
      const body = w
        ? `<div class="small"><b class="ev pos">WON ${w.payout_x ? w.payout_x + "×" : ""}</b> · claimed ${w.prob_pct}% · ${w.date || ""}</div>
           <ul style="margin:4px 0;padding-left:16px">${(w.legs || []).map((l) =>
             typeof l === "string"
               ? `<li class="small">✅ ${escapeHtml(l)}</li>`
               : `<li class="small">✅ <span class="legtag" style="${l.side === "no" ? "color:var(--no);border-color:var(--no)" : "color:var(--yes);border-color:var(--yes)"}">${(l.side || "yes").toUpperCase()}</span> <b>${escapeHtml(l.pick)}</b> <span style="color:var(--muted)">${escapeHtml(l.matchup || "")}${l.cents != null ? " · " + l.cents + "¢" : ""}</span></li>`).join("")}
           </ul>`
        : `<div class="empty" style="padding:12px 4px">No win yet - the recipe runs every week; its first cash lands here on its own.</div>`;
      return `<div class="combo" style="flex:1 1 230px;min-width:210px${crowned ? ";box-shadow:0 0 0 1px var(--yes)" : ""}">
        <div><b>${lbl}</b>${crowned ? ` <span class="small" title="the server scores every recipe's CURRENT slip - fee-aware EV adjusted by its own graded record - and crowns the week's best">👑 best bet</span>` : ""}</div>${recTxt}${body}</div>`;
    }).join("");
    box.innerHTML = `<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:flex-start">${cols}</div>
      <div class="small" style="margin-top:8px;color:var(--muted)">A slip only hangs here once EVERY leg settled the bought way on Kalshi - the payout shown is what it actually paid, fees in.</div>`;
  } catch (e) {
    box.innerHTML = `<div class="empty">Couldn't load the wall.</div>`;
  }
}

// ---- Tennis ----
let _tnData = null, _tnLivePoll = null, _tnPoll = null, _tnSub = "combo";
function initTennis() {
  if (!$("tnResults").dataset.loaded) {
    $("tnResults").dataset.loaded = "1";
    loadTennis();
    $("tnSearch")?.addEventListener("input", () => renderTennis());
    const ss = $("tnSort");
    if (ss && !ss.dataset.filled) {
      ss.dataset.filled = "1";
      ss.innerHTML = _TN_SORTS.map(([v, l]) =>
        `<option value="${v}"${v === _tnSort ? " selected" : ""}>${l}</option>`).join("");
    }
    document.querySelectorAll("#tnSubtabs .subtab").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll("#tnSubtabs .subtab").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        _tnSub = b.dataset.tnsub;
        // The maker replaces the board rather than sitting under it: it is a
        // different job, and 264 cards above it is exactly the scrolling this
        // change exists to end.
        const mk = _tnSub === "maker";
        $("tnMakerBox").classList.toggle("hidden", !mk);
        $("tnResults").classList.toggle("hidden", mk);
        $("tnSearchRow").classList.toggle("hidden", mk);
        if (mk) { renderTennisMaker(); return; }
        renderTennis();
        clearInterval(_tnLivePoll); _tnLivePoll = null;
        // Gated at fire time: this poll used to run forever after ONE visit
        // to Live/Upsets, refetching the tennis board every 60s from
        // whatever tab you moved on to, screen off included.
        if (_tnSub === "live" || _tnSub === "upsets") _tnLivePoll = setInterval(() => {
          if (!document.hidden && !$("tab-tennis").classList.contains("hidden")) loadTennis();
        }, 60000);
      });
    });
  }
}
async function loadTennis() {
  try {
    const r = await fetch("/api/tennis");
    if (r.status === 202) {
      $("tnResults").innerHTML = `<div class="empty">Rating every player from their charted matches & simulating each match point-by-point… ~1 min on a cold start.</div>`;
      if (!_tnPoll) _tnPoll = setInterval(loadTennis, 8000);
      return;
    }
    const d = await r.json();
    if (d.paused) {                       // sport_pause
      if (_tnPoll) { clearInterval(_tnPoll); _tnPoll = null; }
      for (const id of ["tnSubtabs", "tnSearchRow", "tnMakerBox"]) $(id).classList.add("hidden");
      $("tnResults").classList.remove("hidden");
      $("tnResults").innerHTML = `<div class="empty">${escapeHtml(d.error)}</div>`;
      return;
    }
    if (d.error) { $("tnResults").innerHTML = `<div class="empty">${d.error}</div>`; return; }
    if (_tnPoll) { clearInterval(_tnPoll); _tnPoll = null; }
    _tnData = d;
    renderTennis();
  } catch (e) { $("tnResults").innerHTML = `<div class="empty">Failed to load.</div>`; }
}
function _tnEdge(e) {
  if (e == null) return "";
  return `<span class="ev ${e >= 0 ? "pos" : "neg"}">${e >= 0 ? "+" : ""}${e}</span>`;
}
// Surface, said honestly. A court we could not identify is shown as unknown
// rather than guessed, because the model genuinely does not use one there - it
// falls back to the player's surface-agnostic profile. Silently printing a
// surface we are not modelling on would be the misleading option.
function surfTag(m) {
  if (m.surface_known === false || !m.surface || m.surface === "Unknown") {
    return `<span class="tn-surfunk" title="We could not identify this tournament's court, so the model uses each player's overall (surface-agnostic) profile rather than guessing a surface.">surface unknown</span>`;
  }
  return m.surface;
}

function _tnPlayer(p, served) {
  const px = p.cents != null ? `${p.cents}¢` : "-";
  // HEADLINE = fair_win: the confidence-blended number we actually believe and
  // that the Lean uses. (fair_win already equals the market when we have no
  // model, or the model when there's no market.) Leading with the raw serve
  // sim was the bug - on thin data it can wildly favor the wrong player.
  const believe = p.fair_win != null ? p.fair_win
    : (p.model_win != null ? p.model_win : p.mkt_win);
  const mktTag = (p.model_win == null && p.mkt_win != null)
    ? `<span class="small" style="color:var(--muted)"> mkt</span>` : "";
  const headline = believe != null ? `${believe}%${mktTag}` : "-";
  // Secondary: the raw serve-model read, shown ONLY when it meaningfully
  // differs from the fair number (i.e. thin data pulled us to the market), so
  // the number and the story never silently contradict each other.
  const raw = (p.model_win != null && p.fair_win != null
    && Math.abs(p.model_win - p.fair_win) > 3)
    ? ` <span class="small" style="color:var(--faint)" title="raw serve-model read before blending toward the market - differs when charting is thin, so we trust the blended number above">serve ${p.model_win}%</span>` : "";
  // Variance reality check on a strong favorite (from the number we believe).
  const risk = (believe != null && believe >= 70 && believe < 100)
    ? ` <span class="tn-risk" title="even a heavy favorite loses this often - single tennis matches are high-variance">1 in ${Math.round(100 / (100 - believe))} loses</span>` : "";
  const hold = p.hold != null ? `<span class="tn-hold" title="probability of holding serve">hold ${p.hold}%</span>` : "";
  const elo = p.elo != null ? `<span class="tn-hold" title="our Elo rating from recent match results (${p.elo_n} matches)">Elo ${p.elo}</span>` : "";
  return `<div class="tn-player">
      <div class="tn-pname"><b>${p.name}</b> ${hold}${elo}${risk}</div>
      <div class="tn-pnums"><span class="tn-win">${headline}${raw}</span>
        <span class="fr-num">${px}</span><span class="fr-num">${_tnEdge(p.edge)}</span></div>
    </div>`;
}
// ---- Tennis combo maker ----------------------------------------------------
// Same controls and the same slip renderer as the NFL and baseball makers. What
// differs is underneath: tennis has no bitmask sim to stack correlated legs, so
// this runs through combine's assembler with the category pinned to tennis, and
// the joint probability is an honest product of independent matches.
let tnComboLegs = 3, tnComboTarget = 60, tnComboCap = 0, tnComboPayout = 0;
let tnComboLive = false, tnComboWindow = "";
let _tnWinCounts = null;
// Leg types, mirroring combine.CATEGORY_TYPES["tennis"]. The cross-sport maker
// has always had these chips; the dedicated tennis maker shipped without them,
// so asking for "just match winners" was impossible and a slip came back as two
// straight-sets legs, a total-games line and one match winner.
const _TN_TYPES = [["Match", "Match winner"], ["Sets", "Sets / straight-sets"],
                   ["Games", "Total games"], ["Aces", "Total aces"]];
let _tnTypes = new Set();
window.toggleTnType = (el, t) => {
  if (_tnTypes.has(t)) { _tnTypes.delete(t); el.classList.remove("on"); }
  else { _tnTypes.add(t); el.classList.add("on"); }
};
function tnTypesParam() {
  return _tnTypes.size ? "&types=" + [..._tnTypes].map(encodeURIComponent).join(",") : "";
}
let tnComboLegsMode = "prefer", tnComboPayoutMode = "off", tnComboConn = "or";
function renderTennisMaker() {
  const box = $("tnMaker");
  if (!box) return;
  const prev = (() => { const el = $("tnComboOut"); return el ? el.innerHTML : ""; })();
  const n = (_tnData && _tnData.n_combo != null) ? _tnData.n_combo : null;
  const sel = (id, opts, cur) => `<select id="${id}" style="width:auto;padding:2px 4px">`
    + opts.map(([v, l]) => `<option value="${v}"${v === cur ? " selected" : ""}>${l}</option>`).join("") + `</select>`;
  box.innerHTML = `<div class="combomaker">
    🎯 <b>Tennis combo maker</b>
    ${n != null ? `<div class="small" style="margin:4px 0 2px">Drawing from the <b>${n}</b> match${n === 1 ? "" : "es"} Kalshi has actually opened for combos and that have a real book. <b>ITF counts</b> - eligibility is per match, not per tour, and Kalshi publishes it.</div>` : ""}
    <div style="margin-top:8px">each leg ≥
      <input id="tnComboTarget" type="number" min="20" max="97" value="${tnComboTarget}" style="width:54px"/>%
      and ≤ <input id="tnComboCap" type="number" min="0" max="99" value="${tnComboCap || ""}" placeholder="-" style="width:54px"/>% likely</div>
    <div class="small" style="margin-top:2px;color:var(--muted)">Set a ceiling. Without one a live board hands you three matches that are already decided - 97-99¢ legs, 91% combined, paying 1.1×, all technically true and none of them a bet you want.</div>
    <div class="small" style="margin-top:6px">
      ${sel("tnComboLegsMode", [["prefer", "recommend"], ["require", "require"], ["off", "off"]], tnComboLegsMode)}
      <input id="tnComboN" type="number" min="2" max="12" value="${tnComboLegs}" style="width:50px"/> legs
      &nbsp;${sel("tnComboConn", [["or", "OR"], ["and", "AND"]], tnComboConn)}&nbsp;
      ${sel("tnComboPayoutMode", [["off", "off"], ["prefer", "recommend"], ["require", "require"]], tnComboPayoutMode)}
      reach <input id="tnComboPayout" type="number" min="0" step="any" value="${tnComboPayout}" style="width:60px"/>× payout
    </div>
    <div class="small" style="margin-top:8px">Starts
      ${sel("tnComboWindow", [["", "any time" + (_tnWinCounts ? ` (${_tnWinCounts.any})` : "")],
                              ["today", "today only" + (_tnWinCounts ? ` (${_tnWinCounts.today})` : "")],
                              ["3h", "within 3 hours" + (_tnWinCounts ? ` (${_tnWinCounts["3h"]})` : "")],
                              ["1h", "within the hour" + (_tnWinCounts ? ` (${_tnWinCounts["1h"]})` : "")]], tnComboWindow)}
    </div>
    <div class="small" style="margin-top:2px;color:var(--muted)"><b>today only</b> is enforceable for every match - the day is in Kalshi's own event ticker. The hour windows need a published start time, which is ATP/WTA only${_tnWinCounts && _tnWinCounts.no_clock ? `, so <b>${_tnWinCounts.no_clock}</b> otherwise-eligible matches can't qualify for one` : ""}. Kalshi's own timing field was checked as a substitute and is off by anywhere from 28 hours early to 15 hours late.</div>
    <div class="small" style="margin-top:8px">Leg types <span style="color:var(--muted)">(none selected = all)</span>: <span class="ptchips">${_TN_TYPES.map(([v, l]) => `<span class="ptchip${_tnTypes.has(v) ? " on" : ""}" onclick="toggleTnType(this,'${v}')">${l}</span>`).join("")}</span></div>
    <label class="small" style="display:block;margin-top:8px"><input type="checkbox" id="tnComboLive"${tnComboLive ? " checked" : ""} style="width:auto"/> 🔴 include matches already on court</label>
    <div class="small" style="margin-top:2px;color:var(--muted)">Off by default: a match in progress is priced off a score we may be seconds behind, while our win% is a pre-match read. ITF has no scoreboard anywhere - ESPN publishes ATP/WTA only - so those are detected from <b>Kalshi's own trade tape</b> instead: a match being played trades continuously (its last 40 trades span a minute or two) and a scheduled one does not (half an hour to a day).</div>
    <div style="margin-top:8px">
      <button class="track-mini primary-mini" onclick="buildTennisCombo()">Build</button>
      <button class="track-mini" style="margin-left:6px" onclick="buildTennisCombo(true)" title="Ignore the settings above and build the likeliest slip that still pays Kalshi's ${MAX_BET_X}× ceiling">🎰 Max bet (${MAX_BET_X}×)</button>
    </div>
    <div class="small" style="margin-top:4px">Match winners plus the derived markets the same simulation prices - total games, straight sets, aces - so a slip stays internally consistent. Pick <b>Match winner</b> alone for a plain winners-only parlay.</div>
    <div id="tnComboOut"></div>
  </div>`;
  if (prev) { const el = $("tnComboOut"); if (el) el.innerHTML = prev; }
}
async function buildTennisCombo(maxBet) {
  // Resolve the output node at WRITE time, every time. Capturing it once was the
  // bug behind "Building…" forever: renderTennisMaker() below rebuilds the whole
  // maker box to refresh the window counts, which destroys and recreates
  // #tnComboOut -- so the captured reference became a detached node and every
  // later write landed nowhere, while the rebuild restored the preserved
  // "Building…" into the new one.
  const put = (html) => { const el = $("tnComboOut"); if (el) el.innerHTML = html; };
  if (!$("tnComboOut")) return;
  const num = (id, d) => { const v = parseFloat(($(id) || {}).value); return isNaN(v) ? d : v; };
  tnComboLegs = Math.max(2, Math.min(12, num("tnComboN", 3)));
  tnComboTarget = Math.max(20, Math.min(97, num("tnComboTarget", 60)));
  let _tc = parseInt(($("tnComboCap") || {}).value, 10);
  tnComboCap = (isNaN(_tc) || _tc <= 0) ? 0 : _tc;
  tnComboPayout = num("tnComboPayout", 0);
  tnComboLegsMode = ($("tnComboLegsMode") || {}).value || "prefer";
  tnComboPayoutMode = ($("tnComboPayoutMode") || {}).value || "off";
  tnComboConn = ($("tnComboConn") || {}).value || "or";
  tnComboLive = !!(($("tnComboLive") || {}).checked);
  tnComboWindow = ($("tnComboWindow") || {}).value || "";
  put(`<div class="empty">${maxBet
    ? `Searching for the likeliest slip that pays ${MAX_BET_X}×…` : "Building…"}</div>`);
  const q = `legs=${tnComboLegs}&target=${tnComboTarget}&payout=${tnComboPayout}`
    + (tnComboCap ? `&cap=${tnComboCap}` : "") + (tnComboLive ? "&live=1" : "")
    + tnTypesParam() + (tnComboWindow ? `&window=${tnComboWindow}` : "")
    + `&legs_mode=${tnComboLegsMode}&payout_mode=${tnComboPayoutMode}&conn=${tnComboConn}`
    + (maxBet ? "&max_bet=1" : "");
  try {
    const d = await (await fetch(`/api/tennis/parlay?${q}`)).json();
    noteMaxBetCap(d);
    if (d.window_counts) { _tnWinCounts = d.window_counts; renderTennisMaker(); }
    if (d.error) { put(`<div class="empty">${escapeHtml(d.error)}</div>`); return; }
    if (!d.combo) {
      const n = d.n_combo_matches;
      if (d.hint === "max_bet_unreachable" || d.hint === "max_bet_needs_priced_legs") {
        put(`<div class="empty">No tennis slip can pay <b>${d.cap_x || MAX_BET_X}×</b> right now. A max bet only uses matches with a real, traded Kalshi quote on both sides - most of the board is listed but barely quoted, so there usually aren't enough to multiply that far.</div>`);
        return;
      }
      put(`<div class="empty">No slip fits those targets.${n === 0
        ? " Kalshi has no tennis match open for combos right now."
        : (n != null ? ` Only <b>${n}</b> match${n === 1 ? " is" : "es are"} eligible today, so try fewer legs or a lower per-leg %.` : "")}</div>`);
      return;
    }
    put(renderCombo(d.combo, maxBet ? `🎰 Tennis max bet` : "🎾 Tennis parlay", "hl prop"));
  } catch (e) {
    put(`<div class="empty">Build failed.</div>`);
  }
}

// The DAY a tennis match is played, which is in the Kalshi event ticker and so
// known for every match including all of ITF -- unlike the clock time, which
// only ESPN publishes and only for ATP/WTA. Showing it is the fix for betting a
// match you believed was today.
function tnDayTag(m) {
  const ds = m.date || "";
  if (ds.length !== 8) return "";
  const y = +ds.slice(0, 4), mo = +ds.slice(4, 6), d = +ds.slice(6, 8);
  const when = new Date(y, mo - 1, d);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const days = Math.round((when - today) / 86400000);
  if (days === 0) return `<span class="tn-day today" title="playing today">Today</span>`;
  if (days === 1) return `<span class="tn-day soon" title="NOT today - tomorrow">Tomorrow</span>`;
  if (days < 0) return `<span class="tn-day past" title="scheduled before today">${when.toLocaleDateString([], { month: "short", day: "numeric" })}</span>`;
  return `<span class="tn-day soon" title="${days} days out">${when.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" })}</span>`;
}
// Surface, ordered so the courts we actually model come first and the ones we
// could not identify sort last rather than scattering through the list.
const _TN_SURF_ORDER = { "Clay": 0, "Hard": 1, "Grass": 2, "Carpet": 3 };
function _tnSurfKey(m) {
  if (m.surface_known === false || !m.surface || m.surface === "Unknown") return 9;
  return _TN_SURF_ORDER[m.surface] != null ? _TN_SURF_ORDER[m.surface] : 8;
}
function _tnBestEdge(m) {
  return Math.max(m.a.edge == null ? -99 : m.a.edge, m.b.edge == null ? -99 : m.b.edge);
}
function _tnStartMs(m) {
  if (m.start) { const t = new Date(m.start).getTime(); if (!isNaN(t)) return t; }
  // No clock: fall back to the DAY so a dateless sort still puts tomorrow after
  // today instead of dumping every ITF match in one indistinguishable block.
  const ds = m.date || "";
  if (ds.length === 8) return new Date(+ds.slice(0,4), +ds.slice(4,6)-1, +ds.slice(6,8), 23, 59).getTime();
  return Infinity;
}
let _tnSort = "default";
const _TN_SORTS = [["default", "Best read first"], ["edge", "Biggest edge"],
                   ["start", "Starting soonest"], ["surface", "Court surface"],
                   ["tour", "Tour"], ["conf", "Most charted data"]];
function tnApplySort(matches) {
  const t = { high: 0, medium: 1, elo: 2, thin: 3, market: 4 };
  const by = {
    edge: (x, y) => _tnBestEdge(y) - _tnBestEdge(x),
    start: (x, y) => _tnStartMs(x) - _tnStartMs(y),
    surface: (x, y) => _tnSurfKey(x) - _tnSurfKey(y) || _tnBestEdge(y) - _tnBestEdge(x),
    tour: (x, y) => String(x.tour).localeCompare(String(y.tour)) || _tnBestEdge(y) - _tnBestEdge(x),
    conf: (x, y) => (t[x.conf_tier] ?? 9) - (t[y.conf_tier] ?? 9) || _tnBestEdge(y) - _tnBestEdge(x),
  }[_tnSort];
  // Live always floats to the top whatever the sort: it is the only thing on the
  // board with a clock running on it.
  return by ? matches.slice().sort((x, y) =>
    (y.live ? 1 : 0) - (x.live ? 1 : 0) || by(x, y)) : matches;
}
window.setTnSort = (v) => { _tnSort = v; renderTennis(); };
// Live scores, the trade tape and Kalshi's prices all move inside the board's
// own cache window, so a manual pull is the difference between reading a dip and
// reading a dip from four minutes ago.
window.refreshTennis = async (btn) => {
  if (btn) { btn.disabled = true; btn.textContent = "↻ …"; }
  try { await loadTennis(); }
  finally { if (btn) { btn.disabled = false; btn.textContent = "↻ Refresh"; } }
};

function renderTennis() {
  const d = _tnData; if (!d) return;
  let matches = (d.matches || []).slice();
  // The default view. A 264-match board where ~40 can go in a slip is not a
  // board, it's a haystack - Kalshi refuses ITF as a parlay leg, and plenty of
  // what's left is listed without being quoted.
  if (_tnSub === "combo") matches = matches.filter((m) => m.combo_ok);
  else if (_tnSub === "atp") matches = matches.filter((m) => m.tour === "ATP");
  else if (_tnSub === "wta") matches = matches.filter((m) => m.tour === "WTA");
  else if (_tnSub === "itf") matches = matches.filter((m) => (m.tour || "").startsWith("ITF"));
  // Edges EXCLUDES anything already on court. Our number is a PRE-MATCH read and
  // the price is live, so the gap between them is staleness, not insight: a
  // player we had at 60% whose price has crashed to 20c because he is a set down
  // shows up as a +40 "edge" and tops the tab. The upset radar is where an
  // in-progress swing belongs, and it re-simulates from the current score.
  else if (_tnSub === "edges") matches = matches.filter((m) =>
    !m.live && [m.a.edge, m.b.edge].some((e) => e != null && e >= 4));
  else if (_tnSub === "live") {
    matches = matches.filter((m) => m.live);
    matches.sort((x, y) => (y.upset_score || 0) - (x.upset_score || 0));
  } else if (_tnSub === "upsets") {
    matches = matches.filter((m) => m.upset);
    matches.sort((x, y) => (y.upset_score || 0) - (x.upset_score || 0));
  } else if (_tnSub === "dips") {
    matches = matches.filter((m) => m.dip);
    // Verified dips first - dip_score is deliberately deeply negative for the
    // unverified ones, so a bigger unknown can never outrank a real edge.
    matches.sort((x, y) => (y.dip_score || 0) - (x.dip_score || 0));
  }
  const q = ($("tnSearch")?.value || "").trim().toLowerCase();
  if (q) matches = matches.filter((m) =>
    (m.a.name + " " + m.b.name + " " + (m.tour || "") + " " + (m.tournament || "")
      + " " + (m.kalshi_series || "") + " " + ((m.live || {}).tournament || ""))
      .toLowerCase().includes(q));
  matches = tnApplySort(matches);
  const liveBit = d.n_live ? ` · <b style="color:#e5484d">🔴 ${d.n_live} live</b>` : "";
  const upBit = d.n_upsets ? ` · <b style="color:#e5484d">🚨 ${d.n_upsets} favorite${d.n_upsets > 1 ? "s" : ""} trailing</b>` : "";
  const playBit = d.n_play != null && d.n_play < d.n_matches ? ` <span class="small" style="color:var(--muted)">(${d.n_play} with a model read, rest are markets not open yet)</span>` : "";
  const comboBit = d.n_combo != null
    ? ` · <b style="color:#3ad17a">🎲 ${d.n_combo} combo-ready</b>` : "";
  const dipBit = d.n_dips ? ` · <b style="color:#3ad17a">📉 ${d.n_dips} dip${d.n_dips > 1 ? "s" : ""}</b>` : "";
  $("tnSummary").innerHTML = _tnSub === "dips"
    ? `<b>${matches.length}</b> match${matches.length === 1 ? "" : "es"} where the market has marked a favourite down mid-match. A <b>verified</b> dip re-runs the point-by-point sim <b>from the current score</b> and is only shown when that number still beats the ask by ${8}+ - a real edge on a number we computed. An <b>unverified</b> one is in play on a tour with no scoreboard, so the price drop is the only thing we can see, and a collapse looks identical to a comeback from here: those are listed last and are not a recommendation. <b>Hit ↻ Refresh before acting</b> - a live price moves while you read it.`
    : _tnSub === "combo"
    ? `<b>${matches.length} of ${d.n_matches}</b> matches can actually be a <b>parlay leg</b>${liveBit}${upBit}. Kalshi decides this <b>per match</b> - not per tour, so plenty of <b>ITF</b> qualifies - and it also needs a <b>real book</b>, not just a listed price. Each card that missed says which. Everything else is one click away under <b>All</b>, where it's fine as a single bet. Edge = fair win% − Kalshi ask.`
    : `<b>${d.n_matches} matches</b>${comboBit}${liveBit}${upBit}${dipBit}${playBit}. Model = serve/return rates from charted matches → point-by-point sim (with <b>recent-match fatigue</b>), <b>ensembled with our own Elo</b>. Each card shows <b>where to find it on Kalshi</b> (series + tournament). A heavy favorite still loses sometimes - the <b>1-in-N</b> tag is the real single-match upset rate. The green <b>✅ Lean</b> is the side to look at. Edge = fair win% − Kalshi ask.`;
  appendCalNote("tnSummary", "tennis", "tennis");
  if (!matches.length) {
    const msg = _tnSub === "live" ? "No tracked matches on court right now."
      : _tnSub === "upsets" ? "No big favorites trailing right now - check back during play."
      : _tnSub === "dips" ? "No favourite is being marked down right now. This fills up mid-match when a big name drops a set and the price overshoots."
      : _tnSub === "combo" ? "No match on the board can be a parlay leg right now - Kalshi only takes ATP/WTA in a slip, and none are quoted. Check <b>All</b> for singles."
      : q ? `No matches for “${q}”.` : "No matches in this view.";
    $("tnResults").innerHTML = `<div class="empty">${msg}</div>`; return;
  }
  const tierTag = { high: ['🟢', 'High confidence'], medium: ['🟡', 'Medium confidence'], thin: ['🔴', 'Thin data'], elo: ['📊', 'Elo (recent results)'], market: ['⚪', 'Market only'] };
  const kalshiWhere = (m) => {
    const parts = [m.kalshi_series, m.tournament].filter(Boolean);
    return parts.length
      ? `<div class="tn-where" title="find this match on Kalshi under this series → tournament">📍 Kalshi: <b>${parts.join(" · ")}</b></div>` : "";
  };
  $("tnResults").innerHTML = matches.map((m) => {
    const a = m.a, b = m.b;
    const ts = m.total_sets || {};
    const setsLine = Object.keys(ts).length
      ? Object.entries(ts).map(([k, v]) => `${k} sets ${v}%`).join(" · ") : "";
    const games = m.mean_games != null
      ? `<span class="tn-chip" title="model expected total games">~${m.mean_games} games</span>` : "";
    const aces = m.aces_total ? `<span class="tn-chip" title="model expected total aces">~${m.aces_total} aces</span>` : "";
    const distance = ts["3"] != null && m.best_of === 3
      ? `<span class="tn-chip" title="probability the match goes 3 sets">3-set ${ts["3"]}%</span>` : "";
    const insights = (m.insights || []).map((i) => `<div class="tn-insight">${i}</div>`).join("");
    const [tEmoji, tText] = tierTag[m.conf_tier] || tierTag.thin;
    const L = m.lean;
    const strong = L && L.strength >= 6;
    const lean = L
      ? `<div class="tn-lean${strong ? " strong" : ""}" title="best edge, discounted by how much charting backs it">
           ${strong ? "⭐ " : ""}✅ Lean: <b>${L.pick}</b> to win - ${L.fair_win}% vs ${L.cents}¢ <span class="ev pos">+${L.edge}</span></div>`
      : (m.modeled === false
        ? `<div class="tn-lean none">Market-priced - no charting data on these players, so we defer to Kalshi's odds</div>`
        : `<div class="tn-lean none">No edge - model agrees with the market</div>`);
    const lv = m.live;
    // A tape-detected live match has NO score -- that is the honest limit of
    // reading "in play" off trade velocity -- so the chip must not render one.
    // It was printing "LIVE undefined-undefined".
    const liveChip = lv
      ? (lv.sets_a != null
        ? `<span class="tn-livechip">🔴 LIVE ${lv.sets_a}–${lv.sets_b}${lv.cur ? ` (${lv.cur[0]}-${lv.cur[1]})` : ""} · ${lv.detail || lv.score}</span>`
        : `<span class="tn-livechip" title="in play, detected from Kalshi's trade tape - no scoreboard covers this tour, so we have no score">🔴 LIVE · in play<span style="opacity:.7"> (no score feed)</span></span>`)
      : "";
    // Live in-match win probability from the current score (the point-by-point
    // sim re-run from here) + the live edge vs Kalshi's current ask.
    const liveWin = (lv && lv.p_a != null)
      ? `<div class="tn-liveprob" title="win probability from the CURRENT score - the sim re-run live">⏱️ Live: <b>${a.name.split(" ").pop()} ${lv.p_a}%</b> · <b>${b.name.split(" ").pop()} ${lv.p_b}%</b>${
          (lv.edge_a != null && Math.abs(lv.edge_a) >= 5) ? ` <span class="ev ${lv.edge_a >= 0 ? "pos" : "neg"}">${a.name.split(" ").pop()} ${lv.edge_a >= 0 ? "+" : ""}${lv.edge_a}</span>` : ""}${
          (lv.edge_b != null && Math.abs(lv.edge_b) >= 5) ? ` <span class="ev ${lv.edge_b >= 0 ? "pos" : "neg"}">${b.name.split(" ").pop()} ${lv.edge_b >= 0 ? "+" : ""}${lv.edge_b}</span>` : ""}</div>` : "";
    const up = m.upset;
    const liveNote = up && up.fav_live_pct != null
      ? `still <b>${up.fav_live_pct}% live</b> vs ${up.fav_cents}¢ - market overshot`
      : `the market overshoots on a big name dropping a set`;
    const upBanner = up
      ? (up.price_only
        ? `<div class="tn-upset">🚨 <b>${up.fav}</b> ${up.note} - in play with no scoreboard for this tour, so the price drop is all we can see. Worth a look, not a read.</div>`
        : `<div class="tn-upset">🚨 <b>${up.fav}</b> is ${up.note}${up.sets ? ` (sets ${up.sets}` : " ("}${up.fav_cents != null ? ` · ${up.fav_cents}¢` : ""}) but ${liveNote}.</div>`)
      : "";
    const dp = m.dip;
    const dipBanner = dp
      ? (dp.tier === "verified"
        ? `<div class="tn-dip verified" title="the sim re-run from the CURRENT score still has this player ahead of what the market is charging">📉 <b>Dip:</b> <b>${dp.player}</b> is <b>${dp.cents}¢</b> but the sim run from the current score${dp.sets ? ` (${dp.sets})` : ""} still has him <b>${dp.live_pct}%</b> - <span class="ev pos">+${dp.edge}</span>. Pre-match read was ${dp.model_pct}%.</div>`
        : `<div class="tn-dip unverified" title="in play with no scoreboard for this tour - the price drop is the only observation we have">⚠️ <b>Unverified dip:</b> <b>${dp.player}</b> has fallen to <b>${dp.cents}¢</b> from a ${dp.model_pct}% pre-match read (−${dp.drop}). <b>No score feed for this tour</b>, so we cannot tell a comeback from a collapse - this is a place to look, not a number.</div>`)
      : "";
    const unopened = m.tier === "unopened";
    const leanBlock = unopened
      ? `<div class="tn-lean none">⚪ Market not open on Kalshi yet - both sides quoted high (no two-sided price). Shown so you can find it; check back closer to match time.</div>`
      : lean;
    const startTag = (!m.live && m.start && fmtStartTime(m.start))
      ? `<span class="starttime" title="scheduled start (Mountain Time)">🕒 ${fmtStartTime(m.start)}</span> ` : "";
    return `<div class="tn-match${up ? " upsetcard" : ""}${unopened ? " tn-unopened" : ""}">
        <div class="tn-mhead">${m.tour} · ${surfTag(m)} · Bo${m.best_of} ${tnDayTag(m)} ${startTag}${liveChip}
          <span class="tn-tier" title="${tText} - how much charted history backs this read">${tEmoji} ${tText}</span></div>
        ${kalshiWhere(m)}
        ${liveWin}
        ${upBanner}
        ${dipBanner}
        ${_tnPlayer(a)}${_tnPlayer(b)}
        ${leanBlock}
        <div class="tn-derived">${games}${distance}${aces}${setsLine ? `<span class="tn-chip">${setsLine}</span>` : ""}</div>
        ${insights ? `<div class="tn-insights">${insights}</div>` : ""}
      </div>`;
  }).join("");
}

// ---- League of Legends (esports) ------------------------------------------
let _lolData = null;
let _lolp6 = { picks: [], payouts: {}, sel: new Set() };

function initLoL() {
  if (!$("lolResults").dataset.loaded) { $("lolResults").dataset.loaded = "1"; loadLoL(); }
  document.querySelectorAll("#lolSubtabs .subtab").forEach((b) => {
    if (b.dataset.wired) return;
    b.dataset.wired = "1";
    b.addEventListener("click", () => {
      document.querySelectorAll("#lolSubtabs .subtab").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      const s = b.dataset.lolsub;
      $("lolResults").classList.toggle("hidden", s !== "matches");
      $("lolPick6").classList.toggle("hidden", s !== "pick6");
      $("lolFutures").classList.toggle("hidden", s !== "futures");
      if (s === "futures") initLoLFutures();
    });
  });
  $("lolFutBtn")?.addEventListener("click", loadLoLFutures);
}

async function loadLoL(attempt) {
  attempt = attempt || 0;
  const box = $("lolResults");
  if (!attempt) box.innerHTML = `<div class="empty">Building the pro slate + per-player history in the background - the Leaguepedia API is rate-limited, so the first load takes ~30–60s. This refreshes automatically.</div>`;
  try {
    const d = await (await fetch("/api/lol")).json();
    if (d.error || !(d.matches && d.matches.length)) {
      if (attempt < 9) {
        if (attempt >= 1) box.innerHTML = `<div class="empty">Still assembling the slate… (the wiki API pages slowly) - auto-retrying.</div>`;
        setTimeout(() => loadLoL(attempt + 1), 9000);
        return;
      }
      box.innerHTML = `<div class="empty">${d.error || "No LoL data available."}</div>`;
      return;
    }
    _lolData = d;
    _lolp6 = { picks: d.picks || [], payouts: d.payouts || {}, sel: new Set() };
    renderLoL();
    renderLoLPick6();
  } catch (e) {
    if (attempt < 9) { setTimeout(() => loadLoL(attempt + 1), 9000); return; }
    box.innerHTML = `<div class="empty">LoL unavailable.</div>`;
  }
}

function renderLoL() {
  const box = $("lolResults");
  const ms = (_lolData && _lolData.matches) || [];
  $("lolSummary").innerHTML = ms.length
    ? `<span class="leanchip">${ms.length} matches</span> <span class="leanchip">${(_lolp6.picks || []).length} Pick 6 leans</span>` : "";
  if (!ms.length) { box.innerHTML = `<div class="empty">No matches loaded yet - retry in a moment (the wiki API rate-limits cold loads).</div>`; return; }
  const side = (r) => (r || []).map((p) => `<div class="lol-prow">
      <span class="lol-role">${p.role || "-"}</span>
      <span class="lol-pname">${p.player}${p.champs && p.champs.length ? `<span class="lol-champs">${p.champs.slice(0, 3).join(" · ")}</span>` : ""}</span>
      <span class="lol-stat">K <b>${p.kills}</b></span>
      <span class="lol-stat">A <b>${p.assists}</b></span>
      <span class="lol-stat">CS <b>${p.cs}</b></span>
    </div>`).join("");
  box.innerHTML = ms.map((m) => {
    const wp = (m.win1 != null)
      ? `<div class="lol-wp"><span class="lol-wpbar"><span style="width:${m.win1}%"></span></span>
         <span class="small"><b>${m.team1}</b> ${m.win1}% vs ${m.win2}% <b>${m.team2}</b> · win the bo${m.bo}</span></div>` : "";
    return `<div class="lol-match">
      <div class="lol-mhead"><span class="legtag">${m.league}</span> <b>${m.team1}</b> <span class="small">vs</span> <b>${m.team2}</b> <span class="small">· bo${m.bo} · ${m.date}</span></div>
      ${wp}
      <div class="lol-teams">
        <div class="lol-team"><div class="lol-thdr">${m.team1}</div>${side(m.roster1)}</div>
        <div class="lol-team"><div class="lol-thdr">${m.team2}</div>${side(m.roster2)}</div>
      </div></div>`;
  }).join("");
}

let _lolFutWired = false;
function initLoLFutures() {
  const sel = $("lolFutSel");
  const ts = (_lolData && _lolData.tournaments) || [];
  if (!ts.length) { sel.innerHTML = `<option value="">- load the slate first -</option>`; return; }
  if (sel.dataset.filled === "1") return;
  sel.dataset.filled = "1";
  sel.innerHTML = ts.map((t) => `<option value="${encodeURIComponent(t.page)}">${t.league} - ${t.label}</option>`).join("");
}
async function loadLoLFutures() {
  const box = $("lolFutResults"), page = $("lolFutSel").value;
  if (!page) { box.innerHTML = `<div class="empty">Load the slate first.</div>`; return; }
  box.innerHTML = `<div class="empty">Simulating the tournament (Elo + bracket, thousands of runs)…</div>`;
  try {
    const d = await (await fetch(`/api/lol/futures?page=${page}`)).json();
    if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    const rows = (d.teams || []).filter((t) => t.champion > 0 || t.playoffs > 1).map((t, i) => `
      <div class="lol-frow">
        <span class="lol-frank">${i + 1}</span>
        <span class="lol-fteam">${t.team} <span class="small" style="color:var(--faint)">Elo ${t.elo}</span></span>
        <span class="lol-fstat"><span class="small">playoffs</span> <b>${t.playoffs}%</b></span>
        <span class="lol-fstat"><span class="small">champion</span> <b class="ev pos">${t.champion}%</b></span>
      </div>`).join("");
    box.innerHTML = `<div class="small" style="margin-bottom:6px">${d.n_teams} teams · ${d.games_left} games left · ${nf(d.n_sims)} sims. <i>${d.note}</i></div>${rows}`;
  } catch (e) { box.innerHTML = `<div class="empty">Futures unavailable.</div>`; }
}

function toggleLoLPick6(i) {
  const inp = document.querySelectorAll("#lolPick6 .p6row input")[i];
  if (_lolp6.sel.has(i)) _lolp6.sel.delete(i);
  else if (_lolp6.sel.size < 6) _lolp6.sel.add(i);
  else { if (inp) inp.checked = false; return; }
  const row = document.querySelectorAll("#lolPick6 .p6row")[i];
  if (row) row.classList.toggle("on", _lolp6.sel.has(i));
  renderLoLP6Tally();
}
function renderLoLPick6() {
  const box = $("lolPick6");
  if (!_lolp6.picks.length) { box.innerHTML = `<div class="empty">No Pick 6 leans yet - load the slate first.</div>`; return; }
  const rows = _lolp6.picks.map((p, i) => {
    const on = _lolp6.sel.has(i);
    return `<label class="p6row${on ? " on" : ""}">
      <input type="checkbox" ${on ? "checked" : ""} onchange="toggleLoLPick6(${i})">
      <span class="p6side ${p.side === "More" ? "more" : "less"}">${p.side} ${p.line}</span>
      <span class="p6name">${p.player} <span class="p6stat">${p.stat} · ${p.role}</span></span>
      <span class="p6game">${p.league}</span>
      <span class="p6prob"><b>${p.prob}%</b><span class="p6proj">proj ${p.proj}</span></span>
    </label>`;
  }).join("");
  box.innerHTML = `<div id="lolP6tally" class="p6tally"></div><div class="small" style="margin:2px 0 8px">Kills / assists / CS from a correlated per-map sim (kills zero-sum across the two teams). DK &amp; PrizePicks set the line - take our More/Less where it clears theirs.</div><div class="p6list">${rows}</div>`;
  renderLoLP6Tally();
}
function renderLoLP6Tally() {
  const t = $("lolP6tally");
  if (!t) return;
  const n = _lolp6.sel.size;
  if (n < 2) { t.innerHTML = `<span class="small">Pick <b>2–6</b> props (all must hit). ${n} selected.</span>`; return; }
  let prob = 1;
  const sameM = {};
  _lolp6.sel.forEach((i) => { prob *= _lolp6.picks[i].prob / 100; sameM[_lolp6.picks[i].matchup] = (sameM[_lolp6.picks[i].matchup] || 0) + 1; });
  const pay = _lolp6.payouts[String(n)] || null;
  const ev = pay ? Math.round((prob * pay - 1) * 100) : null;
  const corr = Object.values(sameM).some((c) => c > 1)
    ? ` <span class="small" style="color:var(--muted)">⚠ picks share a match - correlation shifts the true chance</span>` : "";
  t.innerHTML = `<b>${n}-pick</b> · all-hit chance <b>${(prob * 100).toFixed(1)}%</b>${pay ? ` · pays <b>${pay}×</b> · EV <b class="${ev >= 0 ? "ev pos" : "ev neg"}">${ev >= 0 ? "+" : ""}${ev}%</b>` : ""}${corr}`;
}

function _pxCells(x) {  // Kalshi ¢ + edge cells ( - when unmatched)
  const k = x.kalshi_cents != null ? `${x.kalshi_cents}¢` : "-";
  const e = x.edge != null ? `<span class="${x.edge >= 0 ? "ev pos" : "ev neg"}">${x.edge >= 0 ? "+" : ""}${x.edge}</span>` : "-";
  return `<span class="fr-num">${k}</span><span class="fr-num">${e}</span>`;
}

function renderRaceMarket() {
  const d = _raceData; if (!d) return;
  const isF1 = d.sport === "f1", m = _raceMarket;
  let html;
  if (m === "drivers") {
    html = `<div class="futrow rcrowD rchead"><span class="fr-rank">#</span><span class="fr-team">Driver</span>
      <span class="fr-num">Title</span><span class="fr-num">Kalshi</span><span class="fr-num">Edge</span>
      <span class="fr-num">Proj pts</span><span class="fr-num">Wins</span></div>`
      + d.drivers.filter((x) => x.title_pct > 0 || x.exp_wins >= 0.3).slice(0, 24).map((x, i) => `
        <div class="futrow rcrowD"><span class="fr-rank">${i + 1}</span>
          <span class="fr-team"><b>${x.name}</b>${isF1 ? `<span class="small"> ${x.constructor}</span>` : ""}</span>
          <span class="fr-num"><b>${x.title_pct}%</b></span>${_pxCells(x)}
          <span class="fr-num">${x.proj_points}</span><span class="fr-num">${x.exp_wins}</span></div>`).join("");
  } else if (m === "constructors") {
    html = `<div class="futrow rcrowR rchead"><span class="fr-rank">#</span><span class="fr-team">Constructor</span><span class="fr-num">Title</span><span class="fr-num"></span><span class="fr-num"></span></div>`
      + (d.constructors || []).filter((c) => c.title_pct >= 0.1).map((c, i) =>
        `<div class="futrow rcrowR"><span class="fr-rank">${i + 1}</span><span class="fr-team"><b>${c.name}</b></span>
         <span class="fr-num"><b>${c.title_pct}%</b></span><span class="fr-num"></span><span class="fr-num"></span></div>`).join("");
  } else {
    const [kind, idx] = m.split(":");
    const race = d.races[+idx];
    const list = kind === "pole" ? race.pole : race.winner;
    const note = race.priced ? "" : ` <span class="small" style="color:var(--muted)">- model only; Kalshi prices appear once it's the next race</span>`;
    const wx = race.wet_prob != null
      ? `<div class="small" style="color:var(--muted);margin:-2px 0 6px">🌧️ ${Math.round(race.wet_prob * 100)}% wet-race risk${race.avg_wind ? ` · 💨 ${race.avg_wind} km/h avg` : ""}${race.circuit ? ` · ${race.circuit}` : ""} <span style="color:var(--faint)">(historical race-day climate; wet races scramble the order)</span></div>` : "";
    const rt = fmtStartTime(race.start);
    const startLine = rt ? `<div class="starttime" style="margin:0 0 5px">🕒 Green flag ${rt}</div>` : "";
    html = `<div class="teamhdr" style="margin:0 0 2px">${race.name} - ${kind === "pole" ? "🏁 Pole" : "🏆 Race winner"} odds${note}</div>${startLine}${wx}`
      + `<div class="futrow rcrowR rchead"><span class="fr-rank">#</span><span class="fr-team">Driver</span><span class="fr-num">Model</span><span class="fr-num">Kalshi</span><span class="fr-num">Edge</span></div>`
      + list.map((x, i) => `<div class="futrow rcrowR"><span class="fr-rank">${i + 1}</span>
          <span class="fr-team"><b>${x.name}</b>${x.team ? `<span class="small"> ${x.team}</span>` : ""}</span>
          <span class="fr-num"><b>${x.pct}%</b></span>${_pxCells(x)}</div>`).join("");
  }
  $("raceTable").innerHTML = html;
}

async function startDeepRun() {
  const btn = $("deepBtn");
  if (btn) { btn.disabled = true; btn.textContent = "starting…"; }
  try { await fetch("/api/baseball/futures/deep", { method: "POST" }); } catch (e) {}
  watchFeatured();
}

async function startNflDeepRun() {
  const btn = $("nflDeepBtn");
  if (btn) { btn.disabled = true; btn.textContent = "starting…"; }
  try { await fetch("/api/sim/rerun?sport=nfl_deep", { method: "POST" }); } catch (e) {}
  watchFeatured();
}

function deepBar(s) {
  const pct = Math.max(0, Math.min(100, s.pct || 0));
  const eta = s.eta_sec != null ? `~${Math.max(1, Math.ceil(s.eta_sec / 60))} min left` : "estimating…";
  return `<div class="deepbar-wrap">
    <div class="small">⚡ <b>Deep pitch-by-pitch sim running</b> - every pitch, hit &amp; walk across <b>${(s.total || 0).toLocaleString()}</b> seasons.
      <span style="color:var(--muted)">Keep using the app; it runs in the background and caches when done.</span></div>
    <div class="deepbar"><div class="deepbar-fill" style="width:${pct}%"></div></div>
    <div class="small" style="display:flex;justify-content:space-between">
      <span>${(s.done || 0).toLocaleString()} / ${(s.total || 0).toLocaleString()} seasons · ${eta}</span><span><b>${pct}%</b></span></div>
  </div>`;
}

// ---------------------------------------------------------------------------
// "What happened" - day-over-day history of the nightly deep run.
//
// Every stored day describes the move from the PREVIOUS run to itself, so the
// day you are looking at always answers "what changed to get here", including
// today. The pp figures next to each line are measured, not inferred: each one
// is a paired counterfactual run with that single player reverted (see
// deep_history.attribute), which is why some lines have a number and others say
// the change had no measurable effect.
let _histDate = null;
let _histFrom = null;                   // set = range mode, one combined box

async function loadDeepHistory(date, from) {
  const box = $("deepHistory");
  if (!box) return;
  _histFrom = from || null;
  box.innerHTML = `<div class="histwrap"><div class="small" style="color:var(--muted)">Loading what changed…</div></div>`;
  try {
    // A range asks the server to merge every run in the window into ONE answer.
    // Reading a week as seven boxes is how +3 on Monday and -4 on Thursday get
    // read as two moves rather than as a -1 week.
    const q = from
      ? `?from=${encodeURIComponent(from)}&to=${encodeURIComponent(date || "")}`
      : (date ? `?date=${encodeURIComponent(date)}` : "");
    renderDeepHistory(await (await fetch("/api/baseball/futures/deep/history" + q)).json());
  } catch (e) {
    box.innerHTML = `<div class="histwrap"><div class="small" style="color:var(--muted)">Couldn't load run history.</div></div>`;
  }
}

// "last N days" shortcut: the window ends at the newest run and reaches back N.
window.histSpan = (days) => {
  const ds = _histDates || [];
  if (!ds.length) return;
  const to = ds[0];
  const from = ds[Math.min(ds.length - 1, Math.max(0, days - 1))];
  loadDeepHistory(to, days <= 1 ? null : from);
};
let _histDates = [];

function _histLine(s) {
  // Colour only the measured effect, so the sentence itself stays readable.
  // Matches "+4.1pp" and "+4.1 ± 0.5pp" - the error bar is part of the figure.
  const m = String(s).match(/^(.*?)\s\s([+-][\d.]+(?:\s±\s[\d.]+)?pp)$/);
  if (!m) return `<li>${escapeHtml(s)}</li>`;
  const up = m[2].startsWith("+");
  return `<li>${escapeHtml(m[1])} <span class="histpp ${up ? "up" : "down"}">${escapeHtml(m[2])}</span></li>`;
}

function renderDeepHistory(d) {
  const box = $("deepHistory");
  if (!box) return;
  if (!d || d.empty || d.error) {
    box.innerHTML = `<div class="histwrap"><div class="histhead">📅 What happened</div>
      <div class="small" style="color:var(--muted)">${escapeHtml((d && (d.message || d.error)) || "No run history yet.")}</div></div>`;
    return;
  }
  _histDate = d.date;
  const dates = d.dates || [];
  _histDates = dates;
  const i = dates.indexOf(d.date);
  const newer = i > 0 ? dates[i - 1] : null;          // dates are newest-first
  const older = i >= 0 && i < dates.length - 1 ? dates[i + 1] : null;
  const oldest = dates[dates.length - 1] || d.date;
  const rng = !!d.range;
  const spanBtn = (n, lab) =>
    `<button class="track-mini${(rng ? d.days === n : n === 1) ? " primary-mini" : ""}"`
    + ` onclick="histSpan(${n})">${lab}</button>`;
  // From/to, with the single-day case being simply from = the previous run.
  const nav = `
    <div class="histnav">
      <button class="track-mini" ${older ? "" : "disabled"} onclick="loadDeepHistory('${older || ""}')">‹ prev</button>
      <input type="date" value="${escapeHtml(rng ? (d.from || oldest) : (d.prev_date || d.date))}"
             min="${escapeHtml(oldest)}" max="${escapeHtml(dates[0] || d.date)}"
             title="from"
             onchange="loadDeepHistory('${escapeHtml(d.to || d.date)}', this.value)"/>
      <span class="small" style="color:var(--muted)">→</span>
      <input type="date" value="${escapeHtml(d.to || d.date)}"
             min="${escapeHtml(oldest)}" max="${escapeHtml(dates[0] || d.date)}"
             title="to"
             onchange="loadDeepHistory(this.value, ${rng ? `'${escapeHtml(d.from || oldest)}'` : "null"})"/>
      <button class="track-mini" ${newer ? "" : "disabled"} onclick="loadDeepHistory('${newer || ""}')">next ›</button>
    </div>
    <div class="histnav" style="margin-top:4px">
      ${spanBtn(1, "1 day")}${spanBtn(3, "3 days")}${spanBtn(7, "1 week")}${spanBtn(14, "2 weeks")}
      ${rng ? `<span class="small" style="color:var(--muted)">combined over <b>${d.days}</b> runs, ${escapeHtml(d.from || "")} → ${escapeHtml(d.to || "")}</span>` : ""}
    </div>`;

  const teams = (d.teams || []).filter((t) => (t.what || []).length);
  const body = teams.length
    ? teams.map((t) => {
        const mv = t.move || 0;
        const cls = mv > 0 ? "up" : mv < 0 ? "down" : "flat";
        const arrow = (t.ws_prev != null)
          ? `<span class="small" style="color:var(--muted)">WS ${t.ws_prev}% → ${t.ws}%</span>` : "";
        return `<div class="histteam">
          <div class="histteam-hd"><b>${escapeHtml(t.name)}</b>
            <span class="histmove ${cls}">${mv > 0 ? "+" : ""}${mv.toFixed(1)}pp</span>
            ${arrow}</div>
          <ul class="histwhat">${(t.what || []).map(_histLine).join("")}</ul>
        </div>`;
      }).join("")
    : `<div class="small" style="color:var(--muted)">Nothing moved between these two runs - no roster changes and no games played.</div>`;

  const a = d.attribution || {};
  const note = a.priced
    ? `${a.priced} change${a.priced === 1 ? "" : "s"} priced by re-running the season with that one player reverted, on the same seeds - ${a.batches}×${(a.per_batch || 0).toLocaleString()} paired seasons each. The ± on a figure is measured from the spread across those runs, so it reflects that change rather than an assumed constant; anything not clearly separated from zero reads "no measurable effect" instead of a number.${a.skipped ? ` ${a.skipped} more change${a.skipped === 1 ? " is" : "s are"} listed without a figure.` : ""}`
    : `Changes are listed; measured pp figures appear once a run has priced them.`;

  box.innerHTML = `<div class="histwrap">
    <div class="histhead">📅 What happened
      <span class="small" style="color:var(--muted);font-weight:400">
        ${d.prev_date ? `changes from ${escapeHtml(d.prev_date)} → ${escapeHtml(d.date)}` : `first stored run (${escapeHtml(d.date)})`}</span>
    </div>
    ${nav}
    ${body}
    <div class="small" style="color:var(--muted);margin-top:8px">${escapeHtml(note)}</div>
  </div>`;
}

// Wall-clock time a cached sim was generated (seconds since epoch) from its age.
const _genTime = (age) => (Date.now() / 1000) - (age || 0);

// True while the Featured sub-view is the one on screen (so we don't reload a
// board the user isn't looking at).
function _featuredVisible() {
  const card = $("featCard");                     // on screen only inside a Season view (never in #parking)
  return !!card && !!card.offsetParent;
}

// Watch the current sport's sim: drive the MLB deep progress bar while a run is in
// flight, and - crucially - reload the board whenever a NEWER run lands (kicked by
// the button or the nightly scheduler), so the page updates itself without a manual
// refresh. Keeps a slow heartbeat when idle so a midnight rerun is picked up.
async function watchFeatured() {
  clearTimeout(_deepTimer);
  const prog = $("deepProg");
  let delay = 60000;
  try {
    if (_featSport === "mlb") {
      const s = await (await fetch("/api/baseball/futures/deep/status")).json();
      if (s.running) {
        if (prog) prog.innerHTML = deepBar(s);
        delay = 3000;
      } else if (s.queued) {
        // Clicked, accepted, not yet started (the sim owner picks it up within
        // seconds; on a fresh boot it waits out the startup grace first).
        if (prog) prog.innerHTML = `<div class="small">⏳ <b>Deep sim queued</b> — starting shortly…</div>`;
        delay = 3000;
      } else if (s.pc_pending_s != null) {
        // Handed to the PC (it's on): pc_loop picks the request up within its
        // 10-minute cycle, the desktop run is minutes, and the upload lands
        // here as a newer run -- which the branch below reloads on its own.
        // The server runs it itself only if the PC hasn't answered in 45 min.
        if (prog) prog.innerHTML = `<div class="small">🖥️ <b>Deep sim handed to your PC</b> — requested ${agoStr(s.pc_pending_s)}; it picks the job up within 10 min and the board refreshes here when the upload lands.</div>`;
        delay = 15000;
      } else {
        // A run that ended badly used to be indistinguishable from one that
        // never started: the calendar just didn't move. Say what happened.
        const last = s.last || {};
        const endedAgo = last.ended ? (Date.now() / 1000 - last.ended) : null;
        if (prog && endedAgo != null && endedAgo < 86400 &&
            (last.phase === "error" || last.phase === "empty")) {
          prog.innerHTML = `<div class="small" style="color:var(--muted)">⚠️ last deep run ${
            last.phase === "error" ? `failed: ${escapeHtml(String(last.err || "unknown error"))}`
            : "finished but declined to publish (kept the previous board — usually partial roster data)"} · ${agoStr(endedAgo)}</div>`;
        } else if (prog) prog.innerHTML = "";
        const newGen = s.age_sec != null ? _genTime(s.age_sec) : 0;
        const firstDeep = !_boardData || _boardData.engine !== "deep";
        const newer = newGen > _featGenTime + 20;      // a fresh run finished
        if (s.ready && (firstDeep || newer) && _featuredVisible()) {
          loadFeatured(); return;                      // loadFeatured re-arms the watcher
        }
      }
    } else if (_featSport === "nfl") {
      // Same shape as the MLB watcher, off the NFL deep run's status: the bar
      // while it runs, "queued" / "handed to your PC" while it waits, and a
      // reload the moment a newer run lands.
      const s = await (await fetch("/api/nfl/deep/status")).json();
      if (s.running) {
        if (prog) prog.innerHTML = deepBar(s).replace("Deep pitch-by-pitch sim running", "Deep play-by-play NFL season running").replace("every pitch, hit &amp; walk", "every snap, drive &amp; kick");
        delay = 3000;
      } else if (s.queued) {
        if (prog) prog.innerHTML = `<div class="small">⏳ <b>Deep season queued</b> — starting shortly…</div>`;
        delay = 3000;
      } else if (s.pc_pending_s != null) {
        if (prog) prog.innerHTML = `<div class="small">🖥️ <b>Deep season handed to your PC</b> — requested ${agoStr(s.pc_pending_s)}; the board refreshes here when the upload lands.</div>`;
        delay = 15000;
      } else {
        const last = s.last || {};
        const endedAgo = last.ended ? (Date.now() / 1000 - last.ended) : null;
        if (prog && endedAgo != null && endedAgo < 86400 && (last.phase === "error" || last.phase === "empty")) {
          prog.innerHTML = `<div class="small" style="color:var(--muted)">⚠️ last deep season ${last.phase === "error" ? `failed: ${escapeHtml(String(last.err || "unknown error"))}` : "finished but declined to publish (kept the previous board — the quality gate)"} · ${agoStr(endedAgo)}</div>`;
        } else if (prog) prog.innerHTML = "";
        const newGen = s.age_sec != null ? _genTime(s.age_sec) : 0;
        const firstDeep = !_boardData || _boardData.engine !== "deep";
        const newer = newGen > _featGenTime + 20;
        if (s.ready && (firstDeep || newer) && _featuredVisible()) {
          loadFeatured(); return;
        }
      }
    } else if (_featSport === "nba" || _featSport === "nhl") {
      // the season run: a bar is not worth it (one niced child, ~10 min);
      // say queued / handed to the PC, and reload when a newer run lands
      const s = await (await fetch(`/api/pro/season/${_featSport}/status`)).json();
      if (s.running || s.queued) {
        if (prog) prog.innerHTML = `<div class="small">⏳ <b>Season run ${s.running ? "running" : "queued"}</b> - every pair priced, then the seasons played; the board reloads here when it lands.</div>`;
        delay = 10000;
      } else if (s.pc_pending_s != null) {
        if (prog) prog.innerHTML = `<div class="small">🖥️ <b>Season run handed to your PC</b> - requested ${agoStr(s.pc_pending_s)}; the board refreshes here when the upload lands.</div>`;
        delay = 15000;
      } else {
        if (prog) prog.innerHTML = "";
        const newGen = s.age_sec != null ? _genTime(s.age_sec) : 0;
        if (s.ready && (!_boardData || _boardData.sport !== _featSport || newGen > _featGenTime + 20) && _featuredVisible()) {
          loadFeatured(); return;
        }
      }
    } else {
      const key = _featSport;                          // "f1" | "nascar"
      const st = (await (await fetch("/api/sim/status")).json())[key] || {};
      if (st.running) {
        delay = 5000;
      } else if (st.age_sec != null && _genTime(st.age_sec) > _featGenTime + 20 && _featuredVisible()) {
        loadFeatured(); return;
      }
    }
  } catch (e) {}
  _deepTimer = setTimeout(watchFeatured, delay);
}

function renderFeatured(d) {
  if (d.sport === "nba" || d.sport === "nhl") {
    const lg = d.sport.toUpperCase();
    const q = d.quality || {};
    $("featuredSummary").innerHTML =
      `<div class="small" style="margin-bottom:6px">Simulated <b>${d.n_sims.toLocaleString()}</b> seasons · ${d.n_games_left} games left${q.unscheduled ? ` + ${q.unscheduled} NBA Cup slots not yet on the schedule` : ""} · ${escapeHtml(d.note || "")}</div>
       <div class="small" style="margin-bottom:6px;color:var(--muted)">Edge = our % minus Kalshi's ask minus its taker fee, on whichever side (YES or NO) is better; a market whose book is one-sided or wider than 10¢ is marked <i>thin</i>. ${d.anchored ? "Each club's season-to-season uncertainty is read off the width of its own win-total ladder." : `Each club's true strength is drawn fresh every simulated season (sd up to ${d.noise} in log-odds, shrinking as it plays) - the width the backtest chose.`}</div>
       ${d.skill ? `<div class="small" style="margin-bottom:6px;color:#e0a040">⚠️ ${escapeHtml(d.skill)}</div>` : ""}
       <div style="margin-bottom:8px"><span class="deepbadge">${lg} season · ${d.n_sims.toLocaleString()} seasons</span>
         <span class="small" style="color:var(--muted);margin-left:6px">updated <b>${agoStr(d.age_sec)}</b> · reruns nightly</span>
         <button class="track-mini" style="margin-left:6px" onclick="rerunSim('${d.sport}', loadFeatured)">↻ rerun now</button></div>
       <div id="deepProg" style="margin-bottom:8px"></div>`;
    const groupsP = {};
    d.order.forEach((k) => { const m = d.markets[k]; (groupsP[m.group] = groupsP[m.group] || []).push([k, m.label + (m.listed ? "" : " (not listed)")]); });
    const ogP = Object.entries(groupsP).map(([g, items]) =>
      `<optgroup label="${g}">${items.map(([k, lbl]) => `<option value="${k}">${escapeHtml(lbl)}</option>`).join("")}</optgroup>`).join("");
    const curP = (_featMarket && d.markets[_featMarket]) ? _featMarket : d.order[0];
    _featMarket = curP;
    $("featuredResults").innerHTML = `
      <div class="futctl">
        <label class="small">Market</label>
        <select id="futMarket" onchange="_featMarket=this.value;renderFeaturedTable()">${ogP}</select>
        <input id="futSearch" placeholder="🔍 search team…" oninput="renderFeaturedTable()" autocomplete="off"/>
      </div>
      <div class="small" style="margin:2px 0 6px;color:var(--muted)">Click a team for its simulated season: record, projection, seeds and every remaining game with its chance.</div>
      <div id="futTeamDetail"></div>
      <div id="futTable"></div>`;
    $("futMarket").value = curP;
    renderFeaturedTable();
    return;
  }
  if (d.sport === "nfl") {
    const deepN = d.engine === "deep";
    const engineNoteN = deepN
      ? `<b>play-by-play deep engine</b> - every remaining game snap by snap, both units against each other, NFL tiebreakers, the full bracket; levels anchored to Kalshi's win totals`
      : `<b>roster-aware model</b> (projected wins → game-by-game season + full playoff bracket)`;
    const deepCtlN = deepN
      ? `<span class="deepbadge">⚡ deep engine · ${d.n_sims.toLocaleString()} seasons</span>
         <span class="small" style="color:var(--muted);margin-left:6px">updated <b>${agoStr(d.age_sec)}</b> · reruns nightly (auto-updates here) · ${nflRecsNote(d)}</span>
         <button class="track-mini" style="margin-left:6px" onclick="startNflDeepRun()">↻ rerun now</button>`
      : `<button class="track-mini" id="nflDeepBtn" onclick="startNflDeepRun()">⚡ Run the play-by-play deep season (~2,000 seasons)</button>`;
    $("featuredSummary").innerHTML =
      `<div class="small" style="margin-bottom:6px">Simulated <b>${d.n_sims.toLocaleString()}</b> seasons · ${d.n_games_left} games left · ${engineNoteN}. Pick a market and search any team - the count is how many of the ${d.n_sims.toLocaleString()} simulated seasons that team won it, next to our model %, Kalshi and Polymarket.</div>
       <div style="margin-bottom:8px">${deepCtlN}</div>
       <div id="deepProg" style="margin-bottom:8px"></div>`;
    const groupsN = {};
    d.order.forEach((k) => { const m = d.markets[k]; (groupsN[m.group] = groupsN[m.group] || []).push([k, m.label]); });
    const ogN = Object.entries(groupsN).map(([g, items]) =>
      `<optgroup label="${g}">${items.map(([k, lbl]) => `<option value="${k}">${lbl}</option>`).join("")}</optgroup>`).join("");
    const curN = (_featMarket && d.markets[_featMarket]) ? _featMarket : d.order[0];
    _featMarket = curN;
    $("featuredResults").innerHTML = `
      <div class="futctl">
        <label class="small">Market</label>
        <select id="futMarket" onchange="_featMarket=this.value;renderFeaturedTable()">${ogN}</select>
        <input id="futSearch" placeholder="🔍 search team…" oninput="renderFeaturedTable()" autocomplete="off"/>
      </div>
      <div class="small" style="margin:2px 0 6px;color:var(--muted)">${deepN ? "Click a team for its simulated season: record, projected wins, seeds, every remaining game with both teams' win probabilities, its units against the league, and the player lines." : "Click a team for its projected player stat lines (Sleeper projections; real stats blend in during the season)."}</div>
      <div id="futTeamDetail"></div>
      <div id="futTable"></div>`;
    $("futMarket").value = curN;
    renderFeaturedTable();
    return;
  }
  const engineNote = d.engine === "deep"
    ? `<b>deep pitch-by-pitch engine</b> - game-by-game, run-by-run`
    : `fast model (expected runs → Pythagorean)`;
  const deepCtl = d.engine === "deep"
    ? `<span class="deepbadge">⚡ deep engine · ${d.n_sims.toLocaleString()} seasons</span>
       <span class="small" style="color:var(--muted);margin-left:6px">updated <b>${agoStr(d.age_sec)}</b> · reruns nightly (auto-updates here)</span>
       <button class="track-mini" style="margin-left:6px" onclick="startDeepRun()">↻ rerun now</button>`
    : `<button class="track-mini" id="deepBtn" onclick="startDeepRun()">⚡ Run deep pitch-by-pitch sim (~4,000 seasons)</button>`;
  $("featuredSummary").innerHTML =
    `<div class="small" style="margin-bottom:6px">Simulated <b>${d.n_sims.toLocaleString()}</b> seasons · ${d.n_games_left} games left · ${engineNote}. Pick a market and search any team - the count is how many of the ${d.n_sims.toLocaleString()} simulated seasons that team won it, next to our model %, Kalshi and Polymarket.</div>
     <div style="margin-bottom:8px">${deepCtl}</div>
     <div id="deepProg" style="margin-bottom:8px"></div>
     <div id="deepHistory" style="margin-bottom:8px"></div>`;
  // Only the deep engine keeps a nightly history; the fast model isn't snapshotted.
  if (d.engine === "deep") loadDeepHistory(_histDate);
  // Grouped market dropdown (Titles / Season win totals).
  const groups = {};
  d.order.forEach((k) => { const m = d.markets[k]; (groups[m.group] = groups[m.group] || []).push([k, m.label]); });
  const optgroups = Object.entries(groups).map(([g, items]) =>
    `<optgroup label="${g}">${items.map(([k, lbl]) => `<option value="${k}">${lbl}</option>`).join("")}</optgroup>`).join("");
  const cur = (_featMarket && d.markets[_featMarket]) ? _featMarket : d.order[0];
  _featMarket = cur;
  $("featuredResults").innerHTML = `
    <div class="futctl">
      <label class="small">Market</label>
      <select id="futMarket" onchange="_featMarket=this.value;renderFeaturedTable()">${optgroups}</select>
      <input id="futSearch" placeholder="🔍 search team…" oninput="renderFeaturedTable()" autocomplete="off"/>
    </div>
    ${d.engine === "deep" ? `<div class="small" style="margin:2px 0 6px;color:var(--muted)">Click a team for its simulated season stat lines.</div>` : ""}
    <div id="futTeamDetail"></div>
    <div id="futTable"></div>`;
  $("futMarket").value = cur;
  renderFeaturedTable();
}

// MLB statsapi ids -> labels (stable ids; lets the cached board show them
// without waiting for a season-sim rerun).
const _MLB_DIV = { 200: "AL West", 201: "AL East", 202: "AL Central",
                   203: "NL West", 204: "NL East", 205: "NL Central" };
const _MLB_LG = { 103: "AL", 104: "NL" };
function _divChip(r) {
  const dv = _MLB_DIV[r.division] || (typeof r.division === "string" ? r.division : null);
  if (!dv) return "";
  const al = r.league === 103 || dv.startsWith("AL") || dv.startsWith("AFC");
  return ` <span class="divchip ${al ? "al" : "nl"}" title="division - only ONE team per division can win it, so never put two same-division teams in the same division-winner slip">${dv}</span>`;
}
function renderFeaturedTable() {
  const d = _boardData; if (!d) return;
  const m = d.markets[_featMarket]; if (!m) return;
  const q = (($("futSearch") || {}).value || "").toLowerCase().trim();
  let rows = m.teams;
  if (q) rows = rows.filter((r) => r.team.toLowerCase().includes(q) || (r.abbr || "").toLowerCase().includes(q));
  // Bold the cheaper book (the one you'd buy our side on).
  const bk = (r, book) => {
    const c = book === "Kalshi" ? r.kalshi_cents : r.poly_cents;
    if (c == null) return "-";
    return r.best_book === book ? `<b>${c}¢</b>` : `${c}¢`;
  };
  const maxc = Math.max(1, ...m.teams.map((r) => r.count));
  if (d.sport === "nba" || d.sport === "nhl") return renderProSeasonTable(d, m, rows, maxc);
  const head = `<div class="futrow futhead">
    <span class="fr-rank">#</span><span class="fr-team">Team</span>
    <span class="fr-count">Won (of ${d.n_sims.toLocaleString()} sims)</span>
    <span class="fr-num">Our</span><span class="fr-num">Kalshi</span><span class="fr-num">Poly</span><span class="fr-num">Edge</span></div>`;
  const deep = d.engine === "deep";
  const body = rows.map((r, i) => {
    const w = Math.round(100 * r.count / maxc);
    const ecls = r.edge == null ? "" : r.edge >= 0 ? "ev pos" : "ev neg";
    const click = (deep || d.sport === "nfl") && r.abbr ? ` futrow-click" onclick="openTeamDetail('${r.abbr}')` : "";
    return `<div class="futrow${click}">
      <span class="fr-rank">${i + 1}</span>
      <span class="fr-team"><b>${r.team}</b>${_divChip(r)}<span class="small"> ${nflRec(r)} · proj ${r.proj_wins}</span></span>
      <span class="fr-count"><span class="fr-bar" style="width:${w}%"></span><span class="fr-ct">${r.count.toLocaleString()} <span class="small">(${r.model_pct}%)</span></span></span>
      <span class="fr-num"><b>${r.model_pct}%</b></span>
      <span class="fr-num">${bk(r, "Kalshi")}</span>
      <span class="fr-num">${bk(r, "Polymarket")}</span>
      <span class="fr-num ${ecls}">${r.edge == null ? "-" : (r.edge >= 0 ? "+" : "") + r.edge}</span>
    </div>`;
  }).join("");
  const nflB = d.sport === "nfl";
  const mx = _featMarket === "division"
    ? `<div class="small" style="color:var(--muted);margin:2px 0 6px">⚠️ One winner per division - two teams with the <b>same division chip</b> can never both hit. Don't pair them in a slip.</div>`
    : _featMarket === "pennant"
      ? `<div class="small" style="color:var(--muted);margin:2px 0 6px">⚠️ ${nflB ? "One champion per conference - two <b>AFC</b> (or two <b>NFC</b>) teams can never both hit." : "One pennant per league - two <b>AL</b> (or two <b>NL</b>) teams can never both hit."} Don't pair them in a slip.</div>`
      : "";
  $("futTable").innerHTML = mx + head + (body || `<div class="empty">No team matches “${q}”.</div>`);
}

// NBA / NHL season markets: the same seven columns, Poly's slot holding the
// NO ask, the edge the better side's (both in the tooltip), thin books marked
function renderProSeasonTable(d, m, rows, maxc) {
  const c = (v) => (v == null ? "-" : `${v}¢`);
  const head = `<div class="futrow futhead">
    <span class="fr-rank">#</span><span class="fr-team">Team</span>
    <span class="fr-count">Won (of ${d.n_sims.toLocaleString()} sims)</span>
    <span class="fr-num">Our</span><span class="fr-num">YES</span><span class="fr-num">NO</span><span class="fr-num">Edge</span></div>`;
  const body = rows.map((r, i) => {
    const w = Math.round(100 * r.count / maxc);
    const ey = r.edge, en = r.edge_no;
    const best = (ey == null && en == null) ? null : ((en == null || (ey != null && ey >= en)) ? ["YES", ey] : ["NO", en]);
    const ecls = !best ? "" : best[1] >= 0 ? "ev pos" : "ev neg";
    const tip = `YES ${ey == null ? "-" : (ey >= 0 ? "+" : "") + ey} · NO ${en == null ? "-" : (en >= 0 ? "+" : "") + en} (net of Kalshi's fee)${r.spread != null ? ` · spread ${r.spread}¢` : ""}`;
    const rec = r.abbr ? `${d.sport === "nhl" ? `${r.wins}-${r.losses}-${r.otl || 0}` : nflRec(r)} · proj ${r.proj_wins}${r.proj_unit === "pts" ? " pts" : ""}` : "";
    const click = r.abbr ? ` futrow-click" onclick="openTeamDetail('${r.abbr}')` : "";
    return `<div class="futrow${click}">
      <span class="fr-rank">${i + 1}</span>
      <span class="fr-team"><b>${escapeHtml(r.team)}</b>${r.division ? ` <span class="divchip nl">${escapeHtml(r.division)}</span>` : ""}<span class="small"> ${rec}</span>${r.thin && r.kalshi_cents != null ? ` <span class="small" style="color:var(--muted)">thin</span>` : ""}</span>
      <span class="fr-count"><span class="fr-bar" style="width:${w}%"></span><span class="fr-ct">${r.count.toLocaleString()} <span class="small">(${r.model_pct}%)</span></span></span>
      <span class="fr-num"><b>${r.model_pct}%</b></span>
      <span class="fr-num">${c(r.kalshi_cents)}</span>
      <span class="fr-num">${c(r.no_cents)}</span>
      <span class="fr-num ${ecls}" title="${tip}">${best ? `${best[1] >= 0 ? "+" : ""}${best[1]} <span class="small">${best[0]}</span>` : "-"}</span>
    </div>`;
  }).join("");
  const one = { division: "One winner per division", pennant: "One champion per conference", champ: "One champion",
                best: "One club has the best record", worst: "One club has the worst record", seed1: "One No. 1 seed per conference" }[_featMarket];
  const mx = one ? `<div class="small" style="color:var(--muted);margin:2px 0 6px">⚠️ ${one} - two YES legs in this market can never both hit. Don't pair them in a slip.</div>` : "";
  const nl = m.fitted ? `<div class="small" style="color:var(--muted);margin:2px 0 6px">The NBA board is fitted to this ladder (each club's centre and width), so its rows carry no edge: a gap here is the fit's shape, not a mispriced market.</div>`
    : m.listed ? "" : `<div class="small" style="color:var(--muted);margin:2px 0 6px">Kalshi lists no market for this one right now - the model's figure alone.</div>`;
  $("futTable").innerHTML = mx + nl + head + (body || `<div class="empty">No team matches.</div>`);
}

function renderProSeasonTeam(d) {
  const r = d.record || {};
  const p = d.p || {};
  const nhl = d.league === "nhl";
  const seeds = Object.entries(d.seeds || {}).filter(([, v]) => v >= 0.5).map(([k, v]) => `<span class="chip">#${k} <b>${v}%</b></span>`).join(" ");
  const sched = (d.schedule || []).map((s) => `<tr><td>${s.date}</td><td>${s.home ? "vs" : "@"} ${s.opp}</td>
      <td><b>${(100 * s.p_win).toFixed(1)}%</b></td>${nhl ? `<td style="color:var(--muted)">${s.p_ot != null ? (100 * s.p_ot).toFixed(0) + "%" : "-"}</td>` : ""}</tr>`).join("");
  const lbl = { playoffs: "playoffs", playin: "play-in", div: "division", seed1: "No. 1 seed", best: nhl ? "Presidents' Trophy" : "best record",
                worst: "worst record", r2: "second round", cf: "conference final", final: "the Final", champ: "champion" };
  const chances = Object.entries(p).map(([k, v]) => `${lbl[k] || k} <b>${v}%</b>`).join(" · ");
  const anc = d.anchor ? ` · Kalshi's ladder centre ${d.anchor.market_wins} wins` : "";
  return `<div class="teamdetail">
    <div class="teamdetailhead"><b>${escapeHtml(d.team)}</b> <span class="small">${r.w}-${r.l}${nhl ? `-${r.otl} · ${r.pts} pts` : ""} · projected <b>${d.proj}</b> ${nhl ? "points" : "wins"} · ${(d.n_sims || 0).toLocaleString()} simulated seasons${anc}</span>
      <span class="tdclose" onclick="closeTeamDetail()">✕</span></div>
    <div class="small" style="margin:4px 0">${chances}</div>
    <div class="small" style="margin:2px 0 6px">conference place: ${seeds || "-"}</div>
    <div class="tdtbls"><div><table class="seasontbl"><thead><tr><th>Date</th><th>Game</th><th>${d.abbr} win</th>${nhl ? "<th>Past regulation</th>" : ""}</tr></thead><tbody>${sched}</tbody></table></div></div></div>`;
}

async function openTeamDetail(abbr) {
  const box = $("futTeamDetail");
  if (!box) return;
  const proLg = _boardData && (_boardData.sport === "nba" || _boardData.sport === "nhl") ? _boardData.sport : null;
  if (proLg) {
    box.innerHTML = `<div class="small" style="padding:8px">Loading ${abbr}'s simulated season…</div>`;
    box.scrollIntoView({ behavior: "smooth", block: "nearest" });
    try {
      const d = await (await fetch(`/api/pro/season/${proLg}/team?abbr=${encodeURIComponent(abbr)}`)).json();
      box.innerHTML = d.error ? `<div class="small" style="padding:8px">${escapeHtml(d.error)}</div>` : renderProSeasonTeam(d);
    } catch (e) {
      box.innerHTML = `<div class="small" style="padding:8px">Failed to load team.</div>`;
    }
    return;
  }
  const nfl = _boardData && _boardData.sport === "nfl";
  box.innerHTML = `<div class="small" style="padding:8px">Loading ${abbr} ${nfl ? "player projections" : "simulated season"}…</div>`;
  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  try {
    const d = await (await fetch(nfl ? `/api/nfl/team?abbr=${abbr}` : `/api/baseball/team?abbr=${abbr}`)).json();
    box.innerHTML = d.error ? `<div class="small" style="padding:8px">${d.error}</div>`
      : (nfl ? renderNflSeasonTeam(d) : renderTeamDetail(d));
  } catch (e) {
    box.innerHTML = `<div class="small" style="padding:8px">Failed to load team.</div>`;
  }
}

function renderNflSeasonTeam(d) {
  const rp = (v) => (v == null ? "" : ` <span class="rp">(${v})</span>`);
  const cell = (p, k) => `${p[k] ?? 0}${p.real ? rp(p.real[k]) : ""}`;
  const rows = (d.players || []).map((p) => `<tr>
      <td>${p.name} <span class="small">${p.pos}</span></td><td><b>${p.fpts}</b></td>
      <td>${cell(p, "pass_yd")}</td><td>${cell(p, "pass_td")}</td><td>${cell(p, "pass_int")}</td>
      <td>${cell(p, "rush_yd")}</td><td>${cell(p, "rush_td")}</td>
      <td>${cell(p, "rec")}</td><td>${cell(p, "rec_yd")}</td><td>${cell(p, "rec_td")}</td></tr>`).join("");
  const playersTbl = `<div><table class="seasontbl"><thead><tr><th>Player</th><th>FPTS</th>
      <th>PaYd</th><th>PaTD</th><th>INT</th><th>RuYd</th><th>RuTD</th><th>Rec</th><th>ReYd</th><th>ReTD</th></tr></thead>
      <tbody>${rows}</tbody></table></div>`;
  if (d.engine !== "deep") {
    return `<div class="teamdetail">
    <div class="teamdetailhead"><b>${d.team}</b> - projected <b>season-end</b> player stat lines <span class="small" style="color:var(--muted)">· ${d.source}${d.weeks_played ? ` · real stats through week ${d.weeks_played} in <span class="rp">(parentheses)</span>` : ""}</span>
      <span class="tdclose" onclick="closeTeamDetail()">✕</span></div>
    <div class="tdtbls">${playersTbl}</div></div>`;
  }
  // The deep run's team: record and projection, titles and seeds, then EVERY
  // remaining game with both sides' probabilities, the units against the
  // league, and the player lines underneath.
  const pct1 = (x) => (Math.round(x * 1000) / 10).toFixed(1);
  const seeds = Object.entries(d.seeds || {}).map(([k, v]) => `<span class="chip">#${k} <b>${v}%</b></span>`).join(" ");
  const sched = (d.schedule || []).map((s) => s.final
    ? `<tr class="small"><td>${s.week}</td><td>${s.home ? "vs" : "@"} ${s.opp}</td><td colspan="4" style="color:var(--muted)"><b>${s.result}</b> ${s.score}</td></tr>`
    : `<tr><td>${s.week}</td><td>${s.neutral ? "n" : s.home ? "vs" : "@"} ${s.opp}</td>
        <td><b>${pct1(s.p_win)}%</b> <span class="small" style="color:var(--muted)">win</span></td>
        <td><b>${pct1(s.p_loss)}%</b> <span class="small" style="color:var(--muted)">${s.opp}</span>${s.p_tie ? `<span class="small" style="color:var(--muted)"> · tie ${pct1(s.p_tie)}%</span>` : ""}</td>
        <td>${s.exp_margin >= 0 ? "+" : ""}${s.exp_margin}</td><td>${s.exp_total}</td></tr>`).join("");
  const u = d.units || {};
  const unitRows = (u.units || []).map((r) => `<tr><td>${r.stat}</td><td>${r.off}</td><td>${r.def}</td><td style="color:var(--muted)">${r.league}</td></tr>`).join("");
  const anchor = u.anchor && u.anchor.source
    ? `level ×${u.level} · engine read ${u.anchor.engine_margin >= 0 ? "+" : ""}${u.anchor.engine_margin} pts vs average, market ${u.anchor.market_margin >= 0 ? "+" : ""}${u.anchor.market_margin} (${u.anchor.source}, weight ${u.anchor.weight_market}) → ${u.anchor.target_margin >= 0 ? "+" : ""}${u.anchor.target_margin}`
    : `level ×${u.level}`;
  return `<div class="teamdetail">
    <div class="teamdetailhead"><b>${d.team}</b> <span class="small">${d.wins}-${d.losses}${d.ties ? `-${d.ties}` : ""} · projected <b>${d.proj_wins}</b> wins · ${(d.n_sims || 0).toLocaleString()} simulated seasons</span>
      <span class="tdclose" onclick="closeTeamDetail()">✕</span></div>
    <div class="small" style="margin:4px 0">playoffs <b>${d.p_playoffs}%</b> · division <b>${d.p_division}%</b> · No. 1 seed <b>${d.p_bye}%</b> · conference <b>${d.p_conf}%</b> · Super Bowl <b>${d.p_sb}%</b> · points ${d.exp_pf} for / ${d.exp_pa} against a season</div>
    <div class="small" style="margin:2px 0 6px">seeds: ${seeds || "-"}</div>
    <div class="tdtbls">
      <div><table class="seasontbl"><thead><tr><th>Wk</th><th>Game</th><th>${d.abbr} win</th><th>Opponent win</th><th>Margin</th><th>Total</th></tr></thead><tbody>${sched}</tbody></table></div>
      <div><table class="seasontbl"><thead><tr><th>Unit rate</th><th>Offence</th><th>Defence allows</th><th>League</th></tr></thead><tbody>${unitRows}</tbody></table>
        <div class="small" style="color:var(--muted);margin-top:4px">${anchor}</div></div>
    </div>
    <div class="small" style="margin:8px 0 2px;color:var(--muted)">Projected season-end player lines · ${d.source}</div>
    <div class="tdtbls">${playersTbl}</div></div>`;
}
window.openTeamDetail = openTeamDetail;
window.closeTeamDetail = () => { const b = $("futTeamDetail"); if (b) b.innerHTML = ""; };

function renderTeamDetail(d) {
  const av = (x) => (x == null ? "-" : x.toFixed(3).replace(/^0/, ""));
  const rp = (v) => (v == null ? "" : ` <span class="rp">(${v})</span>`);   // real in parens
  const ilTag = (r) => r.il ? ` <span class="iltag" title="On the injured list${r.status ? " (" + r.status + ")" : ""}">🏥 IL</span>` : "";
  const bnTag = (b) => b.role === "bench"
    ? ` <span class="small" style="color:var(--faint)" title="bench - enters as a pinch hitter or fill-in starter${b.ph_g ? ` (~${b.ph_g} simulated PH appearances/season)` : ""}">BN</span>`
    : b.role === "taxi"
      ? ` <span class="small" style="color:var(--faint)" title="taxi squad (optioned to the minors) - the sim called him up when injuries drained the MLB bench">AAA</span>` : "";
  const bat = d.batting.map((b) => {
    const r = b.real || {};
    if (!b.has_sim) {   // injured, no simulated line - real stats only
      return `<tr class="ilrow"><td>${b.name}${ilTag(b)}</td><td>${av(r.avg)}</td><td>${r.ops ? av(r.ops) : "-"}</td><td>${r.h ?? "-"}</td>
        <td>${r.hr ?? "-"}</td><td>${r.r ?? "-"}</td><td>${r.rbi ?? "-"}</td><td>${r.sb ?? "-"}</td><td>${r.bb ?? "-"}</td><td>${r.k ?? "-"}</td></tr>`;
    }
    return `<tr${b.il ? ' class="ilrow"' : ""}><td>${b.name}${bnTag(b)}${ilTag(b)}</td>
      <td>${av(b.avg)}${b.real ? rp(av(r.avg)) : ""}</td><td>${b.ops != null ? av(b.ops) : "-"}${r.ops ? rp(av(r.ops)) : ""}</td><td>${b.h}${rp(r.h)}</td>
      <td>${b.hr}${rp(r.hr)}</td><td>${b.r}${rp(r.r)}</td><td>${b.rbi}${rp(r.rbi)}</td>
      <td>${b.sb ?? 0}${rp(r.sb)}</td><td>${b.bb}${rp(r.bb)}</td><td>${b.k}${rp(r.k)}</td></tr>`;
  }).join("");
  const pit = d.pitching.map((p) => {
    const r = p.real || {};
    if (!p.has_sim) {
      return `<tr class="ilrow"><td>${p.name} <span class="small">${p.role || "P"}</span>${ilTag(p)}</td>
        <td>${r.ip ?? "-"}</td><td>${r.era != null ? r.era : "-"}</td><td>${r.whip ?? "-"}</td><td>${r.fip ?? "-"}</td><td>${r.k ?? "-"}</td>
        <td>${r.bb ?? "-"}</td><td>${r.h ?? "-"}</td><td>${r.hr ?? "-"}</td></tr>`;
    }
    return `<tr${p.il ? ' class="ilrow"' : ""}><td>${p.name} <span class="small">${p.role}</span>${ilTag(p)}</td>
      <td>${p.ip}${rp(r.ip)}</td><td>${p.era != null ? p.era : "-"}${p.real && r.era != null ? rp(r.era) : ""}</td>
      <td>${p.whip != null ? p.whip : "-"}${r.whip ? rp(r.whip) : ""}</td><td>${p.fip != null ? p.fip : "-"}${r.fip ? rp(r.fip) : ""}</td>
      <td>${p.k}${rp(r.k)}</td><td>${p.bb}${rp(r.bb)}</td><td>${p.h}${rp(r.h)}</td><td>${p.hr}${rp(r.hr)}</td></tr>`;
  }).join("");
  const phNote = d.ph_primary
    ? ` · primary pinch hitter (simmed): <b>${d.ph_primary.name}</b> ~${d.ph_primary.ph_g} PH apps/season` : "";
  return `<div class="teamdetail">
    <div class="teamdetailhead"><b>${d.team}</b> - projected <b>season-end</b> totals (current + simulated remainder, averaged over ${d.n_sims.toLocaleString()} deep seasons) <span class="small" style="color:var(--muted)">· current-season stats in <span class="rp">(parentheses)</span> · 🏥 IL players at the bottom · BN = bench${phNote}</span>
      <span class="tdclose" onclick="closeTeamDetail()">✕</span></div>
    <div class="tdtbls">
      <div><div class="tdcap">⚾ Batting <span class="small" style="color:var(--muted)">season-end projection (current)</span></div><table class="seasontbl"><thead><tr><th>Hitter</th><th>AVG</th><th>OPS</th><th>H</th><th>HR</th><th>R</th><th>RBI</th><th>SB</th><th>BB</th><th>K</th></tr></thead><tbody>${bat}</tbody></table></div>
      <div><div class="tdcap">🥎 Pitching <span class="small" style="color:var(--muted)">season-end projection (current)</span></div><table class="seasontbl"><thead><tr><th>Pitcher</th><th>IP</th><th>ERA</th><th>WHIP</th><th>FIP</th><th>K</th><th>BB</th><th>H</th><th>HR</th></tr></thead><tbody>${pit}</tbody></table></div>
    </div>
  </div>`;
}

let sportsLoaded = false;
async function loadSports() {
  if (!sportsLoaded) {
    const meta = await (await fetch("/api/sports/meta")).json();
    $("sportSel").innerHTML = Object.entries(meta).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
    sportsLoaded = true;
  }
  const box = $("sportResults");
  const key = $("sportSel").value;
  box.innerHTML = `<div class="empty">Loading ${key}…</div>`;
  $("sportSummary").innerHTML = "";
  try {
    const d = await (await fetch("/api/sports/" + key)).json();
    if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; _sportsData = null; return; }
    if (!d.events.length) { box.innerHTML = `<div class="empty">No open ${key} markets right now.</div>`; _sportsData = null; return; }
    _sportsData = d; _sportsKey = key;
    renderSports();
  } catch (e) {
    box.innerHTML = `<div class="empty">Failed to load.</div>`;
  }
}

let _sportsData = null, _sportsKey = null;

function renderSports() {
  const d = _sportsData; if (!d) return;
  const key = _sportsKey;
  const box = $("sportResults");
  let banner = "";
  if (d.racing_locked) {
    banner = `<div class="note" style="border:1px solid var(--accent);color:var(--accent)">🔒 Grid-based win model & edge picks for racing need the ${tierLabel("pro")} tier. <button class="track-mini primary-mini" onclick="window.bumpTier('pro')">Unlock</button></div>`;
  } else if (d.grid && d.grid.available) {
    const basis = d.grid.sim_used ? `race simulator (${d.grid.sim_drivers} drivers) + grid place-differential`
      : d.grid.form_used ? "grid + recent form" : "grid";
    const spr = d.grid.sprint_form ? " + Saturday's sprint result (freshest same-track pace)" : "";
    const prov = d.grid.provisional
      ? `<div class="small" style="margin:2px 0 8px;color:#e0a23a">⚠️ Grid is <b>provisional</b>: ${d.grid.provisional}. Penalties and the official starting order land once the real grid posts - the model updates automatically.</div>` : "";
    // F1: the overtaking class the win model runs on (fitted per class:
    // a locked pole converts ~7 in 10, an open one ~1 in 2). NASCAR shows its
    // track type the same way.
    const tt = d.grid.track_type;
    const trk = tt === "locked" ? " · <b>locked track</b>: the grid decides, pole converts ~7 in 10"
      : tt === "open" ? " · <b>open track</b>: passing is easy, pole converts ~1 in 2"
      : tt === "standard" ? " · standard track, pole converts ~1 in 2"
      : tt ? ` · ${escapeHtml(tt)} track` : "";
    banner = `<div class="small" style="margin:2px 0 8px">🏁 Model using <b>${d.grid.race}</b> ${basis}${spr} (${d.grid.series}, ${d.grid.field}-car field)${trk}. Edge = model win% − Kalshi price.</div>${prov}`;
  } else if (d.grid && !d.grid.available) {
    banner = `<div class="small" style="margin:2px 0 8px">🏁 ${d.grid.reason} - showing market-favorite picks until qualifying posts.</div>`;
  }
  // Summary: how many tradeable, the best value (lowest vig among liquid), arbs.
  const liquid = d.events.filter((e) => e.liquidity === "ok");
  const arbs = d.events.filter((e) => e.arbitrage_pct && e.liquidity === "ok" && e.arb_fee_est != null && e.arbitrage_pct - e.arb_fee_est > 0.5).length;
  const vigged = liquid.filter((e) => e.overround_pct != null);
  const bestVal = vigged.length ? vigged.reduce((a, b) => b.overround_pct < a.overround_pct ? b : a) : null;
  $("sportSummary").innerHTML = `<div class="leanrow">
    <span class="leanchip">${liquid.length}/${d.events.length} liquid</span>
    ${bestVal ? `<span class="leanchip">best value: <b>${bestVal.title.slice(0, 34)}</b> (vig ${bestVal.overround_pct}%)</span>` : ""}
    ${arbs ? `<span class="leanchip warn">${arbs} possible arb${arbs === 1 ? "" : "s"}</span>` : ""}
  </div>`;
  // Liquid markets first (real prices), then chronological; optionally hide thin.
  const hideThin = $("sportHideThin").checked;
  let events = d.events.slice();
  if (hideThin) events = events.filter((e) => e.liquidity === "ok");
  const rank = { ok: 0, thin: 1, none: 2 };
  events.sort((a, b) => (rank[a.liquidity] ?? 1) - (rank[b.liquidity] ?? 1)
    || (a.close_time || 1e18) - (b.close_time || 1e18));
  if (!events.length) { box.innerHTML = banner + `<div class="empty">All ${d.events.length} markets are thin/untraded. Uncheck "hide thin" to see them.</div>`; return; }
  let html = banner + events.map((e) => renderSportEvent(e, key)).join("");
  // Racing DFS: scenario-coherent DK lineups live under the win board.
  if ((key === "f1" || key === "nascar") && !d.racing_locked) {
    html += `<div id="racingDfs" style="margin-top:10px"></div>`;
  }
  box.innerHTML = html;
  if ((key === "f1" || key === "nascar") && !d.racing_locked) loadRacingDfs(key);
}

// ---- Racing DFS (scenario-coherent DK lineups) -----------------------------
// Small pools flip the DFS problem: with ~20 drivers the chalk build repeats
// dozens of times at any real field size, and place differential is zero-sum,
// so a lineup's ceiling is one coherent race SCRIPT. The server samples
// correlated finish orders from the same win model the board above shows,
// scores real DK points, and surfaces the optimal build per simulated race.
let _rdfsData = null, _rdfsEntrants = 2000;
async function loadRacingDfs(kind, attempt = 0) {
  const el = $("racingDfs");
  if (!el || _sportsKey !== kind) return;
  if (!attempt) el.innerHTML = `<div class="empty">Simulating the race for DK lineups…</div>`;
  try {
    const d = await (await fetch(`/api/racing/dfs?kind=${kind}`)).json();
    if (d.error || !d.available) {
      if (d.error && attempt < 8) { setTimeout(() => loadRacingDfs(kind, attempt + 1), 5000); return; }
      el.innerHTML = d.reason ? `<div class="small" style="color:var(--muted)">🏎️ DFS sim: ${d.reason}</div>` : "";
      return;
    }
    _rdfsData = d;
    renderRacingDfs();
  } catch (e) { el.innerHTML = ""; }
}
function renderRacingDfs() {
  const d = _rdfsData, el = $("racingDfs");
  if (!d || !el) return;
  const rows = d.drivers.slice(0, 12).map((dr) =>
    `<div class="sportout"><div class="left">
       <span class="oname">${dr.name} <span class="small" style="color:var(--muted)">P${dr.start}${dr.salary ? ` · $${(dr.salary / 1000).toFixed(1)}k` : ""}</span></span>
       <span class="small">proj <b>${dr.mean}</b> · ceiling <b>${dr.p95}</b> · own~${dr.own_pct}% · DNF ${dr.dnf_pct}% · <span title="ceiling per point of projected ownership - what separates builds in a 20-man pool">lev <b>${dr.leverage}</b></span></span>
     </div></div>`);
  let html = `<div class="small" style="margin:6px 0 4px"><b>🏎️ DK lineup sim</b> - ${d.race} · ${d.n_sims.toLocaleString()} correlated race sims. In a pool this small the chalk build duplicates and splits its prize; the lineups below are each the OPTIMAL build for one simulated race script, ranked by ceiling.</div>`;
  html += collapseRows(rows, "drivers");
  if (d.lineups && d.lineups.length) {
    html += `<div class="small" style="margin:8px 0 4px">Field size: <input id="rdfsEntrants" type="number" min="10" step="100" value="${_rdfsEntrants}" style="width:80px" onchange="_rdfsEntrants=Math.max(10,+this.value||2000);renderRacingDfs()"/> entrants <span style="color:var(--muted)">- duplicates rescale live (${d.own_note})</span></div>`;
    html += d.lineups.slice(0, 5).map((lu) => {
      const dupes = Math.round((lu.p_build || 0) * _rdfsEntrants * 10) / 10;
      const dcls = dupes >= 3 ? "ev neg" : dupes <= 0.5 ? "ev pos" : "";
      const names = (lu.cpt ? [`⭐ ${lu.cpt} (CPT)`] : []).concat(lu.drivers);
      return `<div class="bbgame" style="padding:8px">
        <div class="small"><b>${names.join(" · ")}</b>${lu.constructor ? ` · 🔧 ${lu.constructor}` : ""} <span style="color:var(--muted)">$${(lu.salary / 1000).toFixed(1)}k</span></div>
        <div class="small">proj <b>${lu.mean}</b> · ceiling <b>${lu.p95}</b> · <span class="${dcls}" title="expected copies of this exact build in the field (ownership-model estimate)">≈${dupes} dupes</span></div>
        <div class="small" style="color:var(--muted)">${lu.story}</div>
      </div>`;
    }).join("");
    if (d.chalk_warning) html += `<div class="small" style="color:var(--muted);margin-top:4px">${d.chalk_warning}</div>`;
  } else if (d.note) {
    html += `<div class="small" style="color:var(--muted);margin-top:4px">${d.note}</div>`;
  }
  el.innerHTML = html;
}

// ---- Weather edge ---------------------------------------------------------
let wxLoaded = false;
async function loadWeather() {
  if (!wxLoaded) {
    const meta = await (await fetch("/api/weather/meta")).json();
    $("wxCity").innerHTML = Object.entries(meta).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
    wxLoaded = true;
  }
  const box = $("wxResults");
  const city = $("wxCity").value;
  box.innerHTML = `<div class="empty">Loading ${city}…</div>`;
  try {
    let d = await (await fetch("/api/weather/" + city)).json();
    if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    if (!d.events.length) { box.innerHTML = `<div class="empty">No open ${d.city} temperature markets right now.</div>`; return; }
    // Date dropdown: all open market days for this city (+ an "All days" option).
    const dateSel = $("wxDate");
    if (dateSel) {
      const want = dateSel.value;
      const opts = `<option value="">All days</option>` +
        d.events.map((ev) => `<option value="${ev.date}">${ev.date}</option>`).join("");
      dateSel.innerHTML = opts;
      if (d.events.some((ev) => ev.date === want) || want === "") dateSel.value = want;
    }
    const pickDate = dateSel ? dateSel.value : "";
    d = Object.assign({}, d, { events: pickDate ? d.events.filter((ev) => ev.date === pickDate) : d.events });
    const cur = d.current;
    const curBox = cur ? `<div class="volbox">
      <div class="sellhead"><span class="sellaction">🌡️ ${d.city} - live now</span>
        <span class="small">${cur.temp_f != null ? `<b>${cur.temp_f}°F</b>` : ""}${cur.high_so_far_f != null ? ` · high so far <b>${cur.high_so_far_f}°</b>` : ""}</span></div>
      <div class="small">dew point <b>${cur.dew_point_f ?? "-"}°</b> · humidity <b>${cur.humidity_pct ?? "-"}%</b> · wind <b>${cur.wind_mph ?? "-"} mph</b> · pressure <b>${cur.pressure_hpa ?? "-"} hPa</b></div>
    </div>` : "";
    box.innerHTML = curBox + d.events.map((ev) => {
      const rows = collapseRows(ev.outcomes.map((o) => {
        const ec = o.edge_cents;
        const cls = ec == null ? "" : ec >= 7 ? "ev pos" : ec <= -7 ? "ev neg" : "";
        return `<div class="sportout">
          <div class="left">
            <span class="oname">${o.name}</span>
            <span class="small">Kalshi <b>${o.yes_ask != null ? o.yes_ask + "¢" : "-"}</b> · model fair <b>${o.fair_pct != null ? o.fair_pct + "%" : "-"}</b>${ec != null ? ` · edge <b class="${cls}">${ec >= 0 ? "+" : ""}${ec}¢</b>` : ""}</span>
          </div>
        </div>`;
      }), "ranges");
      const m = ev.model || {};
      const adj = (m.mean != null && m.forecast_high != null && Math.abs(m.mean - m.forecast_high) >= 0.5)
        ? ` <span style="color:var(--accent)">(adj ${m.mean}°)</span>` : "";
      const detail = m.mean != null
        ? `<div class="small">Model high <b>${m.mean}°</b> (forecast ${m.forecast_high}°${m.running_delta != null && Math.abs(m.running_delta) >= 0.5 ? `, running ${m.running_delta > 0 ? "+" : ""}${m.running_delta}° vs schedule` : ""}${m.high_so_far != null ? `, high so far ${m.high_so_far}°` : ""}, ±${m.sigma}° uncertainty)</div>`
        : "";
      const pick = ev.pick
        ? `<div class="note" style="border:1px solid var(--accent);color:var(--accent)">✅ Buy this one: <b>${ev.pick.name}</b> @ ${ev.pick.yes_ask}¢ → fair <b>${ev.pick.fair_pct}%</b> · <b>+${ev.pick.edge_cents}¢ edge</b></div>`
        : "";
      return `<div class="bbgame">
        <div class="top">
          <div class="matchup">${d.city} - high temp ${ev.date}</div>
          <div class="small" style="text-align:right">forecast high<br><b style="color:var(--text);font-size:1.1rem">${m.forecast_high != null ? m.forecast_high + "°F" : "n/a"}</b>${adj}</div>
        </div>
        ${detail}
        ${pick}
        <div class="sportouts">${rows}</div>
      </div>`;
    }).join("");
  } catch (e) {
    box.innerHTML = `<div class="empty">Failed to load.</div>`;
  }
}

// ---- Simulator ------------------------------------------------------------
let simInited = false;
async function initSim() {
  if (simInited) return;
  simInited = true;
  await fillSimKey();
  $("simBtn").addEventListener("click", runSim);
  $("simMode").addEventListener("change", simModeChange);
  // MLB DFS options only apply to the sim-driven MLB path.
  const dfsMlbToggle = () => {
    const sp = $("dfsSport").value;
    const isMlb = sp === "mlb";
    const isNfl = sp === "nfl";
    const isLol = sp === "lol";
    // Portfolio + contest controls apply to every DFS sport.
    const dfs = ["mlb", "ufc", "f1", "nascar", "nfl", "lol"].includes(sp);
    if ($("dfsMlbOpts")) $("dfsMlbOpts").classList.toggle("hidden", !dfs);
    if ($("dfsMlbHint")) $("dfsMlbHint").classList.toggle("hidden", !dfs);
    // Stacking is MLB-only here (NFL stacks QB+WR automatically for GPP).
    const stackLbl = $("dfsStack") ? $("dfsStack").closest("label") : null;
    if (stackLbl) stackLbl.classList.toggle("hidden", !isMlb);
    // Manual starting-grid override is racing-only (F1/NASCAR).
    const isRacing = sp === "f1" || sp === "nascar";
    if ($("dfsGridBox")) $("dfsGridBox").classList.toggle("hidden", !isRacing);
    // NFL has a fixed positional roster (1QB/2RB/3WR/1TE/1FLEX/1DST) + a week picker.
    const wk = $("dfsNflWeek");
    if (wk) {
      wk.classList.toggle("hidden", !isNfl);
      if (isNfl && !wk.dataset.filled) {
        wk.dataset.filled = "1";
        // "auto" first: the server reads the week off the slate itself (its
        // game dates, else DraftKings' kickoff, else the calendar). Week 1 used
        // to be the default, and an auto-loaded week-6 slate was built on
        // week-1 projections whenever nobody touched this box.
        let o = `<option value="0">Week: auto</option>`;
        for (let w = 1; w <= 18; w++) o += `<option value="${w}">Week ${w}</option>`;
        wk.innerHTML = o;
      }
    }
    // Regular DraftKings lineups vs preseason. Defaults to the calendar so it is
    // right in August without being told, and stays a manual override the rest of
    // the year (a September user testing a preseason slate is a real thing).
    const preLbl = $("dfsNflPreLbl");
    if (preLbl) {
      preLbl.classList.toggle("hidden", !isNfl);
      const cb = $("dfsNflPre");
      if (cb && !cb.dataset.wired) {
        cb.dataset.wired = "1";
        cb.addEventListener("change", () => setNflPreseason(cb.checked));
      }
      if (cb) cb.checked = nflPreseason;   // follow the shared flag on re-init
    }
    // Showdown vs Classic. Left on auto by default because the CSV already says
    // which it is - a showdown export lists every player twice, once as CPT.
    if ($("dfsNflMode")) $("dfsNflMode").classList.toggle("hidden", !isNfl);
    const rosterLbl = $("dfsRoster") ? $("dfsRoster").closest("label") : null;
    const fixed = isNfl || isMlb || isLol;
    if (rosterLbl) rosterLbl.classList.toggle("hidden", fixed);
    if ($("dfsMode")) $("dfsMode").classList.toggle("hidden", fixed);
    // The roster SIZE is DraftKings' choice per sport, not the user's: say
    // what it is instead of hiding a number box and hoping.
    const auto = $("dfsRosterAuto");
    if (auto) {
      const shapes = {
        mlb: "10 players - P·2, C, 1B, 2B, 3B, SS, OF·3 (set automatically)",
        nfl: "9 players - QB, RB·2, WR·3, TE, FLEX, DST (set automatically)",
        lol: "7 - CPT, TOP, JNG, MID, ADC, SUP, TEAM (set automatically)",
      };
      auto.textContent = shapes[sp] || "";
      auto.classList.toggle("hidden", !shapes[sp]);
    }
  };
  if ($("dfsSport")) { $("dfsSport").addEventListener("change", dfsMlbToggle); dfsMlbToggle(); }
  initDfsPicker();
  initDfsLookback();
  // A pasted CSV names its own sport; follow it so a baseball slate can never
  // be built with another sport's roster shape.
  if ($("dfsCsv") && !$("dfsCsv").dataset.detect) {
    $("dfsCsv").dataset.detect = "1";
    $("dfsCsv").addEventListener("input", () => {
      const det = dfsDetectSport($("dfsCsv").value);
      if (det && $("dfsSport").value !== det) {
        // each DFS page builds its own sports (its picker is hidden on a one-sport page): a file for another sport
        // is named and sent to its page, never built here under this page's heading
        const ok = _simAllowed(), fn = $("dfsFileName");
        if (ok && !ok.includes(det)) {
          const where = { nfl: "the NFL page", ufc: "the UFC page", f1: "the Racing page", nascar: "the Racing page",
            lol: "the LoL page" }[det];
          if (fn) {
            fn.textContent = where ? `⚠️ This looks like a ${det.toUpperCase()} file: open it on ${where}'s DFS view.`
              : `⚠️ This looks like a ${det.toUpperCase()} file, which no DFS page builds now (MLB is paused for the season).`;
            fn.style.color = "var(--hold)";
          }
          $("dfsCsv").value = "";                    // a Build must not post it under this page's sport
          return;
        }
        $("dfsSport").value = det;
        dfsMlbToggle();
      }
    });
  }
  // populate weather cities + baseball game list lazily
  try {
    const wx = await (await fetch("/api/weather/meta")).json();
    $("simWxCity").innerHTML = Object.entries(wx).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
    $("simWxCity").addEventListener("change", fillSimWxDates);
  } catch (e) {}
  $("simGameDate").value = todayET();
  $("simGameDate").addEventListener("change", fillSimGames);
}
function simModeChange() {
  const m = $("simMode").value;
  for (const g of ["price", "game", "weather"]) $("g_" + g).classList.toggle("hidden", m !== g);
  $("g_dfs").classList.toggle("hidden", m !== "dfs");
  // the owner's budget beside the DFS view's Build and entries controls (static/budget.js)
  if (m === "dfs" && typeof loadVigilBudget === "function") loadVigilBudget();
  if (m === "game") fillSimGames();
  if (m === "weather") fillSimWxDates();
}
async function fillSimWxDates() {
  const sel = $("simWxDate"); if (!sel) return;
  try {
    const d = await (await fetch("/api/weather/" + $("simWxCity").value)).json();
    const evs = (d.events || []).filter((e) => e.model);
    sel.innerHTML = evs.map((e) => `<option value="${e.date}">${e.date}</option>`).join("")
      || `<option value="">soonest</option>`;
  } catch (e) { sel.innerHTML = `<option value="">soonest</option>`; }
}
async function fillSimGames() {
  try {
    const d = await (await fetch("/api/baseball/today?date=" + $("simGameDate").value)).json();
    $("simGameSel").innerHTML = (d.games || []).map((g) =>
      `<option value="${g.game_pk}">${g.matchup}</option>`).join("") || `<option value="">no games</option>`;
  } catch (e) {}
}
async function runGameSim() {
  const box = $("simResults");
  const pk = $("simGameSel").value;
  if (!pk) { box.innerHTML = `<div class="empty">No game selected.</div>`; return; }
  simLoader(box, "Simulating this game thousands of times…");
  try {
    const d = await (await fetch(`/api/simulate/game?date=${$("simGameDate").value}&game_pk=${pk}&sims=${simRunsValue()}`)).json();
    if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    const scores = d.top_scores.map((s) => `${s.away}-${s.home} (${s.pct}%)`).join(" · ");
    let playerBlock = "";
    const ps = d.player_sim;
    if (ps && ps.has_players) {
      const tbl = (rows) => rows.map((r) =>
        `<div class="sportout"><div class="left"><span class="oname">${r.name}</span>
          <span class="small">hits <b>${r.hits}</b> · HR <b>${r.hr}</b> · TB <b>${r.tb}</b> · SB <b>${r.sb}</b> · DK <b>${r.dk}</b></span></div></div>`).join("");
      let pitBlock = "";
      if (ps.pitchers && ps.pitchers.length) {
        const prows = ps.pitchers.map((p) => {
          const kd = p.k_dist || {};
          const dist = [4, 5, 6, 7, 8].filter((L) => kd[L] != null).map((L) => `${L}+ <b>${kd[L]}%</b>`).join(" · ");
          return `<div class="sportout"><div class="left"><span class="oname">⚾ ${p.name}</span>
            <span class="small">~<b>${p.exp_k}</b> K · ${p.avg_ip} IP · <b>${p.avg_pitches}</b> pitches before relief · bullpen ~${p.bullpen_exp_k} K</span>
            <span class="small">Ks: ${dist}</span></div></div>`;
        }).join("");
        pitBlock = `<div class="small" style="margin:10px 0 4px"><b>🎲 Starting pitchers</b> - simulated (pitch count, relief, bullpen):</div><div class="sportouts">${prows}</div>`;
      }
      playerBlock = pitBlock + `<div class="small" style="margin:10px 0 4px"><b>🎲 Player-level sim</b> (lineups posted) - expected per game, sorted by DraftKings points:</div>
        <div class="teamhdr">${d.away}</div><div class="sportouts">${tbl(ps.players.away)}</div>
        <div class="teamhdr" style="margin-top:8px">${d.home}</div><div class="sportouts">${tbl(ps.players.home)}</div>`;
    } else {
      playerBlock = `<div class="small" style="margin-top:6px;color:var(--muted)">Team-level sim (per-player detail + speed/steals appears once the lineups are posted).</div>`;
    }
    box.innerHTML = `<div class="bbgame">
      <div class="matchup">${d.matchup}</div>
      <div class="kv" style="margin-top:6px">
        <span>${d.away} win <b>${ps && ps.has_players ? ps.away_win_pct : d.away_win_pct}%</b></span>
        <span>${d.home} win <b>${ps && ps.has_players ? ps.home_win_pct : d.home_win_pct}%</b></span>
      </div>
      <div class="kv"><span>Median total <b>${d.median_total}</b> runs (10–90%: ${d.p10_total}–${d.p90_total})</span>
        <span>Blowout (5+) <b>${d.blowout_pct}%</b></span><span>Shutout <b>${d.shutout_pct}%</b></span></div>
      <div class="small" style="margin-top:6px">Most likely scores (away-home): ${scores}</div>
      ${playerBlock}
    </div>`;
  } catch (e) { box.innerHTML = `<div class="empty">Failed.</div>`; }
}
async function runWxSim() {
  const box = $("simResults");
  const th = $("simWxTh").value, dir = $("simWxDir").value;
  box.innerHTML = `<div class="empty">Simulating high temp…</div>`;
  try {
    let url = `/api/simulate/weather?city=${$("simWxCity").value}&sims=${simRunsValue()}`;
    const wd = ($("simWxDate") || {}).value;
    if (wd) url += `&date=${wd}`;
    if (th) url += `&threshold=${th}&direction=${dir}`;
    const d = await (await fetch(url)).json();
    if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    const thLine = d.prob_threshold != null
      ? `<div class="note" style="border:1px solid var(--accent);color:var(--accent)">🎯 Chance the high is ${dir} ${th}°: <b>${d.prob_threshold}%</b></div>` : "";
    box.innerHTML = `<div class="bbgame">
      <div class="matchup">${d.city} - high ${d.date}</div>
      <div class="kv" style="margin-top:6px"><span>Forecast <b>${d.forecast_high}°</b></span>
        <span>Median <b>${d.median}°</b></span><span>Likely <b>${d.p10}°–${d.p90}°</b></span><span>Range ${d.low}°–${d.high}°</span></div>
      ${thLine}</div>`;
  } catch (e) { box.innerHTML = `<div class="empty">Failed.</div>`; }
}
function renderMlbDfs(d) {
  const lev = (v) => v == null ? "" : `<span style="color:${v >= 0 ? "var(--yes)" : "var(--muted)"}">lev ${v >= 0 ? "+" : ""}${v}</span>`;
  const sharpBadge = (v) => v == null ? "" :
    `<span class="badge ${v >= 12 ? "yes" : v <= -12 ? "no" : "hold"}" style="font-size:.68rem;padding:2px 7px" title="market boom% − ownership%">⚡${v >= 0 ? "+" : ""}${v}</span>`;

  const playerRow = (p) => {
    const star = p.sim ? "🎲" : "·";
    const own = p.own != null ? `<span class="dfs-own">${p.own}%</span>` : "";
    const unconf = p.confirmed === false
      ? ` <span class="ufc-debut" title="Not confirmed in a posted lineup - projected from DraftKings' season average, not our sim. Re-run closer to first pitch.">⚠️ unconfirmed</span>` : "";
    const role = p.role === "opener"
      ? ` <span class="ufc-debut" title="DraftKings lists this pitcher as an OPENER (the PO badge): a reliever scripted for 1-2 innings before handing off. Tiny ceiling, no win eligibility - usually a trap at the P slot.">🚫 opener</span>`
      : p.role === "bulk"
        ? ` <span class="dfs-chip" title="DraftKings lists this pitcher as the probable LONG RELIEVER (the PLR badge): the bulk arm expected to inherit the real innings behind an opener.">bulk arm</span>` : "";
    return `<div class="dfs-prow">
      <div class="dfs-pmain"><span class="legtag" title="${p.slot && p.slot !== p.pos ? `eligible: ${p.pos}` : ""}">${p.slot || p.pos}</span> <b>${p.name}</b>
        ${p.team ? `<span class="dfs-team">${p.team}</span>` : ""} ${sharpBadge(p.sharp)}${role}${unconf}</div>
      <div class="dfs-pmeta">$${p.salary.toLocaleString()} · <span title="simulated">${star}</span> proj <b>${p.proj}</b> · ceil ${p.ceil} · own ${own} ${lev(p.lev)}</div>
    </div>`;
  };

  const lineupCard = (ln, i) => {
    const cs = d.contest_sim && d.contest_sim.lineups && d.contest_sim.lineups[i];
    const winTxt = cs ? (cs.win_pct >= 1 ? `${cs.win_pct}%`
      : cs.win_pct > 0 ? `~1 in ${Math.round(100 / cs.win_pct).toLocaleString()}`
      : "<1 in 1M") : "";
    const csLine = cs ? `<div class="dfs-csrow">
        <span title="chance this lineup finishes 1st in the full field">win <b>${winTxt}</b></span>
        <span title="chance you finish in the paid places">cash <b>${cs.cash_pct}%</b></span>
        <span title="modeled return on your entry fee in this contest">ROI <b class="${cs.roi_pct >= 0 ? "ev pos" : "ev neg"}">${cs.roi_pct >= 0 ? "+" : ""}${cs.roi_pct}%</b></span></div>` : "";
    const stk = ln.stack ? `<span class="dfs-chip" title="primary stack${ln.stack.own != null ? ` · the field rosters these bats at ~${ln.stack.own}% (low = contrarian leverage)` : ""}">${ln.stack.team} ${ln.stack.n}-stack${ln.stack.n2 ? ` + ${ln.stack.team2} ${ln.stack.n2}` : ""}${ln.stack.own != null ? ` · ~${ln.stack.own}% owned` : ""}</span>` : "";
    const isBest = d.contest_sim && d.contest_sim.best_lineup_index === i;
    return `<div class="dfs-lineup${isBest ? " best" : ""}">
      <div class="dfs-lhead"><b>Lineup ${i + 1}${isBest ? " 👑" : ""}</b> ${stk}
        <span class="dfs-ltot">$${ln.salary.toLocaleString()} · proj <b>${ln.proj}</b> · ceil <b class="ev pos">${ln.ceil}</b> · own Σ ${ln.own_sum}%</span></div>
      ${csLine}
      <div class="dfs-players">${ln.players.map(playerRow).join("")}</div>
    </div>`;
  };

  // Leverage board - Vigil's edge: production the field under-rosters + the
  // betting market's read (sharp).
  let boardHtml = "";
  if (d.leverage_board && d.leverage_board.length) {
    const rows = d.leverage_board.map((p) => `<div class="dfs-brow">
      <div><b>${p.name}</b> <span class="dfs-team">${p.team || ""}</span></div>
      <div class="dfs-bmeta">$${p.salary.toLocaleString()} · proj ${p.proj} · own ${p.own ?? "–"}% · ${lev(p.lev)} ${sharpBadge(p.sharp)}</div>
    </div>`).join("");
    boardHtml = `<div class="dfs-board">
      <div class="dfs-btitle">🎯 Leverage board <span class="dfs-sub">under-owned production · ⚡ = betting market likes him more than the field (Vigil edge)</span></div>
      ${rows}</div>`;
  }

  let expHtml = "";
  if (d.n_lineups > 1 && d.exposure && d.exposure.length) {
    const chips = d.exposure.map((e) => `<span class="dfs-chip">${e.name} <b>${e.pct}%</b></span>`).join("");
    expHtml = `<details class="dfs-exp"><summary>Exposure across ${d.n_lineups} lineups</summary><div class="dfs-chips">${chips}</div></details>`;
  }

  const padWarn = d.auto_padded
    ? `<div class="dfs-note" style="border-color:#e0a23a;color:#e0a23a">⚠️ Not enough confirmed starters to fill a roster (lineups may not be posted yet), so gaps were filled from DraftKings' season averages - those players are flagged <b>⚠️ unconfirmed</b> below. Re-run closer to first pitch for a fully sim-driven lineup.</div>`
    : "";
  const stackWarn = d.stack_relaxed
    ? `<div class="dfs-note" style="border-color:#e0a23a;color:#e0a23a">⚠️ No ${d.stack_relaxed}-stack could be filled from tonight's pool (thin slate or too few confirmed bats per team), so this lineup was built without the stack rule. It is still DK-legal.</div>`
    : "";

  let csHead = "";
  if (d.contest_sim && !d.contest_sim.error) {
    const c = d.contest_sim;
    const money = (v) => "$" + Math.round(v).toLocaleString();
    csHead = `<div class="dfs-note">🏆 ${c.entries.toLocaleString()}-entry ${c.contest === "double_up" ? "double-up" : "GPP"}${c.prize_pool ? ` · ${money(c.prize_pool)} pool · ${money(c.first_prize)} to 1st · ${(c.places_paid || 0).toLocaleString()} paid` : ""} · ${money(c.entry_fee)} entry. Your lineups are scored by your <b>sims</b> setting; contest strength is gauged against a <b>${c.sample_size}</b>-lineup opponent field (${(c.iterations || 0).toLocaleString()} contest runs, scales with sims), then extrapolated to the full entry count. <i>Field, score-fit &amp; payout curve are modeled estimates.</i></div>`;
  } else if (d.contest_sim && d.contest_sim.error) {
    csHead = `<div class="dfs-note">${d.contest_sim.error}</div>`;
  }

  const un = d.unmatched && d.unmatched.length
    ? `<div class="small" style="color:var(--muted);margin-top:8px">${d.unmatched.length} CSV players had no sim/projection match (skipped): ${d.unmatched.slice(0, 6).join(", ")}${d.unmatched.length > 6 ? "…" : ""}</div>` : "";

  return `<div class="dfs-wrap">
    <div class="dfs-top">
      <div class="dfs-title">⚾ MLB DFS - ${d.objective === "ceiling" ? "GPP (ceiling)" : "Cash (median)"}${d.engine === "deep" ? ` <span class="dfs-chip" style="background:rgba(91,140,255,0.15);color:var(--accent)">deep engine</span>` : ""}</div>
      <div class="dfs-meta">${d.n_lineups} lineup${d.n_lineups > 1 ? "s" : ""} · ${d.sim_players} sim-projected players in pool of ${d.pool}</div>
    </div>
    ${padWarn}
    ${stackWarn}
    ${boardHtml}
    ${csHead}
    <div class="dfs-lineups">${d.lineups.map(lineupCard).join("")}</div>
    ${expHtml}
    ${un}
    <div class="small" style="margin-top:8px;color:var(--muted)">🎲 ${d.engine === "deep"
      ? "every game is played out by the deep pitch-by-pitch engine (the same one behind the 4,000-season run): pitchers face the real opposing lineup, same-game hitters are correlated for stacking, and park + weather scale the run environment"
      : "hitters come from the correlated game sim; pitchers from rate stats"}. Stacks prefer bats within 2 lineup spots; every lineup is DK-legal (≤5 hitters/team, 2+ games). Ownership/leverage are model estimates. Needs posted lineups (a few hours pre-game).</div>
  </div>`;
}

// The UFC / racing / LoL contest sims (simulate._contest_sim, lol_dfs.contest_sim):
// which payout table priced the figures, what the sampled field can read, and that
// none of it is validated against a real contest (handoff 9.1: a UFC card printed
// the modelled curve's paid count and ROI while DraftKings' own table sat unused).
function dfsCsSource(cs) {
  if (!cs) return "";
  return cs.payouts_from === "draftkings" ? " (DraftKings' table)"
    : " (modelled payout curve - pick the contest to use its own)";
}
function dfsCsUnread(cs, k) {
  const r = cs && cs.resolved;
  return !!(r && r[k] === false);
}
function dfsCsTrust(cs) {
  if (!cs) return "";
  const r = cs.resolved || {};
  const bits = [];
  if (r.note) bits.push(escapeHtml(r.note));
  if (cs.validation) bits.push(`<b>ROI and win figures are ${escapeHtml(cs.validation)}.</b>`);
  return bits.length ? `<div class="small" style="color:var(--muted);margin:2px 0 6px">${bits.join(" ")}</div>` : "";
}
const _dfsCsNR = (label) => `<span title="the sampled field cannot read this line - see the note">${label} <b style="color:var(--muted)">not readable</b></span>`;

function renderLolDfs(d) {
  const money = (v) => "$" + Math.round(v).toLocaleString();
  const cs = d.contest_sim;
  const objName = { projection: "Cash (max projection)", ceiling: "GPP (max ceiling)", leverage: "GPP leverage" }[d.objective] || d.objective;
  const winOdds = (cs && cs.win_pct) ? Math.round(Math.min(cs.entries, 100 / cs.win_pct)) : null;
  const csHead = cs
    ? `<div class="dfs-note">🏆 ${nf(cs.entries)}-entry ${cs.contest === "double_up" ? "double-up" : "GPP"} · ${money(cs.prize_pool)} pool · ${money(cs.first_prize)} to 1st · ${nf(cs.places_paid)} paid${dfsCsSource(cs)} · ${money(cs.entry_fee)} entry. <i>Modeled estimate.</i></div>
       <div class="cnums" style="margin:6px 0">
         ${dfsCsUnread(cs, "win") ? _dfsCsNR("win") : `<span>win <b>~1 in ${winOdds}</b></span>`}<span>cash <b>${cs.cash_pct}%</b></span>
         ${dfsCsUnread(cs, "top1") ? _dfsCsNR("top 1%") : `<span>top 1% <b>${cs.top1_pct}%</b></span>`}
         ${dfsCsUnread(cs, "roi") ? _dfsCsNR("ROI") : `<span>ROI <b class="${cs.roi_pct >= 0 ? "ev pos" : "ev neg"}">${cs.roi_pct >= 0 ? "+" : ""}${cs.roi_pct}%</b></span>`}
       </div>${dfsCsTrust(cs)}` : "";
  const rows = d.lineup.map((p) => {
    const own = p.own != null ? `<span class="small" style="color:var(--faint)"> · own ${p.own}%</span>` : "";
    const cptTag = p.slot === "CPT" ? ` <span class="small" style="color:var(--accent)">1.5×</span>` : "";
    // Show ours/DK when the model blended in; else just the (base×1.5) for CPT.
    let base = "";
    if (p.our_proj != null) base = `<span class="small" style="color:var(--muted)"> (ours ${p.our_proj} / DK ${p.dk_proj})</span>`;
    else if (p.slot === "CPT") base = `<span class="small" style="color:var(--muted)"> (${p.base_proj}×1.5)</span>`;
    return `<div class="nfl-dfsrow">
      <span class="nfl-dfsslot">${p.slot}${cptTag}</span>
      <span class="nfl-dfsname">${p.name} <span class="small" style="color:var(--muted)">${p.role}${p.team ? " · " + p.team : ""}</span></span>
      <span class="nfl-dfsnum">$${nf(p.salary)}</span>
      <span class="nfl-dfsnum">proj <b>${p.proj}</b>${base}</span>
      <span class="nfl-dfsnum">${own}</span>
    </div>`;
  }).join("");
  return `<div class="combo hl prop">
    <div class="chead"><span class="ctag">🎮 LoL lineup - ${objName}</span></div>
    <div class="cnums" style="margin:4px 0">
      <span>salary <b>$${nf(d.salary)}</b>/$${nf(d.cap)}</span>
      <span>proj <b>${d.proj}</b></span>
      <span>floor ${d.floor}</span><span>median ${d.median}</span>
      <span>ceiling <b class="ev pos">${d.ceiling}</b></span>
    </div>
    ${csHead}
    <div class="nfl-dfslist">${rows}</div>
    <div class="small" style="margin-top:6px;color:var(--muted)">${d.note}</div>
  </div>`;
}

function renderNflDfs(d) {
  const money = (v) => "$" + Math.round(v).toLocaleString();
  const cs = d.contest_sim;
  const objName = { projection: "Cash (max projection)", ceiling: "GPP (max ceiling)", leverage: "GPP leverage" }[d.objective] || d.objective;
  // A figure the sampled field cannot resolve is shown as unreadable, never as
  // a number: a 600-lineup field against a 161,764-entry Millionaire printed
  // "win ~1 in 374 · ROI +17,759.8%" off the normal curve's tail (nfl_dfs.resolution).
  const _rv = (c) => (c && c.resolved) || null;
  const _unread = (c, k) => { const r = _rv(c); return !!(r && r[k] === false); };
  const _nr = (label) => `<span title="the sampled field cannot read this line - see the note below">${label} <b style="color:var(--muted)">not readable</b></span>`;
  const _roi = (c) => _unread(c, "roi") ? _nr("ROI")
    : `<span>ROI <b class="${c.roi_pct >= 0 ? "ev pos" : "ev neg"}">${c.roi_pct >= 0 ? "+" : ""}${c.roi_pct}%</b></span>`;
  const _top1 = (c) => _unread(c, "top1") ? _nr("top 1%") : `<span>top 1% <b>${c.top1_pct}%</b></span>`;
  const csHead = cs
    ? `<div class="dfs-note">🏆 ${nf(cs.entries)}-entry ${cs.contest === "double_up" ? "double-up" : "GPP"} · ${money(cs.prize_pool)} pool · ${money(cs.first_prize)} to 1st · ${nf(cs.places_paid)} paid${cs.payouts_from === "draftkings" ? " (DraftKings' table)" : " (modelled payout curve - pick the contest to use its own)"} · ${money(cs.entry_fee)} entry. <i>Modeled estimate against a ${nf(cs.sample_size)}-lineup field.</i></div>
       <div class="cnums" style="margin:6px 0">
         ${_unread(cs, "win") ? _nr("win") : `<span>win <b>~1 in ${cs.win_pct > 0 ? Math.round(100 / cs.win_pct) : "∞"}</b></span>`}
         <span>cash <b>${cs.cash_pct}%</b></span>
         ${_top1(cs)}
         ${_roi(cs)}
       </div>
       ${_rv(cs) && _rv(cs).note ? `<div class="small" style="color:var(--muted);margin:0 0 6px">${escapeHtml(_rv(cs).note)}</div>` : ""}` : "";
  const rowsOf = (lineup) => (lineup || []).map((p) => {
    const own = p.own != null ? `<span class="small" style="color:var(--faint)"> · own ${p.own}%</span>` : "";
    return `<div class="nfl-dfsrow">
      <span class="nfl-dfsslot">${p.slot}</span>
      <span class="nfl-dfsname">${p.name} <span class="small" style="color:var(--muted)" title="${p.depth ? "Sleeper depth chart" : ""}">${p.depth || p.pos}${p.team ? " · " + p.team : ""}</span></span>
      <span class="nfl-dfsnum">$${nf(p.salary)}</span>
      <span class="nfl-dfsnum">proj <b>${p.proj}</b></span>
      <span class="nfl-dfsnum">ceil <b class="ev pos">${p.ceiling}</b>${own}</span>
    </div>`;
  }).join("");
  const rows = rowsOf(d.lineup);
  // ☆ Save (static/nflsaved.js): for the slate the picker is on, or the one the server loaded by itself; Classic only
  const saveDg = (d.dk_slate || {}).draft_group_id || d._dg || "";
  const saveBtn = (i, lineup) => (d.mode !== "showdown" && typeof nflSaveBtn === "function" ? nflSaveBtn("sheet", i, saveDg, lineup) : "");
  // A showdown multi-entry: one build per captain (the server spreads the
  // captains, which is how a big single-game GPP is played), each scored
  // against the same simulated field. Entry 1 is also the card's own numbers.
  const csLine = (c) => c
    ? `<div class="cnums" style="margin:4px 0">${_top1(c)}<span>cash <b>${c.cash_pct}%</b></span>${_roi(c)}</div>` : "";
  const _conc = (rows) => (typeof dfsConcentrationHtml === "function"
    ? dfsConcentrationHtml(dfsConcentration(rows, (d.pick || {}).force, ((d.pick || {}).portfolio || {}).player_pct)) : "");
  const entriesHtml = (d.entries && d.entries.length > 1)
    ? `<div style="margin-top:10px"><b>${d.entries.length} entries, one captain each</b> <span class="small" style="color:var(--muted)">- best captain first; every entry obeys the rules below</span></div>`
      + d.entries.map((e, i) => `<div style="margin-top:8px;padding:6px 8px;border:1px solid var(--line,#333);border-radius:8px">
        <div><b>Entry ${i + 1} · ${escapeHtml(e.captain)} captain</b> <span class="small" style="color:var(--muted)">$${nf(e.salary)} used, $${nf(e.salary_left)} left · proj ${e.proj} · floor ${e.floor} · median ${e.median} · ceiling <b>${e.ceiling}</b></span></div>
        ${csLine(e.contest_sim)}
        <div class="nfl-dfslist">${rowsOf(e.lineup)}</div>
      </div>`).join("") + _conc(d.entries)
    : (d.lineups && d.lineups.length > 1)
      ? `<div style="margin-top:10px"><b>${d.lineups.length} lineups</b> <span class="small" style="color:var(--muted)">- the first is the card's own numbers; each differs from the others as the Run asked</span></div>`
        + d.lineups.slice(1).map((e, i) => `<div style="margin-top:8px;padding:6px 8px;border:1px solid var(--line,#333);border-radius:8px">
          <div><b>Lineup ${i + 2}</b> <span class="small" style="color:var(--muted)">$${nf(e.total_salary)} · proj ${e.total_proj}</span>${saveBtn(i + 1, e.lineup)}</div>
          <div class="nfl-dfslist">${rowsOf(e.lineup)}</div>
        </div>`).join("") + _conc(d.lineups)
      : "";
  const rulesHtml = (d.rules && d.rules.length)
    ? `<div class="small" style="margin-top:6px;color:var(--muted)">📐 rules: ${d.rules.map(escapeHtml).join(" · ")}</div>` : "";
  const un = (d.unmatched && d.unmatched.length)
    ? `<div class="small" style="color:var(--muted);margin-top:6px">${d.unmatched.length} player(s) not in the Sleeper projection - used the CSV's own number (no correlation): ${d.unmatched.slice(0, 6).join(", ")}${d.unmatched.length > 6 ? "…" : ""}</div>` : "";
  // The roster gate names who it left out and why -- a practice-squad
  // receiver at $3,000 used to be the best value on the board.
  const ex = (d.excluded && d.excluded.length)
    ? `<div class="small" style="color:var(--muted);margin-top:6px">🪑 ${d.n_excluded || d.excluded.length} left out by the depth chart / projections: ${d.excluded.slice(0, 5).map((e) => `${escapeHtml(e.name)} (${e.pos}${e.team ? "·" + e.team : ""}: ${escapeHtml(e.why || "")})`).join("; ")}${d.excluded.length > 5 ? "…" : ""}</div>` : "";
  // A silently-disabled availability filter is worse than none: it puts an IR
  // player in a lineup with nothing on screen to say it could not check.
  const stWarn = d.status_warning
    ? `<div class="small" style="margin-top:6px;color:#e0566a">⚠️ ${escapeHtml(d.status_warning)}</div>` : "";
  const flatNote = d.flat_note
    ? `<div class="small" style="margin-top:6px;color:var(--muted)">${escapeHtml(d.flat_note)}</div>` : "";
  const pickHtml = (typeof dfsPickBanner === "function" ? dfsPickBanner(d) : "") + nflProjLine(d);
  return `<div class="combo hl prop">${pickHtml}
    <div class="chead"><span class="ctag">🏈 NFL ${d.mode === "showdown" ? "showdown" : "lineup"} - ${objName}</span>
      <span class="small">Week ${d.week}${d.mode === "showdown" ? " · CPT + 5 FLEX" : ` · ${d.stack ? "QB stack" : "no stack"}`}</span>${saveBtn(0, d.lineup)}</div>
    ${stWarn}${_nflInputsHtml(d.inputs)}
    <div class="cnums" style="margin:4px 0">
      <span>salary <b>$${nf(d.salary)}</b>/$${nf(d.cap)}</span>
      <span>proj <b>${d.proj}</b></span>
      <span>floor ${d.floor}</span><span>median ${d.median}</span>
      <span>ceiling <b class="ev pos">${d.ceiling}</b></span>
    </div>
    ${csHead}
    ${d.entries && d.entries.length > 1 ? entriesHtml : `<div class="nfl-dfslist">${rows}</div>${entriesHtml}`}
    ${rulesHtml}
    ${un}${ex}
    ${flatNote}
    <div class="small" style="margin-top:6px;color:var(--muted)">${d.note}${d.n_sims ? ` ${nf(d.n_sims)} sims of this game.` : ""}</div>
  </div>`;
}

// Which sport a pasted DraftKings CSV belongs to, read off its Position
// column. Pasting an MLB slate with the picker still on UFC built a six-man
// "lineup" out of ballplayers -- the CSV always knew what it was.
function dfsDetectSport(text) {
  const pos = new Set();
  for (const line of (text || "").split("\n").slice(1, 30)) {
    (line.split(",")[0] || "").trim().toUpperCase().split("/").forEach((x) => x && pos.add(x));
  }
  const has = (...xs) => xs.some((x) => pos.has(x));
  if (has("SP", "RP") || (has("C") && has("SS") && has("OF"))) return "mlb";
  if (has("QB", "DST")) return "nfl";
  if (has("TOP", "JNG", "MID", "ADC", "SUP")) return "lol";
  return null;
}

async function runDfsSim() {
  const box = $("simResults");
  const dgAtRun = ($("dfsDkSlate") || {}).value || "";      // ☆ Save keeps a lineup with the slate it was run on
  const csv = $("dfsCsv").value;
  const sp = $("dfsSport").value;
  if (!csv.trim()) {
    // No CSV is not a dead end: the server pulls tonight's slate straight
    // from DraftKings' public lobby (and drops everyone DK has scratched).
    box.innerHTML = `<div class="empty">Loading tonight's DraftKings ${sp.toUpperCase()} slate + optimizing…</div>`;
  } else {
    box.innerHTML = `<div class="empty">Optimizing + simulating lineup…</div>`;
  }
  try {
    const d = await (await fetch("/api/simulate/dfs", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ csv, sport: $("dfsSport").value, roster: parseInt($("dfsRoster").value, 10),
        cap: parseInt($("dfsCap").value, 10), mode: $("dfsMode").value, objective: $("dfsObjective").value,
        sims: simRunsValue(),
        lineups: parseInt(($("dfsLineups") || {}).value, 10) || 1,
        max_exposure: parseFloat(($("dfsMaxExp") || {}).value) || 60,
        stack_min: parseInt(($("dfsStack") || {}).value, 10) || 0,
        min_uniq: parseInt(($("dfsUniq") || {}).value, 10) || 2,
        contest: ($("dfsContest") || {}).value || null,
        field_size: parseInt(($("dfsField") || {}).value, 10) || 600,
        contest_size: parseInt(($("dfsEntries") || {}).value, 10) || 0,
        entry_fee: parseFloat(($("dfsEntry") || {}).value) || 1,
        prize_pool: parseFloat(($("dfsPool") || {}).value) || 0,
        first_prize: parseFloat(($("dfsFirst") || {}).value) || 0,
        preseason: !!(($("dfsNflPre") || {}).checked),
        grid: (($("dfsGrid") || {}).value || "").trim() || null,
        nfl_mode: ($("dfsNflMode") || {}).value || "auto",
        payouts: _dfsDkPay,
        pick: (sp === "nfl" && typeof dfsPickPayload === "function") ? dfsPickPayload("sheet") : null,
        week: parseInt(($("dfsNflWeek") || {}).value, 10) || 0 }),
    })).json();
    if (d.error === "upgrade_required") { box.innerHTML = upgradeNote(d); return; }
    // escaped: the player picker's refusals echo the names sent ("X is not on this slate")
    if (d.error) { box.innerHTML = `<div class="empty">${escapeHtml(d.error)}</div>`; return; }
    // The slate that was auto-pulled from DK's lobby, and who DK scratched.
    if (typeof loadDfsLookback === "function") setTimeout(loadDfsLookback, 800);   // the build was just logged
    const dkNote = d.dk_slate
      ? `<div class="small" style="margin:0 0 6px">📥 Auto-loaded tonight's DraftKings slate: <b>${d.dk_slate.n_players}</b> players available${d.dk_slate.n_dropped ? `, <b>${d.dk_slate.n_dropped}</b> scratched/inactive dropped` : ""}.</div>`
      : "";
    if (d.total_ceil != null) { box.innerHTML = dkNote + renderMlbDfs(d); return; }   // sim-driven MLB
    if (d.is_lol) { box.innerHTML = dkNote + renderLolDfs(d); return; }
    if (d.lineup && d.lineup[0] && d.lineup[0].slot) { d._dg = dgAtRun; box.innerHTML = dkNote + renderNflDfs(d); return; }
    const dfsRow = (p) => {
      const startTag = p.start != null ? `<span class="legtag">P${p.start}</span> ` : "";
      let pd = "";
      if (p.exp_finish != null && p.start != null) {
        // Racing: the sim's expected finish from the real start spot. The
        // places gained or lost are already inside the projection.
        const delta = p.pd_adj != null ? p.pd_adj : 0;
        const cls = delta >= 0.1 ? "#3ad17a" : delta <= -0.1 ? "#e0566a" : "var(--muted)";
        const places = Math.abs(delta) >= 0.1 ? `, ${delta > 0 ? "+" : ""}${delta} places` : ", holds";
        pd = ` <span style="color:${cls}">(exp. P${p.exp_finish}${places})</span>`;
      } else if (p.pd_adj != null && Math.abs(p.pd_adj) >= 0.1) {
        const cls = p.pd_adj > 0 ? "#3ad17a" : "#e0566a";
        pd = ` <span style="color:${cls}">(${p.pd_adj > 0 ? "+" : ""}${p.pd_adj} PD${p.base_proj ? `, was ${p.base_proj}` : ""})</span>`;
      }
      let ufcBits = "";
      if (p.rating != null || p.win_pct != null) {
        const parts = [];
        if (p.rating != null) {
          const rc = p.rating >= 60 ? "#3ad17a" : p.rating <= 40 ? "#e0566a" : "var(--muted)";
          parts.push(`rating <b style="color:${rc}">${p.rating}</b>`);
        }
        // Show the blend, not just its output: our rating, the exchange's
        // price, and where the projection landed between the two.
        if (p.fair_win != null && p.kalshi_cents != null) {
          // the UFC headline is Kalshi's own price since 2026-12-03 (model weight 0)
          parts.push(`win <b>${p.fair_win}%</b> <span title="Kalshi's price: the UFC headline, model weight 0">Kalshi</span> <span title="our power rating alone">(model ${p.win_pct}%</span>`
                   + ` <span title="Kalshi's YES ask: what one contract costs">· buy ${p.kalshi_cents}¢)</span>`);
        } else if (p.win_pct != null) {
          parts.push(`win ${p.win_pct}%`);
        }
        if (p.ceil_proj != null) parts.push(`ceil ${p.ceil_proj}`);
        if (p.fights > 0 && p.record) parts.push(`UFC ${p.record}`);
        else if (p.career_record) parts.push(`pro ${p.career_record}`);
        ufcBits = ` <span class="small" style="color:var(--muted)">· ${parts.join(" · ")}</span>`;
        if (p.debut) ufcBits += ` <span class="ufc-debut" title="UFC debut - striking/grappling are league-average; finishing & durability seeded from the pro record">⚠️ UFC debut (pro ${p.career_record})</span>`;
        else if (p.defaulted) ufcBits += ` <span class="ufc-debut" title="No fight history at all - pure league-average placeholder">⚠️ no data</span>`;
        else if (p.thin) ufcBits += ` <span class="ufc-debut" title="Few UFC fights - rating shrunk toward league average">⚠️ thin</span>`;
        if (p.fades_market) ufcBits += ` <span class="ufc-debut" title="Our rating picks this fighter, the exchange has him as the underdog. The projection already blends toward the price - this flags that the two disagree on WHO WINS.">⚡ fades market</span>`;
        if (p.model_proj != null && p.proj != null && Math.abs(p.model_proj - p.proj) >= 0.6) {
          const d2 = p.proj - p.model_proj;
          ufcBits += ` <span class="small" style="color:var(--muted)" title="Kalshi moved this projection off the raw power rating">(${d2 > 0 ? "+" : ""}${d2.toFixed(1)} vs rating-only ${p.model_proj})</span>`;
        }
      }
      const own = p.own != null ? ` · <span title="projected field ownership">own ${p.own}%</span>` : "";
      return `<div class="sportout"><div class="left"><span class="oname">${startTag}${p.captain ? "⭐ " : ""}${p.name}${p.captain ? " (CPT 1.5×)" : ""}</span><span class="small">$${p.salary.toLocaleString()} · proj ${p.proj}${own}${pd}${ufcBits}</span></div></div>`;
    };
    let gridBanner = "";
    const g = d.grid;
    if (g && g.available) {
      const un = g.unmatched && g.unmatched.length
        ? ` · <span style="color:var(--muted)">${g.unmatched.length} unmatched (no grid adj)</span>` : "";
      const basis = g.sim_used
        ? `expected finish from the <b>race simulator</b> (${g.sim_drivers} drivers)`
        : (g.form_used ? "recent form" : "salary-deserved finish");
      const gridName = g.manual ? `<b>your pasted starting grid</b>` : `<b>${g.race}</b> (${g.series}, ${g.field}-car field)`;
      gridBanner = `<div class="small" style="margin:4px 0 0">🏁 Grid: ${gridName} - ${g.matched} drivers matched${un}. Place differential off the ${g.manual ? "pasted starting order" : "actual qualifying order"}, using ${basis}.${g.sim_used ? "" : " <span style=\"color:var(--muted)\">(simulator warming up - rerun in ~1 min for sim-driven finishes)</span>"}</div>`;
    } else if (g && !g.available) {
      gridBanner = `<div class="small" style="margin:4px 0 0">🏁 ${g.reason} - using season points only (no place-differential adjustment yet).</div>`;
    }
    const u = d.ufc;
    if (u && u.available) {
      const mode = d.objective === "ceiling"
        ? `<b style="color:#3ad17a">GPP / ceiling</b> - optimizing each fighter's 90th-pct (boom) night, so finishers with knockout upside are favored`
        : d.objective === "confidence"
        ? `<b style="color:#3ad17a">Most confident</b> - the slate we're surest of: favours fights where our rating and the Kalshi price agree, and fades thin-data coin flips`
        : d.objective === "leverage"
        ? `<b>GPP leverage</b> - ceiling discounted by projected ownership`
        : `<b>Cash / projection</b> - optimizing mean points for a steady floor`;
      // Say plainly whether the exchange is in these numbers. A card with no
      // open Kalshi market is running on the power rating alone, and that
      // should never be silent.
      const blend = u.bouts_blended
        ? ` Projections <b>blend the power rating with live Kalshi prices</b> on ${u.bouts_blended}/${u.bouts} bouts, weighted by how much the rating has actually proven on graded fights.`
        : ` <span style="color:var(--muted)">No open Kalshi market for this card - power rating only.</span>`;
      gridBanner = `<div class="small" style="margin:4px 0 0">🥊 <b>${u.event}</b> - ${u.matched} fighters projected by our <b>fight simulator</b> (ratings built from each fighter's past-fight history → win prob + method/round → DK points).${blend} Mode: ${mode}.</div>`;
    } else if (u && !u.available) {
      gridBanner = `<div class="small" style="margin:4px 0 0">🥊 ${u.reason}.</div>`;
    }
    // Contest simulation banner (win% / cash% / ROI at the real field size).
    let csBanner = "";
    const slateNote = d.slate_mode
      ? `<div class="dfs-note" style="margin-top:4px">\ud83d\udccb Slate read as <b>${d.slate_mode}</b></div>` : "";
    const cs = d.contest_sim;
    if (cs && !cs.error) {
      const money = (v) => "$" + Math.round(v).toLocaleString();
      csBanner = `<div class="dfs-note" style="margin-top:6px">🏆 ${cs.entries.toLocaleString()}-entry ${cs.contest === "double_up" ? "double-up" : "GPP"}${cs.prize_pool ? ` · ${money(cs.prize_pool)} pool · ${money(cs.first_prize)} to 1st · ${(cs.places_paid || 0).toLocaleString()} paid${dfsCsSource(cs)}` : ""} · ${money(cs.entry_fee)} entry. Strength gauged vs a ${cs.sample_size}-lineup opponent field (scales with your sims setting), extrapolated to the full contest. <i>Modeled estimate.</i></div>${dfsCsTrust(cs)}`;
    } else if (cs && cs.error) {
      csBanner = `<div class="dfs-note" style="margin-top:6px">${cs.error}</div>`;
    }
    const lineups = d.lineups && d.lineups.length ? d.lineups : [{ lineup: d.lineup, total_salary: d.total_salary, total_proj: d.total_proj, own_sum: null, sim: d.sim }];
    const csRow = (i) => {
      const l = cs && !cs.error && cs.lineups && cs.lineups[i];
      if (!l) return "";
      const winTxt = l.win_pct >= 1 ? `${l.win_pct}%` : l.win_pct > 0 ? `~1 in ${Math.round(100 / l.win_pct).toLocaleString()}` : "<1 in 1M";
      return `<div class="dfs-csrow">${dfsCsUnread(cs, "win") ? _dfsCsNR("win") : `<span title="chance this lineup wins the whole field">win <b>${winTxt}</b></span>`}<span>cash <b>${l.cash_pct}%</b></span>${dfsCsUnread(cs, "roi") ? _dfsCsNR("ROI") : `<span>ROI <b class="${l.roi_pct >= 0 ? "ev pos" : "ev neg"}">${l.roi_pct >= 0 ? "+" : ""}${l.roi_pct}%</b></span>`}</div>`;
    };
    const lineupCards = lineups.map((L, i) => {
      const best = cs && !cs.error && cs.best_lineup_index === i;
      return `<div class="dfs-lineup${best ? " best" : ""}">
        ${lineups.length > 1 ? `<div class="dfs-lhead"><b>Lineup ${i + 1}${best ? " 👑" : ""}</b> <span class="dfs-ltot">$${L.total_salary.toLocaleString()} · proj <b>${L.total_proj}</b>${L.own_sum != null ? ` · own Σ ${L.own_sum}%` : ""} · 🟢 ceil ${L.sim.ceiling}</span></div>` : ""}
        ${csRow(i)}
        <div class="sportouts" style="margin-top:6px">${L.lineup.map(dfsRow).join("")}</div>
      </div>`;
    }).join("");
    let expHtml = "";
    if (d.exposure && d.exposure.length) {
      const chips = d.exposure.map((e) => `<span class="dfs-chip">${e.name.split(" ").slice(-1)[0]} <b>${e.pct}%</b></span>`).join("");
      expHtml = `<details class="dfs-exp"><summary>Exposure across ${d.n_lineups} lineups</summary><div class="dfs-chips">${chips}</div></details>`;
    }
    box.innerHTML = `<div class="bbgame">
      <div class="matchup">${lineups.length > 1 ? `${lineups.length}-lineup portfolio` : `Optimal ${d.roster}-player lineup`} (${d.pool} in pool)</div>
      ${gridBanner}
      ${slateNote}${csBanner}
      ${lineups.length === 1 ? `<div class="kv" style="margin-top:6px"><span>Salary <b>$${lineups[0].total_salary.toLocaleString()}</b> / $${d.cap.toLocaleString()}</span><span>Projected <b>${lineups[0].total_proj}</b> pts</span></div>
      <div class="kv"><span>🔴 Floor <b>${d.sim.floor}</b></span><span>Median <b>${d.sim.median}</b></span><span>🟢 Ceiling <b class="ev pos">${d.sim.ceiling}</b></span><span>Max <b>${d.sim.max}</b></span></div>` : ""}
      <div class="dfs-lineups" style="margin-top:8px">${lineupCards}</div>
      ${expHtml}
      <div class="small" style="margin-top:6px">Floor/ceiling are the 10th/90th-pct totals over the SAME simulated races/fights (correlated - one winner per race, wrecks take out several cars at once, one fighter per bout banks the win bonus).${g && g.available ? " <b>PD</b> = place-differential adjustment." : ""} Ownership is a model estimate of what the field rosters.</div>
    </div>`;
  } catch (e) { box.innerHTML = `<div class="empty">Failed.</div>`; }
}
async function fillSimKey() {
  const meta = await (await fetch("/api/commodities/meta")).json();
  $("simKey").innerHTML = Object.entries(meta).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
  $("simHorizon").innerHTML = [["1", "1 day"], ["3", "3 days"], ["7", "1 week"], ["30", "1 month"]]
    .map(([v, l]) => `<option value="${v}">${l}</option>`).join("");
}
function histBars(h) {
  const max = Math.max(...h.counts, 1);
  return `<div class="hist">${h.counts.map((c) =>
    `<div class="hbar" style="height:${Math.round(100 * c / max)}%"></div>`).join("")}</div>
    <div class="histlabels"><span>$${h.lo.toLocaleString()}</span><span>$${h.hi.toLocaleString()}</span></div>`;
}
async function runSim() {
  const mode = $("simMode").value;
  if (mode === "game") return runGameSim();
  if (mode === "weather") return runWxSim();
  if (mode === "dfs") return runDfsSim();
  const box = $("simResults");
  const key = $("simKey").value, horizon = $("simHorizon").value;
  const th = $("simThreshold").value, dir = $("simDir").value;
  box.innerHTML = `<div class="empty">Running ${simRunsValue().toLocaleString()} paths…</div>`;
  try {
    let url = `/api/simulate/price?kind=commodity&key=${key}&horizon=${horizon}&sims=${simRunsValue()}`;
    if (th) url += `&threshold=${th}&direction=${dir}`;
    const d = await (await fetch(url)).json();
    if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    const thLine = d.prob_threshold != null
      ? `<div class="note" style="border:1px solid var(--accent);color:var(--accent)">🎯 Chance of finishing ${d.direction} $${d.threshold.toLocaleString()}: <b>${d.prob_threshold}%</b></div>` : "";
    box.innerHTML = `<div class="bbgame">
      <div class="kv">
        <span>Spot <b>$${d.spot.toLocaleString()}</b></span>
        <span>Median <b>$${d.median.toLocaleString()}</b> (${d.median_move_pct >= 0 ? "+" : ""}${d.median_move_pct}%)</span>
        <span>Prob up <b>${d.prob_up}%</b></span>
      </div>
      <div class="kv">
        <span>🟢 Best case (95th) <b class="ev pos">$${d.p95.toLocaleString()} (${d.best_case_move_pct >= 0 ? "+" : ""}${d.best_case_move_pct}%)</b></span>
        <span>🔴 Worst case (5th) <b class="ev neg">$${d.p5.toLocaleString()} (${d.worst_case_move_pct}%)</b></span>
      </div>
      <div class="kv"><span>Extreme high $${d.best.toLocaleString()}</span><span>Extreme low $${d.worst.toLocaleString()}</span><span>50% likely between $${d.p25.toLocaleString()}–$${d.p75.toLocaleString()}</span></div>
      ${thLine}
      <div class="teamhdr" style="margin-top:10px">Outcome distribution</div>
      ${histBars(d.hist)}
    </div>`;
  } catch (e) {
    box.innerHTML = `<div class="empty">Simulation failed.</div>`;
  }
}

// ---- Combo session simulator (client-side; changes nothing) ---------------
let _simCombo = null;
function comboSimControl(combo) {
  _simCombo = { prob: combo.combined_prob_pct / 100, payout: combo.parlay_payout_x || combo.fair_payout_x };
  return `<div class="combomaker" style="margin-top:8px">
    🎲 <b>Simulate</b> <input id="csPlays" type="number" min="1" value="100" style="width:54px"/> plays at $<input id="csStake" type="number" min="1" value="10" style="width:54px"/>
    <button class="track-mini primary-mini" onclick="runComboSim()">Go</button>
    <div id="csOut" class="small" style="margin-top:6px"></div>
  </div>`;
}
window.runComboSim = () => {
  if (!_simCombo) return;
  const plays = Math.max(1, parseInt($("csPlays").value, 10) || 100);
  const stake = Math.max(1, parseFloat($("csStake").value) || 10);
  const p = _simCombo.prob, payout = _simCombo.payout || 1;
  const winAmt = stake * (payout - 1), sessions = 3000, res = [];
  for (let s = 0; s < sessions; s++) {
    let net = 0;
    for (let i = 0; i < plays; i++) net += Math.random() < p ? winAmt : -stake;
    res.push(net);
  }
  res.sort((a, b) => a - b);
  const q = (x) => res[Math.min(res.length - 1, Math.floor(x * res.length))];
  const mean = res.reduce((a, b) => a + b, 0) / res.length;
  const up = res.filter((r) => r > 0).length / res.length * 100;
  const f = (v) => (v >= 0 ? "+$" : "-$") + Math.abs(v).toFixed(0);
  $("csOut").innerHTML =
    `Over ${plays} plays ($${(plays * stake).toLocaleString()} risked): avg <b class="${mean >= 0 ? "ev pos" : "ev neg"}">${f(mean)}</b> · ` +
    `chance of profit <b>${up.toFixed(0)}%</b> · typical range ${f(q(0.05))} to ${f(q(0.95))} · best ${f(res[res.length - 1])} / worst ${f(res[0])}`;
};

// ---- Mega combo maker (cross-category) ------------------------------------
let combineCatsLoaded = false;
let _cmbCatTypes = {};          // category -> [[type_value, chip_label], ...]
let _cmbCatLabels = {};         // category -> display label
const _cmbCounts = {};          // category -> per-sport leg count (string)
const _cmbTypeOff = new Set();  // type_values the user has turned OFF
async function loadCombineCats() {
  if (combineCatsLoaded) return;
  const meta = await (await fetch("/api/combine/meta")).json();
  // Back-compat: meta used to be a flat {key: label}; now {categories, types}.
  const cats = meta.categories || meta;
  _cmbCatTypes = meta.types || {};
  _cmbCatLabels = cats;
  // Default: nothing checked -- the user picks which sports to combine.
  $("combineCats").innerHTML = Object.entries(cats).map(([k, v]) =>
    `<label><input type="checkbox" value="${k}" onchange="onCmbCatToggle()"/> ${v}</label>`
  ).join("");
  combineCatsLoaded = true;
  onCmbCatToggle();
}
function onCmbCatToggle() { renderCmbTypeChips(); renderCmbCatCounts(); }
// Per-sport leg counts: for each checked sport, a small "how many legs" box.
// Blank = use the % floor (global mode); a number switches the maker to per-sport
// counts (0 = all that sport's legs, N = its N most likely). This is what lets
// "every baseball moneyline + 2 easy tennis" come out as asked instead of one
// floor picking whatever's highest.
function renderCmbCatCounts() {
  const el = $("cmbCatCounts");
  if (!el) return;
  const cats = _checkedCats();
  if (!cats.length) { el.innerHTML = ""; return; }
  const boxes = cats.map((c) => {
    const v = _cmbCounts[c] == null ? "" : _cmbCounts[c];
    return `<label class="cmbcount">${_cmbCatLabels[c] || c}
      <input type="number" min="0" max="40" value="${v}" placeholder="-"
        title="legs from this sport (blank = use the % floor, 0 = all, N = top N)"
        oninput="setCmbCount('${c}', this.value)"/></label>`;
  }).join(" ");
  el.innerHTML = `<div style="margin-top:4px">Legs per sport <span style="color:var(--muted)">(blank = use % floor · 0 = all · N = top N)</span>: ${boxes}</div>`;
}
window.setCmbCount = (cat, val) => {
  if (val === "" || val == null) delete _cmbCounts[cat];
  else _cmbCounts[cat] = String(Math.max(0, Math.min(40, parseInt(val, 10) || 0)));
};
// &per_cat= param: "mlb:0,tennis:2" from the filled-in count boxes of checked
// sports. Empty when none are filled (the maker stays in % floor mode).
function cmbPerCatParam() {
  const cats = new Set(_checkedCats());
  const parts = Object.entries(_cmbCounts)
    .filter(([c, v]) => cats.has(c) && v !== "" && v != null)
    .map(([c, v]) => `${c}:${v}`);
  return parts.length ? "&per_cat=" + encodeURIComponent(parts.join(",")) : "";
}
function _checkedCats() {
  return [...document.querySelectorAll("#combineCats input:checked")].map((i) => i.value);
}
// The type chips are the UNION of the checked sports' leg types. Deselecting a
// sport removes its exclusive types; a chip turned off excludes that leg type
// from the build. Shared types (e.g. Moneyline) persist while any sport that
// offers them stays checked.
function _cmbVisibleTypes() {
  const seen = new Map();       // type_value -> label (first sport wins)
  _checkedCats().forEach((c) => (_cmbCatTypes[c] || []).forEach(([tv, lbl]) => {
    if (!seen.has(tv)) seen.set(tv, lbl);
  }));
  return seen;
}
function renderCmbTypeChips() {
  const el = $("cmbTypeChips");
  if (!el) return;
  const seen = _cmbVisibleTypes();
  // Forget off-toggles for types no longer visible, so re-checking a sport
  // brings its types back ON.
  [..._cmbTypeOff].forEach((tv) => { if (!seen.has(tv)) _cmbTypeOff.delete(tv); });
  if (!seen.size) { el.innerHTML = ""; return; }
  const chips = [...seen].map(([tv, lbl]) =>
    `<span class="ptchip${_cmbTypeOff.has(tv) ? "" : " on"}" onclick="toggleCmbType(this,'${tv.replace(/'/g, "\\'")}')">${lbl}</span>`).join("");
  el.innerHTML = `Leg types <span style="color:var(--muted)">(click to exclude)</span>: <span class="ptchips">${chips}</span>`;
}
window.toggleCmbType = (el, tv) => {
  if (_cmbTypeOff.has(tv)) { _cmbTypeOff.delete(tv); el.classList.add("on"); }
  else { _cmbTypeOff.add(tv); el.classList.remove("on"); }
};
// &types= param: the ON subset of the visible types. Omitted when everything is
// on (= no filter); sent empty when everything is off (= no legs).
function cmbTypesParam() {
  const seen = _cmbVisibleTypes();
  if (!seen.size) return "";
  const on = [...seen.keys()].filter((tv) => !_cmbTypeOff.has(tv));
  if (on.length === seen.size) return "";                 // all on -> no filter
  return "&types=" + on.map(encodeURIComponent).join(",");
}
async function buildRecommended() {
  const cats = [...document.querySelectorAll("#combineCats input:checked")].map((i) => i.value);
  const out = $("cmbRecOut");
  if (!cats.length) { out.innerHTML = `<div class="empty">Check one or more sports above first.</div>`; return; }
  const date = ($("bbDate") && $("bbDate").value) || todayET();
  out.innerHTML = `<div class="empty">Building the best combos across ${cats.length} sport${cats.length > 1 ? "s" : ""}…</div>`;
  try {
    const d = await (await fetch(`/api/combine/recommended?cats=${cats.join(",")}&date=${date}${cmbTypesParam()}${cmbLiveParam()}`)).json();
    if (d.error === "no_cats") { out.innerHTML = `<div class="empty">Check one or more sports above first.</div>`; return; }
    if (d.error) { out.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    let html = "";
    if (d.counts && Object.keys(d.counts).length)
      html += `<div class="small" style="margin-bottom:8px">Legs available: ${Object.entries(d.counts).map(([k, v]) => `${k} ${v}`).join(" · ")}</div>`;
    if (d.same_game_only)
      html += `<div class="small" style="margin-bottom:8px;color:var(--muted)">Only one game on the slate today, so these are <b>same-game</b> parlays - legs from that game are correlated, priced with the correlation-aware sim (not a naive product).</div>`;
    const seen = new Set();
    const blocks = [
      ["best", "⭐ Best (all-around)", "hl value"],
      ["safest", "🛡️ Safest", "hl"],
      ["best_value", "💰 Best value (+EV)", "hl prop"],
    ];
    let any = false;
    for (const [key, title, cls] of blocks) {
      const c = d[key];
      if (!c) continue;
      const sig = JSON.stringify(c.legs);
      if (seen.has(sig)) continue;          // skip duplicates (e.g. best == best_value)
      seen.add(sig);
      const ev = c.ev_pct != null ? ` · EV <b class="${c.ev_pct >= 0 ? "pos" : "neg"}">${c.ev_pct >= 0 ? "+" : ""}${c.ev_pct}%</b>` : "";
      const edge = c.total_edge_cents ? ` · total edge ${c.total_edge_cents > 0 ? "+" : ""}${c.total_edge_cents}¢` : "";
      html += renderCombo(c, title, cls);
      const why = (c.reasons && c.reasons.length)
        ? `<div class="small" style="margin:2px 0 0">${c.reasons.map((r) => `<div>${r}</div>`).join("")}</div>` : "";
      html += `<div class="small" style="margin:-4px 0 10px">${c.n_legs} legs · ~${c.combined_prob_pct}% to cash · ${c.fair_payout_x}× fair${ev}${edge}${why}</div>`;
      any = true;
    }
    if (!any) html += `<div class="empty">Not enough legs to build a combo from those sports right now. Try checking more sports.</div>`;
    out.innerHTML = html;
  } catch (e) {
    out.innerHTML = `<div class="empty">Build failed - try again.</div>`;
  }
}
// Mega maker's live opt-in. Same rule as the baseball tab: off unless ticked,
// because a live board is priced from a snapshot seconds old.
function cmbLiveParam() {
  const el = $("cmbLive");
  return (el && el.checked) ? "&live=1" : "";
}

window.renderCmbLiveWarn = () => {
  const el = $("cmbLiveWarn");
  if (!el) return;
  const on = $("cmbLive") && $("cmbLive").checked;
  el.innerHTML = on ? `<div class="livewarn">
    <b>\u26a0\ufe0f Live pricing is on</b> - games already under way are simulated forward from the
    current score, count and base-out state, with what each player has banked counted toward his line.
    Prices come from the live Kalshi market.
    <div style="margin-top:4px">This is a <b>snapshot</b>: one pitch can move it. Re-build right before you place.</div>
    <div style="margin-top:4px">In a <b>multi-sport parlay</b>, a live leg can settle long before the rest - the slip is only decided when every event finishes.</div>
  </div>` : "";
};

async function buildCombine() {
  const cats = [...document.querySelectorAll("#combineCats input:checked")].map((i) => i.value);
  const out = $("combineOut");
  if (!cats.length) { out.innerHTML = `<div class="empty">Pick at least one category.</div>`; return; }
  const n = parseInt($("cmbN").value, 10) || 4;
  const t = parseInt($("cmbTarget").value, 10) || 65;
  const p = parseFloat($("cmbPayout").value) || 0;
  const legsMode = ($("cmbLegsMode") || {}).value || "prefer";
  const payoutMode = ($("cmbPayoutMode") || {}).value || "off";
  const conn = ($("cmbConn") || {}).value || "or";
  const date = ($("bbDate") && $("bbDate").value) || todayET();
  out.innerHTML = `<div class="empty">Gathering legs across ${cats.length} categories… (a few seconds)</div>`;
  try {
    const q = `cats=${cats.join(",")}&legs=${n}&target=${t}&payout=${p}&date=${date}`
      + `&legs_mode=${legsMode}&payout_mode=${payoutMode}&conn=${conn}`
      + cmbTypesParam() + cmbPerCatParam() + cmbLiveParam();
    const d = await (await fetch(`/api/combine?${q}`)).json();
    if (d.error) { out.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    let html = "";
    if (d.counts && Object.keys(d.counts).length)
      html += `<div class="small" style="margin-bottom:8px">Legs available: ${Object.entries(d.counts).map(([k, v]) => `${k} ${v}`).join(" · ")}</div>`;
    if (d.combo) {
      const c = d.combo;
      const wantPayout = payoutMode !== "off" && p > 1;
      let title, note = "";
      if (c.per_cat) {
        // Per-sport budget mode: leg counts came from the per-sport boxes, not
        // one % floor, so describe it that way.
        const used = c.per_cat_used || {};
        const breakdown = Object.entries(used).map(([k, v]) =>
          `${(_cmbCatLabels[k] || k)} ${v}`).join(" + ");
        title = `🎰 ${c.legs_used}-leg parlay → ${c.fair_payout_x}× (${breakdown})`;
        if (c.capped)
          note += `<div class="small">⚠️ Capped at ${c.legs_used} legs - the highest-probability legs were kept.</div>`;
        if (c.target_payout_x && c.payout_reached === false)
          note += `<div class="small">⚠️ Couldn't reach ${c.target_payout_x}× - with these sports/counts and the ${t}% floor the most is <b>${c.fair_payout_x}×</b>. Raise a count, lower the floor, or add a sport.</div>`;
        else if (c.target_payout_x)
          note += `<div class="small">🎯 Reached your ${c.target_payout_x}× target (steered the free-to-choose sports toward it while keeping the safest legs that get there).</div>`;
        note += `<div class="small">Built from your per-sport counts (${breakdown}). At ${c.fair_payout_x}× the chance is ~<b>${c.combined_prob_pct}%</b> (≈1 in ${Math.round(c.fair_payout_x)}).</div>`;
      } else {
        title = `🎰 ${c.legs_used || c.n_legs}-leg mega parlay → ${c.fair_payout_x}× (every leg ≥ ${t}%)`;
        if (c.expanded && c.legs_used !== c.requested_legs)
          note += `<div class="small">Used <b>${c.legs_used}</b> legs (you set ${c.requested_legs}) to best fit your targets while keeping every leg ≥ ${t}%.</div>`;
        if (c.legs_met === false && legsMode === "require")
          note += `<div class="small">⚠️ Couldn't field exactly ${c.legs_target} legs ≥ ${t}% - showing the closest (${c.legs_used}).</div>`;
        if (wantPayout && c.payout_reached === false)
          note += `<div class="small">⚠️ Couldn't reach ${p}× with every leg ≥ ${t}% - the best at that floor is <b>${c.fair_payout_x}×</b>. Lower the floor, drop the leg-count requirement, or add categories.</div>`;
        if (c.hard_ok === false)
          note += `<div class="small" style="color:#e0566a">⚠️ Your required target(s) couldn't both be met${conn === "and" ? " (AND)" : ""} - showing the closest parlay. Try switching AND→OR or relaxing one target to <b>recommend</b>.</div>`;
        note += `<div class="small">At ${c.fair_payout_x}× the chance is ~<b>${c.combined_prob_pct}%</b> (≈1 in ${Math.round(c.fair_payout_x)}). ${c.legs_meeting_target}/${c.legs_used} legs meet the ${t}% target.</div>`;
      }
      html += renderCombo(c, title, "hl prop") + note;
      html += comboSimControl(c);
    } else {
      html += `<div class="empty">No legs available for those categories right now.</div>`;
    }
    out.innerHTML = html;
  } catch (e) {
    out.innerHTML = `<div class="empty">Build failed - try again.</div>`;
  }
}

// ---- Prop value finder (Kalshi price vs recent form) ----------------------
async function loadValue() {
  const box = $("bbValue");
  if (!box) return;
  const g = ($("valGames") || {}).value || 15;
  const e = ($("valEdge") || {}).value || 10;
  box.innerHTML = `<div class="empty">Scanning Kalshi props vs recent game logs…</div>`;
  try {
    const d = await (await fetch(`/api/baseball/value?games=${g}&edge=${e}`)).json();
    if (d.error === "upgrade_required") { box.innerHTML = upgradeNote(d); return; }
    if (d.error) { box.innerHTML = `<div class="empty">${d.error}</div>`; return; }
    if (!d.plays || !d.plays.length) {
      box.innerHTML = `<div class="empty">No props with a ≥${e}¢ edge right now (${d.markets_scanned} scanned). Lower the edge or check back closer to game time.</div>`;
      return;
    }
    const rows = d.plays.map((p) => {
      const streak = p.streak ? ` <span style="color:var(--hold)">⚠️ streak</span>` : "";
      const seas = p.season_pct != null ? ` <span style="color:var(--muted)">(season ${p.season_pct}%)</span>` : "";
      return `<div class="scanrow edge">
        <div class="scanhead"><div class="strike">${p.label}</div>
          <div class="small">Kalshi ${p.side} <b>${p.cost_cents}¢</b> · recent <b>${p.recent_pct}%</b> in ${p.games}g${seas}${streak}</div></div>
        <div class="actionline"><span class="edgeval pos">+${p.edge_cents}¢ edge</span>
          <span class="plain">✅ Buy <b>${p.side}</b> @ <b>${p.cost_cents}¢</b> - model from recent form ${p.recent_pct}%</span></div>
      </div>`;
    }).join("");
    box.innerHTML = `<div class="small" style="margin-bottom:6px">${d.plays.length} value plays from ${d.markets_scanned} Kalshi player-prop markets (last ${d.n_games} games):</div>` + rows;
  } catch (e2) {
    box.innerHTML = `<div class="empty">Scan failed - try again.</div>`;
  }
}

// ---- Slip-level calibration (the correlation claim, graded) ---------------
// A slip's EV lives almost entirely in the JOINT probability the sim claims --
// the correlation lift over the independent product -- and that number had no
// track record. Every built parlay is now logged pre-game and graded off
// settlement; this line is where the claim meets reality.
async function loadSlipLog(elId = "bbSlipLog", sport = "") {
  if (!isOwner()) return;
  const el = $(elId);
  if (!el) return;
  try {
    const r = await (await fetch("/api/baseball/sliplog" + (sport ? `?sport=${sport}` : ""))).json();
    if (!r.graded) {
      el.innerHTML = `<div class="small" style="color:var(--muted)">🧪 <b>Slip calibration</b>: every parlay you build is now logged (claimed joint % + the independent product) and graded on settlement${r.pending ? ` - <b>${r.pending}</b> awaiting results` : " - starts with your next build"}. This is the scoreboard for the correlation premium, which is where a slip's EV actually lives.</div>`;
      return;
    }
    const pct = (v) => v == null ? "-" : v + "%";
    let html = `🧪 <b>Slip calibration</b>: <b>${r.graded}</b> slips graded · claimed avg <b>${pct(r.avg_claimed_pct)}</b> → hit <b>${pct(r.realized_pct)}</b> <span style="color:var(--muted)">(expected ${r.expected_wins} wins vs ${r.expected_wins_indep} if legs were independent; got <b>${r.wins}</b>)</span>${r.pending ? ` · ${r.pending} pending` : ""}`;
    const st = r.stacked;
    if (st) {
      const ok = st.realized_premium >= 0.5 * st.claimed_premium;
      html += `<div class="small" style="margin-top:3px">🔗 Correlation premium (stacked slips, n=${st.n}): claimed <b>+${st.claimed_premium}</b> extra wins over independent · realized <b class="${ok ? "ev pos" : "ev neg"}">${st.realized_premium >= 0 ? "+" : ""}${st.realized_premium}</b></div>`;
    }
    if (r.calibration && r.calibration.length)
      html += `<div class="small" style="margin-top:2px;color:var(--muted)">` + r.calibration.map((b) =>
        `${b.range}: ${b.claimed}→${b.hit}% (${b.n})`).join(" · ") + `</div>`;
    if (r.graded < 30)
      html += `<div class="small" style="color:var(--muted);margin-top:2px">⚠️ ${r.graded} slips is far too few to judge - the premium verdict needs ~50+. Until then treat every slip EV as a claim, size small, and let this line decide.</div>`;
    html += _slipTimingHtml(r.timing);
    el.innerHTML = html;
  } catch (e) { /* ignore */ }
}

// Does WHEN a slip was built show up in whether it cashed? Two axes: how long
// before its own first game it was made, and the ET hour of the build (the
// "middle of the night" question). Read the EDGE column, not the hit rate -
// the buckets hold different recipes at different claimed odds, so a bucket
// full of 60% doubles out-hits one full of 8% moonshots without the hour
// having done anything. Edge is wins minus what those slips claimed.
function _slipTimingHtml(t) {
  if (!t || (!(t.lead || []).length && !(t.clock || []).length)) return "";
  const row = (c) => {
    const cls = c.edge > 0 ? "ev pos" : c.edge < 0 ? "ev neg" : "";
    const thin = c.n < 10 ? ` <span style="color:var(--muted)" title="too few to read as a tendency">⚠</span>` : "";
    return `<tr><td>${escapeHtml(c.label)}</td><td style="text-align:center">${c.n}${thin}</td>
      <td style="text-align:center">${c.wins}</td><td style="text-align:center">${c.expected}</td>
      <td style="text-align:center" class="${cls}"><b>${c.edge >= 0 ? "+" : ""}${c.edge}</b></td>
      <td style="text-align:center;color:var(--muted)">${c.claimed_pct}%→${c.realized_pct}%</td></tr>`;
  };
  const tbl = (title, rows) => !rows.length ? "" : `<div style="margin-top:4px">${title}</div>
    <div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%">
    <thead><tr><th style="text-align:left">when</th><th>slips</th><th>won</th><th>claimed</th><th>vs claim</th><th>rate</th></tr></thead>
    <tbody>${rows.map(row).join("")}</tbody></table></div>`;
  return `<details class="simdetail" style="margin-top:6px"><summary>⏱️ <b>Does the timing matter?</b> - ${t.n_graded} graded slips by when they were built</summary>
    ${tbl("<b>Lead time</b> before the slip's own first game", t.lead || [])}
    ${tbl("<b>Hour built</b> (Eastern)", t.clock || [])}
    <div class="small" style="color:var(--muted);margin-top:4px">${escapeHtml(t.note || "")}${(t.n_lead || 0) < (t.n_graded || 0) ? ` ${t.n_graded - t.n_lead} older slip(s) carry no per-leg start time and sit out the lead table.` : ""}</div>
  </details>`;
}

// ---- Baseball model track record ------------------------------------------
async function loadBaseballRecord() {
  if (!isOwner()) return;   // model track record is owner-only data
  try {
    const r = await (await fetch("/api/baseball/record")).json();
    const el = $("bbRecord");
    if (!el) return;
    if (!r.graded) {
      el.innerHTML = r.pending ? `<span>Model track record: ${r.pending} picks awaiting results…</span>` : "";
      return;
    }
    let html = pickRecordHtml(r, "runs");
    const extra = [];
    // Blend components graded separately: does the deep engine earn its weight?
    const ms = r.model_split;
    if (ms && (ms.factor || ms.deep)) {
      const f = (x, nm) => x ? `${nm} <b>${x.acc_pct}%</b> <span style="color:var(--muted)">(Brier ${x.brier}, ${x.n})</span>` : `${nm} - `;
      extra.push(`🧬 Split: ${f(ms.factor, "factor")} · ${f(ms.deep, "deep")} · ${f(ms.blend, "blend")} - the blend weight auto-tunes on this once 40+ games carry both.`);
    }
    // Live calibration: temperature reining in high-end overconfidence, fit on
    // this record. T=1.00 = no correction yet (too little data); >1 = active.
    const ct = r.calibration_temps;
    if (ct && (ct.win_t > 1.03 || ct.prop_t > 1.03)) {
      const bits = [];
      if (ct.win_t > 1.03) bits.push(`win 80%→<b>${ct.win_ex80}%</b> <span style="color:var(--muted)">(${ct.win_n})</span>`);
      if (ct.prop_t > 1.03) bits.push(`props 80%→<b>${ct.prop_ex80}%</b> <span style="color:var(--muted)">(${ct.prop_n})</span>`);
      extra.push(`🎯 Calibrating overconfidence: ${bits.join(" · ")} - <b>only</b> high-confidence picks are pulled toward their real hit-rate; moderate favorites (≤~60%) are left as-is, so the correction never manufactures a fake negative edge (auto-fit on this record).`);
    }
    if (extra.length)
      html += `<div class="small" style="margin-top:3px">${extra.join(" &nbsp;·&nbsp; ")}</div>`;
    el.innerHTML = html;
  } catch (e) { /* ignore */ }
}

// Shared scoreboard renderer for a graded pick ledger (MLB + NFL): headline
// W-L / fee-inclusive ROI / Brier / pending, then edge ROI, CLV (pre-game
// closes), sim totals in the sport's unit, calibration buckets, small-n note.
function pickRecordHtml(r, unitWord) {
  const pct = (v) => (v >= 0 ? "+" : "") + v + "%";
  const briefBrier = r.brier != null
    ? ` · Brier <b style="color:${r.brier < 0.25 ? "#3ad17a" : "#e0566a"}">${r.brier}</b><span style="color:var(--muted)">/${r.brier_baseline}</span>` : "";
  // Headline: W-L is noisy at small n; the lines below are what actually matter.
  let html = `Model record: <b>${r.wins}-${r.losses}</b> (${r.accuracy_pct}%)` +
    (r.roi_pct != null ? ` · ROI <b class="${r.roi_pct >= 0 ? "ev pos" : "ev neg"}">${pct(r.roi_pct)}</b>${r.fees_included ? `<span style="color:var(--muted)"> after fees</span>` : ""}` : "") +
    briefBrier + (r.pending ? ` · ${r.pending} pending` : "");
  // The real tests: edge-filtered ROI (bets you'd actually place) + CLV.
  const extra = [];
  if (r.roi_edge_pct != null)
    extra.push(`Edge bets (≥${r.edge_threshold}¢): <b class="${r.roi_edge_pct >= 0 ? "ev pos" : "ev neg"}">${pct(r.roi_edge_pct)}</b> ROI <span style="color:var(--muted)">(${r.edge_bets})</span>`);
  if (r.clv_avg != null)
    extra.push(`CLV <b class="${r.clv_avg >= 0 ? "ev pos" : "ev neg"}">${r.clv_avg >= 0 ? "+" : ""}${r.clv_avg}¢</b> <span style="color:var(--muted)">(${r.clv_positive_pct}% beat close, ${r.clv_n}${r.clv_note ? `; ${r.clv_note}` : ""})</span>`);
  else if (r.clv_note)
    extra.push(`CLV <span style="color:var(--muted)">accruing - ${r.clv_note}</span>`);
  if (r.totals_accuracy) {
    const t = r.totals_accuracy;
    extra.push(`Sim totals: predicted <b>${t.predicted_avg}</b> vs actual <b>${t.actual_avg}</b> (off by <b>${t.mean_abs_error}</b> ${unitWord} avg, bias ${t.bias >= 0 ? "+" : ""}${t.bias}, ${t.n} games${t.mixed_versions ? "; mixes model versions until the current one has 30+" : ""})`);
  }
  if (r.calibration && r.calibration.length)
    extra.push("Calibration " + r.calibration.map((b) =>
      `${b.range}: ${b.predicted}→<b style="color:${Math.abs(b.actual - b.predicted) <= 8 ? "#3ad17a" : "var(--muted)"}">${b.actual}%</b>`).join(" · "));
  if (extra.length)
    html += `<div class="small" style="margin-top:3px">${extra.join(" &nbsp;·&nbsp; ")}</div>`;
  if (r.graded < 50)
    html += `<div class="small" style="color:var(--muted);margin-top:2px">⚠️ Only ${r.graded} graded - too few to judge; W-L is mostly noise until ~100+. Watch Brier (&lt;0.25 = real signal) and CLV.</div>`;
  return html;
}

// ---- NFL model track record (the MLB scoreboard, ported) -------------------
async function loadNflRecord() {
  if (!isOwner()) return;   // model track record is owner-only data
  loadSlipLog("nflSlipLog", "nfl");   // football's slips grade in the same ledger
  const el = $("nflRecord");
  if (!el) return;
  try {
    const d = await (await fetch("/api/nfl/record")).json();
    const reg = d.regular || {}, pre = d.preseason || {};
    let html = "";
    if (reg.graded) html += pickRecordHtml(reg, "points");
    else if (reg.pending) html += `<span>Model track record: ${reg.pending} picks awaiting results…</span>`;
    // Kalshi's own record on the same games: a hit rate means little without the market's beside it
    const mb = reg.market || {};
    if (mb.n) html += `<div class="small" style="margin-top:3px">Same ${mb.n} games: our picks won <b>${mb.model_pct}%</b>, Kalshi's favourite <b>${mb.fav_pct != null ? `${mb.fav_pct}%` : "-"}</b> · log loss ours <b>${mb.ll_model}</b> vs Kalshi's <b>${mb.ll_market}</b> <span style="color:var(--muted)">(lower is better; ${escapeHtml(mb.basis || "")})</span></div>`;
    if (pre.graded || pre.pending) {
      const line = pre.graded
        ? `Preseason (separate book - different distribution): <b>${pre.wins}-${pre.losses}</b>` +
          (pre.roi_pct != null ? ` · ROI ${pre.roi_pct >= 0 ? "+" : ""}${pre.roi_pct}% after fees` : "") +
          (pre.brier != null ? ` · Brier ${pre.brier}` : "") +
          (pre.pending ? ` · ${pre.pending} pending` : "")
        : `Preseason: ${pre.pending} picks awaiting results…`;
      html += `<div class="small" style="color:var(--muted);margin-top:4px">${line}</div>`;
    }
    el.innerHTML = html;
    el.style.display = html ? "" : "none";
  } catch (e) { /* ignore */ }
}

// ---- Prop recorder track record -------------------------------------------
async function loadPropLog() {
  if (!isOwner()) return;   // prop recorder log is owner-only data
  const el = $("bbPropLog");
  if (!el) return;
  el.innerHTML = `<div class="empty">Loading the prop track record…</div>`;
  try {
    const r = await (await fetch("/api/baseball/proplog")).json();
    if (r.error) { el.innerHTML = `<div class="empty">${r.error}</div>`; return; }
    const rec = r.recorder || {};
    if (!r.graded) {
      el.innerHTML = `<div class="empty">${rec.logged || 0} props logged, ${r.pending || 0} awaiting results. Keep the app open - the recorder logs each game's props and grades them once finals post.</div>`;
      return;
    }
    const briercell = (v, n) => v == null ? "-" :
      `<b style="color:${v < 0.25 ? "#3ad17a" : "#e0566a"}">${v}</b>`;
    const roiline = (label, o) => {
      if (!o) return `${label}: <span style="color:var(--muted)">no qualifying bets yet</span>`;
      const cls = o.roi_pct >= 0 ? "ev pos" : "ev neg";
      return `${label}: <b class="${cls}">${o.roi_pct >= 0 ? "+" : ""}${o.roi_pct}%</b> ROI · ${o.win_pct}% W <span style="color:var(--muted)">(${o.bets} bets, ${o.pnl_per_contract_c >= 0 ? "+" : ""}${o.pnl_per_contract_c}¢/contract)</span>`;
    };
    let html = `Graded <b>${r.graded}</b> props (${r.hit_rate_pct}% hit the line) · ${r.pending} pending`;
    html += `<div class="small" style="margin-top:4px">Brier (lower=better, 0.25=coin flip): ` +
      `model ${briercell(r.model_brier)} · recent-form ${briercell(r.recent_brier)} · Kalshi price ${briercell(r.market_brier)} <span style="color:var(--muted)">(n=${r.brier_n})</span></div>`;
    html += `<div class="small" style="margin-top:3px">${roiline("Bet model edge ≥" + r.min_edge + "¢ (entry price, after fees)", r.model_edge_roi)}</div>`;
    html += `<div class="small" style="margin-top:2px">${roiline("Bet recent-form edge ≥" + r.min_edge + "¢ (entry price, after fees)", r.recent_edge_roi)}</div>`;
    if (r.calibration && r.calibration.length)
      html += `<div class="small" style="margin-top:3px">Model calibration: ` + r.calibration.map((b) =>
        `${b.range}: ${b.predicted}→<b style="color:${Math.abs(b.actual - b.predicted) <= 8 ? "#3ad17a" : "var(--muted)"}">${b.actual}%</b> <span style="color:var(--muted)">(${b.n})</span>`).join(" · ") + `</div>`;
    const clv = r.clv || {};
    if (clv.picks) {
      const cls = clv.avg_clv_cents >= 0 ? "ev pos" : "ev neg";
      html += `<div class="small" style="margin-top:6px" title="Closing-line value: for props the model flagged at first sight, did Kalshi's CLOSING price move toward our number? Beating the close consistently proves edge independent of win/loss luck.">📐 <b>CLV</b> (beat-the-close): <b class="${cls}">${clv.avg_clv_cents >= 0 ? "+" : ""}${clv.avg_clv_cents}¢</b> avg · beat close <b>${clv.beat_close_pct}%</b>${clv.push_pct ? ` (push ${clv.push_pct}%)` : ""} · won ${clv.win_pct}% <span style="color:var(--muted)">(${clv.picks} flagged picks)</span></div>`;
      if (clv.picks < 50)
        html += `<div class="small" style="color:var(--muted)">CLV needs ~50+ picks to mean much - it accumulates as the recorder runs.</div>`;
    } else {
      html += `<div class="small" style="color:var(--muted);margin-top:6px">📐 CLV (beat-the-close) starts tracking from today's props - the recorder now snapshots each prop's ENTRY price and compares it to the close.</div>`;
    }
    if (r.graded < 100)
      html += `<div class="small" style="color:var(--muted);margin-top:3px">⚠️ Only ${r.graded} graded - too few to trust the ROI; watch the Brier scores converge first (~100+ needed).</div>`;
    el.innerHTML = html;
  } catch (e) {
    el.innerHTML = `<div class="empty">Couldn't load the prop record - try again.</div>`;
  }
}

// ---- Wire up --------------------------------------------------------------
async function init() {
  // Subscription tier (cookie-backed; the server enforces gating).
  try { TIERMATRIX = await (await fetch("/api/tiers")).json(); }
  catch (e) { TIERMATRIX = { feature_min: {}, tiers: { free: { max_sims: 1000, price: "$0" } } }; }
  if ($("tierSel")) {
    // Reflect the SELECTED tier (so the owner can preview the customer view),
    // not the server-resolved one (which is always 'owner' until enforced).
    $("tierSel").value = localStorage.getItem("tier") || "owner";
    $("tierSel").addEventListener("change", () => { setTier($("tierSel").value); location.reload(); });
  }
  applyTierUI();

  // Bankroll / Kelly settings (persisted locally; stakeText reads them).
  $("bankroll").value = localStorage.getItem("bankroll") || "";
  $("kellyMult").value = localStorage.getItem("kellyMult") || "0.5";
  $("bankroll").addEventListener("input", () => {
    localStorage.setItem("bankroll", $("bankroll").value);
  });
  $("kellyMult").addEventListener("change", () => {
    localStorage.setItem("kellyMult", $("kellyMult").value);
  });

  // Bet ledger
  $("betAddBtn").addEventListener("click", addBet);

  // Pages and views: wired, the static notes folded, then the place the address (or the last visit) names
  setupTabs();
  foldLongNotes();
  const [_p0, _v0] = _placeFromAddress();
  showPage(_p0, _v0);
  if ($("propLogBtn")) $("propLogBtn").addEventListener("click", loadPropLog);

  // Sports setup
  $("sportBtn").addEventListener("click", loadSports);
  $("sportSel").addEventListener("change", loadSports);
  $("sportHideThin").addEventListener("change", renderSports);

  // Weather setup
  $("wxBtn").addEventListener("click", loadWeather);
  $("wxCity").addEventListener("change", loadWeather);
  if ($("wxDate")) $("wxDate").addEventListener("change", loadWeather);

  // Commodities

  // Best-ball team grader (multi-team)
  if ($("gradeTeams")) {
    loadGradeTeams();                          // restore saved teams (else a blank one)
    $("gradeAddBtn").addEventListener("click", () => addGradeTeam());
    $("gradeMineBtn").addEventListener("click", gradeAddMine);
    $("gradeSaveBtn").addEventListener("click", () => saveGradeTeams(false));
    refreshAiKeyStatus();
  }

  // Mega combo maker
  $("cmbBtn").addEventListener("click", buildCombine);
  $("cmbRecBtn").addEventListener("click", buildRecommended);
  document.querySelectorAll("#cmbSubtabs .subtab").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#cmbSubtabs .subtab").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      const rec = b.dataset.cmbsub === "rec";
      $("cmbRecView").classList.toggle("hidden", !rec);
      $("cmbMakerView").classList.toggle("hidden", rec);
      $("combineOut").classList.toggle("hidden", rec);
    });
  });

  // The MLB slate's 20 s auto-refresh left with the paused season (2026-12-03). It ran only while the owner was
  // in the foreground and not typing: a backgrounded phone freezes timers and fires them all at once on return.

  // Coming back to the app is a fresh start for the slate's failure backoff, not a continued one.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    _slateFails = 0;
  });
}

init();

// ---- Auto-update watcher --------------------------------------------------
// Poll the server's build token; when it changes (a push went live), show a
// one-tap "refresh for the update" banner. Combined with the server-side
// self-updater, a push reaches the phone with nothing to do but tap.
let _buildToken = null;
async function _checkForUpdate() {
  if (document.hidden) return;    // a backgrounded phone needs no update pings
  try {
    const d = await (await fetch("/api/version", { cache: "no-store" })).json();
    if (!d || !d.v) return;
    if (_buildToken == null) { _buildToken = d.v; return; }   // first read = baseline
    if (d.v !== _buildToken && !$("updateBanner")) _showUpdateBanner();
  } catch (e) { /* offline / server restarting - ignore */ }
}
function _showUpdateBanner() {
  const bar = document.createElement("div");
  bar.id = "updateBanner";
  bar.innerHTML = `🔄 <b>New version available</b> <button id="updateBtn">Refresh</button>`;
  document.body.appendChild(bar);
  $("updateBtn").addEventListener("click", () => location.reload(true));
}
setInterval(_checkForUpdate, 60000);   // check every minute
_checkForUpdate();

// Which code is running (the owner's handoff, 2026-12-16, 10.6): the server's commit, the PC worker's commit from
// its last heartbeat and whether they agree, and the engine versions -- read once a page load, never polled.
async function _drawVersions() {
  const el = $("buildVersions");
  if (!el) return;
  try {
    const d = await (await fetch("/api/version/full", { cache: "no-store" })).json();
    const pc = d.pc || {};
    const pcTxt = pc.state === "off" || !pc.commit ? `PC ${pc.state === "off" ? "off" : "not reporting"}`
      : `PC ${escapeHtml(pc.commit)}${d.same_code === false ? " (older code)" : d.same_code ? " (same code)" : ""}`;
    const eng = (d.engines || []).map((e) => `${escapeHtml(e.label)} ${escapeHtml(String(e.value))}`).join(" · ");
    el.innerHTML = ` · server ${escapeHtml(d.server_commit || "unknown")} · ${pcTxt}`
      + (eng ? ` <details class="buildeng"><summary>engines</summary>${eng}</details>` : "");
  } catch (e) { /* the version line is information only */ }
}
_drawVersions();

// Register the service worker (PWA / installable). Only works on a secure
// context (https or localhost); silently skips otherwise.
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}


// ---- Warm-up status bar -----------------------------------------------------
// The app keeps its game simulations hot in the background. Whether that has
// finished used to be invisible: you opened the app, pressed Build, and only
// then found out the board was cold and you were in for a wait. This says so up
// front, counts the games as they come ready, and tells you when it is done.
let _warmWasCold = false;
async function pollWarm() {
  const bar = $("warmBar");
  if (!bar) return;
  try {
    const date = ($("bbDate") && $("bbDate").value) || "";
    const d = await (await fetch("/api/warm" + (date ? "?date=" + date : ""))).json();
    // The service worker converts a dead fetch into clean JSON ({error,
    // offline}), so a deploy swap's failed poll LOOKS like a status and was
    // rendered: "undefined/undefined games ready". An answer with no counts
    // is not a status -- say nothing, exactly like the catch below.
    if (d && (d.error != null || d.total == null)) return;
    // PC status light (top right), BEFORE the early returns so it updates on
    // every poll: green = the PC's 60s heartbeat is fresh; yellow = alive but
    // its checkout is behind this server -- finishing the build it is on (it
    // updates between builds, never mid-build) or unable to pull, and the
    // tooltip says which; red = no heartbeat 5+ min.
    const dot = $("pcDot");
    if (dot && d.pc) {
      const st = d.pc.state;
      dot.classList.remove("hidden");
      dot.style.color = st === "on" ? "var(--yes)"
        : st === "behind" ? "#e8b93c" : "var(--no)";
      dot.title = st === "on"
        ? `🖥️ PC online - heartbeat ${d.pc.seen_s}s ago, code up to date`
        : st === "behind"
        ? (d.pc.pull_error
          ? `🖥️ PC online on older code (${d.pc.commit || "?"}, server ${d.pc.server_commit || "?"}) - its git pull is FAILING: ${d.pc.pull_error}`
          : d.pc.task
          ? `🖥️ PC online on older code (${d.pc.commit || "?"}, server ${d.pc.server_commit || "?"}) - it updates as soon as the build it is on finishes: ${d.pc.task}`
          // a loop too old to report its build (it is the code being waited on)
          // or one between builds: either should pull within a cycle
          : `🖥️ PC online on older code (${d.pc.commit || "?"}, server ${d.pc.server_commit || "?"}) - it reports no build in progress; if this stays yellow past a cycle, the PC's console has the git pull error`)
        : d.pc.seen_s == null
        ? "🖥️ PC has never checked in - is pc_loop running?"
        : `🖥️ PC unreachable - last heartbeat ${Math.round(d.pc.seen_s / 60)}m ago (powered off? network? token?)`;
      dot.title += pcDiagText(d.pc);
    }
    // Hidden only when there is truly nothing to say: ready, or a real slate
    // with zero games. total===0 alone is NOT that -- during the slate build
    // (the LONGEST wait) total is 0 and slate_ready is false, and hiding then
    // made the "Building today's board" state unreachable: the bar appeared
    // only after the board existed, skipping the very wait it was built for.
    if (!d || d.ready || (d.total === 0 && d.slate_ready)) {
      // Only announce readiness if the user actually saw it warming.
      if (_warmWasCold && d && d.ready) {
        bar.className = "warmbar ready";
        bar.innerHTML = `<b>✅ Ready</b> - all ${d.total} games simulated. Builds are instant now.`;
        setTimeout(() => bar.classList.add("hidden"), 6000);
        _warmWasCold = false;
      } else {
        bar.classList.add("hidden");
      }
      return;
    }
    // Only arm the "✅ Ready" flash when a REAL warm count was shown. A fresh
    // deploy briefly reads 0/0 while the board is adopted from the shared disk
    // and then lands fully warm -- flashing "all 15 games simulated" over that
    // half-second read as noise, not news.
    if (d.total > 0) _warmWasCold = true;
    bar.classList.remove("hidden");
    bar.className = "warmbar";
    const pct = d.total ? Math.round(100 * d.warm / d.total) : 0;
    // What the warmer is on RIGHT NOW -- a matchup while simulating, or the
    // board rebuild -- so a slow stretch reads as progress, not a freeze.
    const doing = d.at ? `simulating ${escapeHtml(String(d.at))}`
      : d.phase === "board" ? "refreshing the board" : "";
    const at = doing ? ` <span class="warmat">${doing}</span>` : "";
    // Two states that used to be indistinguishable from "working": the warmer
    // hasn't been heard from in a long time, and warming is erroring out.
    let extra = "";
    if (d.stalled) {
      extra = `<div class="warmnote">⚠️ Warming looks stuck — Build still works, the first one just pays for its own simulation.</div>`;
    } else if (d.warm_err) {
      extra = `<div class="warmnote">⚠️ last warm error: ${escapeHtml(String(d.warm_err))}</div>`;
    }
    bar.innerHTML = `<div class="warmrow"><b>⏳ Warming up</b>
        <span>${d.warm}/${d.total} games ready${at}</span></div>
      <div class="warmtrack"><div class="warmfill" style="width:${pct}%"></div></div>
      <div class="warmnote">${d.slate_ready
        ? "You can build now, but it'll be quicker once this finishes."
        : d.total > 0
        ? "Refreshing today's board - you can still build."
        : "Building today's board…"}</div>${extra}`;
  } catch (e) { /* offline - say nothing rather than something wrong */ }
}
setInterval(() => { if (!document.hidden) pollWarm(); }, 5000);
// ---- screen wake lock -------------------------------------------------------
// The owner's explicit wish: the phone must not turn anything off while Vigil
// is on screen. The Wake Lock API holds the screen awake whenever the tab is
// visible; the OS releases it on backgrounding (that part is not optional) and
// it is re-acquired the moment the tab returns. Battery is the owner's to
// spend. Silently a no-op on browsers without the API or in power-save mode.
let _wakeLock = null;
async function _wakeAcquire() {
  try {
    if (_wakeLock || !("wakeLock" in navigator) || document.hidden) return;
    _wakeLock = await navigator.wakeLock.request("screen");
    _wakeLock.addEventListener("release", () => { _wakeLock = null; });
  } catch (e) { _wakeLock = null; }
}
_wakeAcquire();
setTimeout(checkFanfare, 1200);      // first open: let the board start loading first

document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  _wakeAcquire();
  pollWarm();
  // the NFL sim / Pick 6 view on screen redraws by the clock (a game that kicked off while the tab slept leaves the
  // list) and refreshes a list 15+ minutes old behind it (initNFLSim; an Opus review, 2026-12-07)
  const nsr = document.getElementById("nflSimResults");
  if (_nflSimData && nsr && nsr.offsetParent !== null) initNFLSim();
  checkFanfare();          // did the Angels/Steelers finish while you were away?
  // A build whose polling was severed while the phone had the tab suspended
  // reattaches by itself the moment the user comes back -- the finished slip
  // is waiting in the job file, and tapping a link should be the fallback,
  // not the price of switching apps.
  if (window._comboResume && !comboBuilding) {
    const r = window._comboResume;
    window._comboResume = null;
    r();
  }
});
pollWarm();

// ---- DraftKings scoring card ------------------------------------------------
// Served from dk_scoring.py, which is the SAME table the simulators score with.
// Showing a hand-typed copy would be worse than showing nothing: it would drift,
// and the reader would trust it. Auditing the real constants against DK's
// published tables is what turned up the UFC reversal (3 vs 5), the NFL turnover
// penalty (-2 vs -1) and its missing yardage bonuses, and the invented F1 and
// NASCAR finishing tables.
let _dfsScoreFor = null;
async function dfsShowScoring() {
  const box = $("dfsScoreBox"), sport = $("dfsSport").value;
  if (!box) return;
  if (_dfsScoreFor !== sport) {
    box.innerHTML = `<div class="small" style="color:var(--muted)">Loading scoring…</div>`;
    try {
      const d = await (await fetch("/api/dfs/scoring?sport=" + encodeURIComponent(sport))).json();
      const groups = (d && d.groups) || [];
      box.innerHTML = groups.length
        ? `<div class="combomaker" style="padding:8px">
             <div class="small" style="margin-bottom:6px">📋 <b>DraftKings scoring - ${sport.toUpperCase()}</b>
               <span style="color:var(--muted)">· every simulated result is converted with exactly these values</span></div>
             <div style="display:flex;flex-wrap:wrap;gap:14px">
               ${groups.map((g) => `<div style="min-width:210px">
                 <div class="small" style="font-weight:600;margin-bottom:2px">${escapeHtml(g.group)}</div>
                 ${g.rows.map(([lbl, val]) => `<div class="small" style="display:flex;justify-content:space-between;gap:10px">
                    <span style="color:var(--muted)">${escapeHtml(lbl)}</span><b>${escapeHtml(val)}</b></div>`).join("")}
               </div>`).join("")}
             </div></div>`
        : `<div class="small" style="color:var(--muted)">No scoring table for this sport yet.</div>`;
      _dfsScoreFor = sport;
    } catch (e) {
      box.innerHTML = `<div class="small" style="color:var(--muted)">Couldn't load the scoring table.</div>`;
    }
  }
  box.classList.remove("hidden");
}
(function () {
  const a = document.getElementById("dfsScoreToggle");
  if (!a) return;
  a.addEventListener("click", (e) => {
    e.preventDefault();
    const box = $("dfsScoreBox");
    if (box && !box.classList.contains("hidden")) {
      box.classList.add("hidden");
      a.textContent = "📋 Show DraftKings scoring";
      return;
    }
    a.textContent = "📋 Hide DraftKings scoring";
    dfsShowScoring();
  });
  const sel = document.getElementById("dfsSport");
  if (sel) sel.addEventListener("change", () => {
    const box = $("dfsScoreBox");
    if (box && !box.classList.contains("hidden")) dfsShowScoring();   // re-fetch for the new sport
  });
})();

// ---- DFS CSV: file picker + drag-and-drop -----------------------------------
// The salaries file used to require open-the-file-copy-everything-paste; on a
// phone that is misery. The button routes through the OS file picker (Files /
// Drive on Android, the Files app on iOS) and drop works on desktop; both land
// the text in the SAME textarea the paste flow reads, so nothing downstream
// changes. Reading client-side via FileReader -- the file never uploads
// anywhere, exactly like pasting.
(function () {
  const ta = document.getElementById("dfsCsv");
  const fi = document.getElementById("dfsFile");
  const nameEl = document.getElementById("dfsFileName");
  if (!ta) return;
  const load = (file) => {
    if (!file) return;
    const r = new FileReader();
    r.onload = () => {
      ta.value = String(r.result || "");
      // a programmatic fill fires no input event: the player picker reads the new pool here
      if (typeof dfsPickLoadSheet === "function") dfsPickLoadSheet();
      if (nameEl) nameEl.textContent = `\u2713 ${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB, ${ta.value.split("\n").filter(Boolean).length - 1} players)`;
    };
    r.onerror = () => { if (nameEl) nameEl.textContent = "Couldn't read that file - try paste instead."; };
    r.readAsText(file);
  };
  if (fi) fi.addEventListener("change", () => { load(fi.files && fi.files[0]); fi.value = ""; });
  ["dragenter", "dragover"].forEach((ev) => ta.addEventListener(ev, (e) => {
    e.preventDefault();
    ta.style.borderColor = "#7aa2ff";
  }));
  ta.addEventListener("dragleave", () => { ta.style.borderColor = ""; });
  ta.addEventListener("drop", (e) => {
    e.preventDefault();
    ta.style.borderColor = "";
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) load(f);
  });
})();


// ---- DFS contest coach ------------------------------------------------------
// Which objective and how big a field sample, from the two numbers the user
// already typed. The logic the tooltip can't fit: a double-up pays half the
// field, so the MEDIAN wins it -- max projection. A small GPP is won by a
// high score -- ceiling. A 100k+ monster is won by being different AND right
// (thousands of entries already hold the chalk ceiling build) -- leverage.
// The sample maps the FIELD's score distribution; your placement in a huge
// contest lives in its extreme tail, and 600 points cannot draw a tail. It is
// an accuracy knob, not an edge knob: raise it if win%/ROI jump between
// identical runs, lower it if the build feels slow.
// The measured sample per sport (dfslog.sample_reco / sample_noise, loaded
// with the look-back): the smallest opponent field at which win% and ROI
// hold still between fields, per entry-count bucket. Until it loads, or for
// a sport nobody has measured, the contest-shaped rule below stands.
let _dfsSampleReco = null, _dfsSampleNoise = null;
function _dfsMeasuredSample(sport, entries) {
  const reco = (_dfsSampleReco || {})[sport];
  if (!reco) return null;
  const buckets = Object.keys(reco).map(Number).filter((b) => b > 0);
  if (!buckets.length) return null;
  const want = Math.log(Math.max(1, entries || 1));
  const bucket = buckets.reduce((a, b) => (Math.abs(Math.log(b) - want) < Math.abs(Math.log(a) - want) ? b : a));
  const sample = reco[String(bucket)];
  const row = ((_dfsSampleNoise || {}).rows || []).find((r) => r.sport === sport);
  const g = row ? (row.grid || []).find((x) => x.entries === bucket && x.sample === sample) : null;
  return { sample, bucket, date: row ? row.date : null, swing: g ? { win: g.win_mean, win_sd: g.win_sd, cash_sd: g.cash_sd, roi_sd: g.roi_sd } : null };
}
// `apply` sets the boxes (the picker filling a contest); a manual edit only
// shows the advice with a button, so a value you typed is never overwritten.
function dfsRecommend(apply) {
  const box = $("dfsRecoBox");
  if (!box) return;
  const contest = ($("dfsContest") || {}).value || "";
  const entries = parseInt(($("dfsEntries") || {}).value, 10) || 0;
  const sport = ($("dfsSport") || {}).value || "";
  if (!contest) { box.innerHTML = ""; return; }
  let obj, sample, why, lineups = null;
  const showdown = !!(_dfsDkShape && _dfsDkShape.showdown);
  if (contest === "double_up") {
    obj = "projection"; sample = 600;
    why = "a double-up pays half the field, so the median score wins it - build for the highest average, not the boom";
  } else if (showdown && sport === "nfl") {
    // One game: the server simulates it deep and builds one entry per
    // captain under the showdown rules. Leverage is not offered here -- its
    // ownership estimate saturates on a one-game pool and the record says a
    // WR captain at a real price beats a fade at the captain slot.
    obj = "ceiling"; sample = entries >= 50000 ? 2000 : 1200; lineups = entries >= 20000 ? 5 : 3;
    why = `a showdown: ${lineups} entries with a different captain each (the way a big single-game GPP is played), every one under the construction rules, scored against one ${sample.toLocaleString()}-lineup field`;
  } else if (entries >= 100000) {
    obj = "leverage"; sample = 2500;
    why = `${entries.toLocaleString()} entries: thousands already hold the chalk ceiling build, so winning takes being different AND right - and a field this size is decided deep in the score distribution's tail, which a small sample can't map`;
  } else if (entries >= 1000) {
    obj = "ceiling"; sample = 1200;
    why = "a mid-size GPP is won by a boom score - chase ceiling; a moderate sample steadies the payout-curve estimate";
  } else {
    obj = "ceiling"; sample = 600;
    why = "small GPP: ceiling wins it, and a modest sample resolves a small field fine";
  }
  const m = _dfsMeasuredSample(sport, entries);
  if (m && m.sample) {
    sample = m.sample;
    why += `. Measured for ${sport.toUpperCase()}${m.date ? ` on the ${m.date} slate` : ""}: ${m.sample.toLocaleString()} is the smallest sample that holds still at ~${m.bucket.toLocaleString()} entries${m.swing ? ` (win% ${m.swing.win}% \u00b1${m.swing.win_sd}, cash% \u00b1${m.swing.cash_sd}, ROI \u00b1${m.swing.roi_sd} pts between opponent fields)` : ""}`;
  }
  if (apply === true) {
    if ($("dfsObjective")) $("dfsObjective").value = obj;
    if ($("dfsField")) $("dfsField").value = sample;
    if (lineups && $("dfsLineups")) $("dfsLineups").value = lineups;
  }
  // a count set here (or by "Use these") fires no input event: the budget note beside the box reads it again
  if (typeof vigilBudgetPaint === "function") vigilBudgetPaint();
  const curObj = ($("dfsObjective") || {}).value;
  const curSm = parseInt(($("dfsField") || {}).value, 10) || 0;
  const already = curObj === obj && Math.abs(curSm - sample) < 100;
  const objLabel = { projection: "Cash (max projection)", ceiling: "GPP (max ceiling)", leverage: "GPP leverage" }[obj];
  box.innerHTML = `<div class="dfs-note" style="margin:6px 0 2px">\ud83d\udca1 Recommended for ${escapeHtml(sport.toUpperCase())}: <b>${objLabel}</b> + sample <b>${sample.toLocaleString()}</b>${lineups ? ` + <b>${lineups}</b> entries` : ""}${already ? (apply === true ? " \u2713 (applied)" : " \u2713 (set)") : ` <button class="track-mini" style="margin-left:6px" onclick="dfsApplyReco('${obj}',${sample},${lineups || 0})">Use these</button>`}<div class="small" style="color:var(--muted);margin-top:2px">${why}. ${m ? "The sample check in the look-back below is where that number comes from" : "No sample measurement for this sport yet - raise the sample if win%/ROI swing between identical runs; lower it for speed"}.</div></div>`;
}
window.dfsApplyReco = (obj, sample, lineups) => {
  if ($("dfsObjective")) $("dfsObjective").value = obj;
  if ($("dfsField")) $("dfsField").value = sample;
  if (lineups && $("dfsLineups")) $("dfsLineups").value = lineups;
  dfsRecommend();
};
(function () {
  ["dfsContest", "dfsEntries"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) { el.addEventListener("change", dfsRecommend); el.addEventListener("input", dfsRecommend); }
  });
  // the advice is per sport now (the measured sample), so it follows the switch
  if ($("dfsSport")) $("dfsSport").addEventListener("change", dfsRecommend);
})();

// ---- DFS look-back --------------------------------------------------------------
// The builder's graded record: per sport and objective, projected vs actual,
// how often the actual landed inside the lineup's own floor / ceiling band,
// and the corrections in force. Read after every build and on demand.
async function loadDfsLookback() {
  const box = $("dfsLookbackBody"), note = $("dfsLookbackNote");
  if (!box) return;
  try {
    const d = await (await fetch("/api/dfs/lookback")).json();
    if (d.error) { box.textContent = d.error; return; }
    const rows = d.rows || [];
    const objName = { projection: "Cash (max projection)", ceiling: "GPP (max ceiling)", leverage: "GPP leverage", confidence: "Most confident", median: "Cash (median)",
                      "tourney:top_win": "Board: top win%", "tourney:top_money": "Board: top money%", "tourney:top_top1": "Board: top-1%" };
    let html = "";
    if (!rows.length) {
      html += `<div>No graded lineups yet. ${d.n_logged ? `<b>${d.n_logged}</b> logged and waiting for their events to finish.` : "Build a lineup for a big event and it is logged automatically."}</div>`;
    } else {
      html += `<div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">sport</th><th style="text-align:left">objective</th><th>events</th><th>lineups</th><th>proj</th><th>actual</th><th>bias</th><th>beat proj</th><th>in band</th><th>MAE/player</th></tr></thead><tbody>`;
      for (const r of rows) {
        const best = (d.best_objective || {})[r.sport] === r.objective;
        const bias = r.bias_pct > 0 ? `<span style="color:#3ad17a">+${r.bias_pct}%</span>` : `<span style="color:#e0566a">${r.bias_pct}%</span>`;
        html += `<tr><td>${r.sport.toUpperCase()}</td><td>${objName[r.objective] || r.objective}${best ? " ⭐" : ""}</td><td style="text-align:center">${r.events}</td><td style="text-align:center">${r.lineups}</td><td style="text-align:right">${r.mean_proj}</td><td style="text-align:right"><b>${r.mean_actual}</b></td><td style="text-align:right">${bias}</td><td style="text-align:center">${r.beat_proj_pct}%</td><td style="text-align:center">${r.in_band_pct == null ? `<span style="color:var(--muted)" title="These lineups were logged without a floor and ceiling (the tournament boards' lineups carry none yet), so there is no band to grade: unavailable, not 0%.">n/a</span>` : `${r.in_band_pct}%<span style="color:var(--muted)"> (${r.below_floor_pct}↓ ${r.above_ceiling_pct}↑)${r.n_banded < r.lineups ? ` of ${r.n_banded}` : ""}</span>`}</td><td style="text-align:right">${r.player_mae ?? "-"}</td></tr>`;
      }
      html += `</tbody></table></div><div style="margin-top:4px">⭐ = the objective with the best actual average for that sport (2+ events). "In band" = actual landed between the lineup's own floor and ceiling; a well-sized sim lands there ~80% of the time. "n/a" = no band was logged for those lineups (unavailable, not zero); "of N" = only N of them carried one.${rows.some((r) => r.partial) ? " NASCAR grades omit fastest laps (not in the feed)." : ""}</div>`;
    }
    const corr = d.corrections || {};
    const inForce = [];
    const waiting = [];
    for (const sp of Object.keys(corr)) {
      const meta = (corr[sp] || {})._meta || {};
      for (const g of Object.keys(meta)) {
        const m = meta[g];
        if (m.status === "in force") inForce.push(`${sp.toUpperCase()} ${g} ×${m.factor} (${m.events} events, raw ${m.raw_ratio}, beat no-correction ${Math.round(100 * m.loo_share)}%)`);
        else waiting.push(`${sp.toUpperCase()} ${g}: ${m.status}${m.events != null ? ` (${m.events})` : ""}`);
      }
    }
    const seeded = d.seeded || {};
    const sk = Object.keys(seeded);
    if (sk.length) html += `<div style="margin-top:6px">Seeded from blind backtests: ${sk.map((sp) => `${sp.toUpperCase()} ${seeded[sp].backtest_events} event${seeded[sp].backtest_events === 1 ? "" : "s"} (${(seeded[sp].backtest_players || 0).toLocaleString()} graded projections)${seeded[sp].live_events ? ` + ${seeded[sp].live_events} live` : ""}`).join(" · ")}. A backtested event counts ${d.weights ? d.weights.backtest : 0.5} of a live one and every event decays by recency (half-life ${d.weights ? d.weights.half_life_events : 8} events).</div>`;
    const bt = d.backtest || [];
    if (bt.length) {
      html += `<div class="scroller" style="overflow-x:auto;margin-top:4px"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">backtest</th><th>group</th><th>events</th><th>players</th><th>proj/player</th><th>actual/player</th><th>bias</th><th>MAE</th></tr></thead><tbody>`;
      for (const r of bt) {
        const bias = r.bias_pct > 0 ? `<span style="color:#3ad17a">+${r.bias_pct}%</span>` : `<span style="color:#e0566a">${r.bias_pct}%</span>`;
        html += `<tr><td>${r.sport.toUpperCase()}</td><td style="text-align:center">${r.group}</td><td style="text-align:center">${r.events}</td><td style="text-align:center">${r.players.toLocaleString()}</td><td style="text-align:right">${r.mean_proj}</td><td style="text-align:right"><b>${r.mean_actual}</b></td><td style="text-align:right">${bias}</td><td style="text-align:right">${r.player_mae}</td></tr>`;
      }
      html += `</tbody></table></div>`;
    }
    html += `<div style="margin-top:6px"><b>Corrections in force:</b> ${inForce.length ? inForce.join(" · ") : "none yet"}</div>`;
    if (waiting.length) html += `<div style="color:var(--muted)">Gated: ${waiting.join(" · ")}</div>`;
    const pend = d.pending || {};
    const pk = Object.keys(pend);
    if (pk.length) html += `<div style="margin-top:4px">Waiting on results: ${pk.map((sp) => `${sp.toUpperCase()} ${pend[sp].lineups} lineup${pend[sp].lineups === 1 ? "" : "s"} over ${pend[sp].events} event${pend[sp].events === 1 ? "" : "s"}`).join(" · ")}</div>`;
    const sn = d.scoring_notes || {};
    if (Object.keys(sn).length) html += `<div style="margin-top:4px;color:var(--muted)">Projected under an older scoring table: ${Object.keys(sn).map((sp) => `<b>${sp.toUpperCase()}</b> (${escapeHtml(sn[sp])})`).join("; ")}.</div>`;
    const ng = d.not_graded || {};
    html += `<div style="margin-top:4px;color:var(--muted)">Logged but not graded yet: ${Object.keys(ng).map((sp) => `<b>${sp.toUpperCase()}</b> (${escapeHtml(ng[sp])})`).join("; ")}.</div>`;
    // Football hindsight (dfs_hindsight): the best lineup on the real
    // points, how close ours came, where it would have finished, which
    // projections missed, and the ESPN cross-check.
    for (const h of (d.hindsight || []).slice(0, 3)) {
      const b = h.best || {};
      const fin = (f) => f ? ` · would have finished <b>${f.rank.toLocaleString()}</b> of ${f.of.toLocaleString()} (top ${f.top_pct}%)${f.cashed === true ? " · cashed" : f.cashed === false ? " · out of the money" : ""}` : "";
      html += `<div class="matchup-card" style="margin-top:8px"><div><b>🏈 ${escapeHtml(h.event_key || "")}</b> · draft group ${h.draft_group_id}${h.field ? ` · real field: ${escapeHtml(h.field.name || "")} (${(h.field.entries || 0).toLocaleString()} entries, 1st ${h.field.first ?? "-"}${h.field.cash_line != null ? `, cash line ${h.field.cash_line}` : ""})` : ""}</div>`;
      if (b.lineup) html += `<div style="margin-top:4px">Best lineup on the real points: <b>${b.points}</b> ($${(b.salary || 0).toLocaleString()})${fin(b.finish)} - ${b.lineup.map((p) => `${escapeHtml(p.name)} ${p.points}`).join(", ")} <span style="color:var(--muted)">(${escapeHtml(h.rules || "")})</span></div>`;
      if ((h.ours || []).length) {
        html += `<div class="scroller" style="overflow-x:auto;margin-top:4px"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">lineup</th><th>proj</th><th>actual</th><th>% of best</th><th style="text-align:left">finish</th></tr></thead><tbody>`;
        for (const o of h.ours.slice(0, 12)) {
          const f = o.finish;
          html += `<tr><td>${objName[o.objective] || escapeHtml(o.objective)}</td><td style="text-align:right">${o.proj ?? "-"}</td><td style="text-align:right"><b>${o.actual ?? "-"}</b></td><td style="text-align:right">${o.pct_of_best ?? "-"}%</td><td>${f ? `${f.rank.toLocaleString()} of ${f.of.toLocaleString()} (top ${f.top_pct}%)${f.cashed === true ? " · cashed" : f.cashed === false ? " · no cash" : ""}` : "-"}</td></tr>`;
        }
        html += `</tbody></table></div>`;
      }
      const miss = (h.misses || []).filter((m) => ["pass_yd", "rush_yd", "rec_yd", "rec"].includes(m.stat) && m.n >= 5);
      if (miss.length) html += `<div style="margin-top:4px">Projection misses (${escapeHtml(h.misses_source || "")}): ${miss.map((m) => `${m.pos} ${m.stat.replace("_", " ")} ${m.bias > 0 ? "+" : ""}${m.bias} (MAE ${m.mae}, n ${m.n})`).join(" · ")}</div>`;
      const cx = h.cross || {};
      html += `<div style="margin-top:4px;color:var(--muted)">ESPN cross-check: ${cx.compared || 0} players scored by both feeds, ${(cx.disagree || []).length ? `${cx.disagree.length} disagree: ${cx.disagree.slice(0, 6).map((x) => `${escapeHtml(x.name)} ${x.sleeper} vs ${x.espn}`).join(", ")} (two-point conversions are not in ESPN's box)` : "all agree"}.${h.n_unknown ? ` ${h.n_unknown} pool players had no box score (did not play, or a name the feed spells differently).` : ""}</div></div>`;
    }
    // The sample check: the same lineup against opponent fields of each size,
    // several seeds each, at three entry counts - how much win% / ROI swing
    // with the sample. The coach's per-sport sample is the smallest that
    // holds still (the rule shown), per entry bucket.
    _dfsSampleNoise = d.sample_noise || null;
    _dfsSampleReco = d.sample_reco || null;
    const nz = ((d.sample_noise || {}).rows || []);
    const used = d.sample_used || {};
    if (nz.length) {
      const rule = d.sample_rule || {};
      html += `<div style="margin-top:8px"><b>Sample check</b> <span style="color:var(--muted)">- one built lineup vs opponent fields of each size (${nz[0].grid ? Math.max(...nz[0].grid.map((g) => g.n_seeds)) : 4} fields each), at three contest sizes. Cells: win% \u00b1swing \u00b7 cash% \u00b1swing \u00b7 ROI \u00b1swing, and the distinct opponent lineups the pool actually yielded when fewer than asked. \u2605 = the smallest sample that holds still (win% swing under ${Math.round(100 * (rule.win_cv || 0.08))}% of its mean where win% is ${rule.win_floor || 0.2}%+, cash% swing under ${Math.round(100 * (rule.cash_cv || 0.06))}%, ROI swing under ${Math.round(100 * (rule.roi_cv || 0.1))}% of the return), or the steadiest when none does - the coach uses it.</span></div>`;
      for (const r of nz) {
        const samples = [...new Set((r.grid || []).map((g) => g.sample))].sort((a, b) => a - b);
        const ents = [...new Set((r.grid || []).map((g) => g.entries))].sort((a, b) => a - b);
        const reco = (d.sample_reco || {})[r.sport] || {};
        html += `<div class="scroller" style="overflow-x:auto;margin-top:4px"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">${r.sport.toUpperCase()} ${r.date || ""}${r.event && r.event.n_players ? ` <span style="color:var(--muted)">(${r.event.n_players} in the pool, ${(r.sims || 0).toLocaleString()} sims${used[r.sport] ? `, you build at ${used[r.sport]}` : ""})</span>` : ""}</th>${samples.map((sm) => `<th>${sm.toLocaleString()}</th>`).join("")}</tr></thead><tbody>`;
        for (const en of ents) {
          html += `<tr><td>${en.toLocaleString()} entries</td>` + samples.map((sm) => {
            const g = (r.grid || []).find((x) => x.entries === en && x.sample === sm);
            if (!g) return `<td style="text-align:center">-</td>`;
            const star = reco[String(en)] === sm;
            return `<td style="text-align:center${star ? ";font-weight:bold" : ""}">${star ? "\u2605 " : ""}${g.win_mean}% \u00b1${g.win_sd}<br><span style="color:var(--muted)">cash ${g.cash_mean}% \u00b1${g.cash_sd}<br>ROI ${g.roi_mean >= 0 ? "+" : ""}${g.roi_mean}% \u00b1${g.roi_sd}${g.field && g.field < sm ? `<br>${g.field} distinct` : ""}</span></td>`;
          }).join("") + `</tr>`;
        }
        html += `</tbody></table></div>`;
      }
      html += `<div class="small" style="color:var(--muted);margin-top:2px">Measured on the live slate of the day shown; the PC or a session can refresh it (<code>python3 dfs_backtest.py sample</code>). Past seasons cannot be measured: DraftKings publishes no old salary pools, so no lineup or field can be rebuilt for them.</div>`;
    }
    box.innerHTML = html;
    if (note) note.textContent = "";
    if (typeof dfsRecommend === "function") dfsRecommend();
  } catch (e) {
    box.textContent = "Look-back unavailable.";
  }
}
function initDfsLookback() {
  const btn = $("dfsLookbackGrade");
  if (!btn || btn.dataset.wired) return;
  btn.dataset.wired = "1";
  btn.addEventListener("click", async () => {
    const note = $("dfsLookbackNote");
    if (note) note.textContent = "grading…";
    try {
      const d = await (await fetch("/api/dfs/lookback/grade", { method: "POST" })).json();
      if (note) note.textContent = d.error ? d.error : `graded ${d.graded} lineup${d.graded === 1 ? "" : "s"}`;
    } catch (e) { if (note) note.textContent = "grade failed"; }
    loadDfsLookback();
  });
  loadDfsLookback();
}

// ---- DraftKings contest picker ---------------------------------------------
// Sport -> slate (date/time) -> contest. Picking a contest fills the builder
// from the contest you are actually entering: entries (the field cap), entry
// $, 1st $ and pool $ from DK's payout table, GPP vs double-up from its
// shape, Classic vs Showdown from the slate, and the slate's pool into the
// CSV box. Hand-typed numbers and a pasted CSV were the two ways the contest
// sim ended up modeling a contest that did not exist.
let _dfsDkContests = [], _dfsDkShape = null, _dfsDkBusy = false, _dfsDkSlates = [];
// What a slate IS, in words: a single game names its teams (DraftKings' own
// contest names, dk.slates "matchup"). The list used to say "1 game", and the
// 14-game Thu-Mon classic sorted above the Thursday showdown at the same
// 8:15 PM ET start -- the tab's default, and the slate the owner's Build
// meant for NE @ CHI queued (2026-10-22).
function _dfsSlateWhat(x) {
  if (!x) return "this slate";
  const n = x.games || 1, tag = x.tag ? " " + x.tag : "";
  if (x.sport !== "nfl") return x.matchup || `${n} game${n === 1 ? "" : "s"}${tag}`;
  return x.matchup ? `${x.matchup} showdown` : `${n}-game classic${tag}`;
}
function _dfsSlateOf(dg) { return _dfsDkSlates.find((x) => String(x.draft_group_id) === String(dg)) || null; }
// The picked contest's own payout table (dk.contest_detail tiers), sent with the
// build so the contest sim prices THIS contest, not a fitted curve.
let _dfsDkPay = null;
function _dfsDkKey() { return "dfsDk:" + (($("dfsSport") || {}).value || ""); }
function _dfsDkRemember(dg, id) {
  try { localStorage.setItem(_dfsDkKey(), JSON.stringify({ dg, id })); } catch (e) { /* private mode */ }
}
function _dfsDkRecall() {
  try { return JSON.parse(localStorage.getItem(_dfsDkKey()) || "null"); } catch (e) { return null; }
}
function _dfsDkWhen(iso) {
  // DK's StartDateEst is an Eastern wall-clock with no zone: print it as such.
  const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(iso || "");
  if (!m) return iso || "";
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]));
  const day = d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
  let h = +m[4]; const ap = h >= 12 ? "PM" : "AM"; h = h % 12 || 12;
  return `${day} ${h}:${m[5]} ${ap} ET`;
}
function _dfsDkWhenUtc(iso) {
  // The contest endpoint gives a real UTC instant with seven fractional digits,
  // which not every Date.parse accepts: trim to milliseconds first.
  const t = Date.parse((iso || "").replace(/(\.\d{3})\d+/, "$1"));
  if (!t) return "";
  return new Date(t).toLocaleString("en-US", { weekday: "short", hour: "numeric", minute: "2-digit", timeZone: "America/New_York" }) + " ET";
}
async function loadDfsSlates() {
  const sel = $("dfsDkSlate"), csel = $("dfsDkContest"), info = $("dfsDkInfo");
  if (!sel || !csel) return;
  const sp = $("dfsSport").value;
  sel.innerHTML = `<option value="">loading DraftKings…</option>`;
  csel.innerHTML = `<option value="">- pick a contest -</option>`;
  if (info) info.textContent = "";
  _dfsDkContests = []; _dfsDkShape = null; _dfsDkPay = null;
  loadDfsTourney(null);
  if (typeof loadVigilBudget === "function") loadVigilBudget();
  try {
    const d = await (await fetch(`/api/dfs/slates?sport=${encodeURIComponent(sp)}`)).json();
    const sl = (d.slates || []).filter((x) => x.n_contests > 0);
    if (!sl.length) { sel.innerHTML = `<option value="">no DraftKings slate posted for ${sp.toUpperCase()}</option>`; return; }
    const mem = _dfsDkRecall();
    _dfsDkSlates = sl;
    renderDfsTourneyBuild();
    sel.innerHTML = sl.map((x) => `<option value="${x.draft_group_id}">${_dfsDkWhen(x.starts)} · ${escapeHtml(_dfsSlateWhat(x))} · ${x.n_contests} contests</option>`).join("");
    if (mem && sl.some((x) => String(x.draft_group_id) === String(mem.dg))) sel.value = String(mem.dg);
    await loadDfsContests(mem && String(sel.value) === String(mem.dg) ? mem.id : null);
  } catch (e) {
    sel.innerHTML = `<option value="">DraftKings lobby unavailable</option>`;
  }
}
async function loadDfsContests(preferId) {
  const sel = $("dfsDkSlate"), csel = $("dfsDkContest"), info = $("dfsDkInfo");
  const dg = sel && sel.value;
  csel.innerHTML = `<option value="">- pick a contest -</option>`;
  _dfsDkContests = []; _dfsDkShape = null; _dfsDkPay = null;
  if (!dg) { loadDfsTourney(null); return; }
  try {
    const d = await (await fetch(`/api/dfs/contests?sport=${encodeURIComponent($("dfsSport").value)}&dg=${encodeURIComponent(dg)}`)).json();
    _dfsDkContests = d.contests || []; _dfsDkShape = d.shape || null;
    renderDfsContestOptions();
    // the PC's tournament board is per slate, not per contest: show it as
    // soon as the slate is known to be a showdown
    loadDfsTourney(dg);
    if (preferId && _dfsDkContests.some((c) => String(c.id) === String(preferId))) {
      csel.value = String(preferId);
      await applyDfsContest(preferId);
    } else if (info) {
      info.textContent = `${_dfsDkShape && _dfsDkShape.showdown ? "Showdown" : "Classic"} slate${_dfsDkShape ? ` · ${_dfsDkShape.n_players} in the pool` : ""} · ${_dfsDkContests.length} contests - pick one to fill the builder`;
    }
  } catch (e) { if (info) info.textContent = "DraftKings contests unavailable."; }
}
function renderDfsContestOptions() {
  const csel = $("dfsDkContest");
  if (!csel) return;
  const maxFee = parseFloat(($("dfsDkFee") || {}).value) || 0;
  const keep = csel.value;
  const rows = _dfsDkContests.filter((c) => !maxFee || (c.entry_fee || 0) <= maxFee);
  csel.innerHTML = `<option value="">- pick a contest (${rows.length}) -</option>` + rows.map((c) =>
    `<option value="${c.id}">${escapeHtml(c.name || "")} · $${c.entry_fee} · ${(c.entries || 0).toLocaleString()} max</option>`).join("");
  if (keep && rows.some((c) => String(c.id) === String(keep))) csel.value = keep;
}
async function applyDfsContest(id) {
  const info = $("dfsDkInfo"), sp = $("dfsSport").value, dg = ($("dfsDkSlate") || {}).value;
  if (!id) { _dfsDkPay = null; if (info) info.textContent = ""; return; }
  if (_dfsDkBusy) return;
  _dfsDkBusy = true;
  if (info) info.textContent = "Reading the contest from DraftKings…";
  try {
    const c = await (await fetch(`/api/dfs/contest?id=${encodeURIComponent(id)}`)).json();
    if (c.error) { if (info) info.textContent = c.error; return; }
    _dfsDkPay = (c.payouts && c.payouts.length) ? c.payouts : null;
    const set = (elid, v) => { const el = $(elid); if (el && v != null) el.value = v; };
    set("dfsEntries", c.max_entries || 0);
    set("dfsEntry", c.entry_fee || 1);
    if (typeof vigilBudgetPaint === "function") vigilBudgetPaint();     // the sheet's budget note reads the new fee
    set("dfsFirst", c.first_prize || 0);
    set("dfsPool", c.prize_pool || 0);
    set("dfsContest", c.kind || "gpp");
    const showdown = !!(_dfsDkShape && _dfsDkShape.showdown);
    if ($("dfsMode")) $("dfsMode").value = showdown ? "showdown" : "classic";
    if ($("dfsNflMode")) $("dfsNflMode").value = showdown ? "showdown" : "classic";
    // The slate's pool goes into the box, so the run you make is the one you see.
    let poolNote = "";
    try {
      const s = await (await fetch(`/api/dfs/slate?sport=${encodeURIComponent(sp)}&dg=${encodeURIComponent(dg)}`)).json();
      if (s.csv) {
        $("dfsCsv").value = s.csv;
        if (typeof dfsPickLoadSheet === "function") dfsPickLoadSheet();   // the picker shows this slate's pool
        poolNote = ` · ${s.n_players} in the pool${s.n_dropped ? ` (${s.n_dropped} scratched)` : ""}`;
        if ($("dfsFileName")) $("dfsFileName").textContent = `DraftKings slate ${dg}: ${s.n_players} players loaded`;
      } else { poolNote = " · pool not loaded (paste the CSV)"; }
    } catch (e) { poolNote = " · pool not loaded (paste the CSV)"; }
    _dfsDkRemember(dg, id);
    // the coach applies its objective + sample for this contest and sport
    if (typeof dfsRecommend === "function") dfsRecommend(true);
    if (info) info.innerHTML = `🏆 <b>${escapeHtml(c.name || "")}</b> · ${(c.entered || 0).toLocaleString()}/${(c.max_entries || 0).toLocaleString()} entered · $${c.entry_fee} entry · $${(c.prize_pool || 0).toLocaleString()} pool · $${(c.first_prize || 0).toLocaleString()} to 1st · ${(c.places_paid || 0).toLocaleString()} paid · ${c.kind === "double_up" ? "double-up" : "GPP"} · ${showdown ? "Showdown" : "Classic"}${poolNote}${c.starts ? ` · locks ${_dfsDkWhenUtc(c.starts)}` : ""}`;
  } catch (e) {
    if (info) info.textContent = "Could not read that contest from DraftKings.";
  } finally { _dfsDkBusy = false; }
}
// ---- The tournament board (dfs_tourney) -------------------------------------
// Showdown: every legal lineup for the slate, scored in every one of 60,000
// simulated games against a modelled field. Classic: the exact best lineup of
// 20,000 simulated Sundays plus rule-abiding candidates, against a 300,000-
// lineup sample of the public, for every seven-figure contest on the slate.
// The owner's PC builds it (numpy, gigabytes, the better part of an hour)
// and uploads it as a board; the server only serves it. On its own the PC
// builds the Sunday main slate (Saturday night and after Sunday's inactives,
// pc_worker._CL_WEEK_WINDOWS) and the Thursday / Sunday / Monday night
// showdowns; Build on the PC (a dropdown of slates by name) queues any slate,
// every board says who asked for it (requested_by: "PC request" or
// "Schedule"), and "boards on file" keeps a finished board reachable after
// DraftKings drops the slate at lock.
let _dfsTourneyDg = null, _dfsTourneyData = null, _dfsTourneyK = "5", _dfsTourneyAll = false;
let _dfsTourneyBusy = false, _dfsTourneyCid = null, _dfsTourneyList = "top_top1";
function _dfsTourneyBoxes() {
  const box = $("dfsTourney");
  if (!box) return null;
  if (!$("dfsTourneyMain")) box.innerHTML = `<div id="dfsTourneyBuild"></div><div id="dfsTourneyMain"></div><div id="dfsTourneyFiles"></div>`;
  return { build: $("dfsTourneyBuild"), main: $("dfsTourneyMain"), files: $("dfsTourneyFiles") };
}
// Game-day weather (NFL): the recorder's logged kickoff forecasts. Shown for
// information; a held-out test found no weather adjustment that beat
// Sleeper's own lines, so no number on the tab reads them.
async function loadNflWeather() {
  const box = $("dfsWeather");
  if (!box) return;
  if ((($("dfsSport") || {}).value || "") !== "nfl") { box.innerHTML = ""; return; }
  try {
    const d = await (await fetch("/api/nfl/weather")).json();
    const games = d.games || [];
    if (!games.length) { box.innerHTML = ""; return; }
    const mt = (t) => t ? new Date(t * 1000).toLocaleString("en-US", { weekday: "short", hour: "numeric", minute: "2-digit", timeZone: "America/Denver" }) + " MT" : "";
    const rows = games.map((g) => {
      const w = g.wx || {};
      let cond;
      if (!g.wx) cond = `<span style="color:var(--faint)">stadium not in the table</span>`;
      else if (w.roof === "dome") cond = "roof (no weather on the field)";
      else if (w.roof === "retractable") cond = "retractable roof (closed in bad weather)";
      else cond = `${w.wind_mph ?? "?"} mph${w.wind_dir ? " " + escapeHtml(w.wind_dir) : ""} · ${w.temp_f ?? "?"}°F · ${w.precip_pct ?? 0}% precip${w.summary ? " · " + escapeHtml(w.summary) : ""}`;
      const fl = (g.flags || []).length ? ` <b style="color:#e0a656">⚑ ${escapeHtml(g.flags.join(", "))}</b>` : "";
      return `<tr><td>${escapeHtml(g.label || "")}</td><td>${mt(g.kickoff)}</td><td>${cond}${fl}</td><td style="color:var(--faint)">${escapeHtml(w.source || "")} ${agoStr(Math.max(0, Date.now() / 1000 - (g.ts || 0)))}</td></tr>`;
    }).join("");
    box.innerHTML = `<details class="matchup-card" style="margin-top:10px"><summary class="small">🌬️ Game-day weather · week ${escapeHtml(String(d.week || ""))} kickoff forecasts</summary>
      <p class="sub" style="margin:4px 0;font-size:0.78rem">${escapeHtml(d.note || "")} ⚑ marks what the test looked for: wind over 10 mph, a 50%+ chance of rain or snow, under 40°F. A forecast stops updating five minutes before kickoff.</p>
      <div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">game</th><th style="text-align:left">kickoff</th><th style="text-align:left">forecast</th><th style="text-align:left">as of</th></tr></thead><tbody>${rows}</tbody></table></div></details>`;
  } catch (e) {
    box.innerHTML = "";
  }
}
// The real fields: the owner's DraftKings standings exports, summarized on
// the PC (dk_standings) -- what the public actually played, beside the
// numbers the tournament board's field model assumes.
async function loadDfsFields() {
  const box = $("dfsFields");
  if (!box) return;
  if ((($("dfsSport") || {}).value || "") !== "nfl") { box.innerHTML = ""; return; }
  let d;
  try { d = await (await fetch("/api/dfs/fields")).json(); } catch (e) { box.innerHTML = ""; return; }
  const rows = d.contests || [];
  // a score as the export has it, to the hundredth (the summaries carry float32 tails: 179.45999 is 179.46)
  const pts = (x) => (x == null || !isFinite(x) ? "-" : String(Math.round(Number(x) * 100) / 100));
  const how = `Download a contest's standings from DraftKings once it locks (the contest page's export) and drop the .zip into <b>pc-standings/</b> beside Vigil on the PC; it is read once and shows here.`;
  const list = rows.length ? `<div class="scroller" style="overflow-x:auto"><table class="small fld-tbl" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">contest</th><th>entries</th><th>1st</th><th>cash line</th></tr></thead><tbody>${rows.map((r) => `<tr><td><a href="#" onclick="loadDfsField(${r.contest_id});return false">${escapeHtml(r.name || String(r.contest_id))}</a> <span style="color:var(--faint)">${escapeHtml(r.kind || "")}</span></td><td style="text-align:right">${(r.entries || 0).toLocaleString()}</td><td style="text-align:right">${pts(r.first)}</td><td style="text-align:right">${pts(r.cash_line)}</td></tr>`).join("")}</tbody></table></div>` : `<div>No exports yet.</div>`;
  box.innerHTML = `<details class="matchup-card" style="margin-top:10px"><summary class="small">🧾 Real fields · ${rows.length} DraftKings standings export${rows.length === 1 ? "" : "s"}</summary>
    <p class="sub" style="margin:4px 0;font-size:0.78rem">${how} Read under the field model's own definitions; nothing here changes a board (a refit of the model's constants has its own rule, research/field_refit.py).</p>${list}<div id="dfsFieldOne"></div></details>`;
}
async function loadDfsField(cid) {
  const box = $("dfsFieldOne");
  if (!box) return;
  box.innerHTML = "loading…";
  let d;
  try { d = await (await fetch(`/api/dfs/fields?cid=${encodeURIComponent(cid)}`)).json(); } catch (e) { box.textContent = "unavailable"; return; }
  const s = d.summary;
  if (!s) { box.textContent = d.why || "no summary"; return; }
  const p = s.points || {}, sh = s.shape || {}, m = s.model || {}, du = s.duplicates || {};
  const pc = (x) => (x == null ? "-" : `${x}%`);
  const pts = (x) => (x == null || !isFinite(x) ? "-" : String(Math.round(Number(x) * 100) / 100));   // float32 tails off
  let shape = "";
  if (s.kind === "classic" && sh.stack_pct) {
    const md = (m.stack_dist || []).map((x) => Math.round(x * 1000) / 10);
    shape = `<table class="small" style="border-collapse:collapse;margin-top:6px"><thead><tr><th style="text-align:left"></th><th>real</th><th>model</th></tr></thead><tbody>
      <tr><td>QB stacks (0 / 1 / 2 / 3+ WR-TE)</td><td>${sh.stack_pct.join(" / ")}%</td><td>${md.join(" / ")}%</td></tr>
      <tr><td>bring-back (WR/TE from the QB's opponent)</td><td>${pc(sh.bring_back_pct)}</td><td>${pc(Math.round((m.bring_back || 0) * 1000) / 10)}</td></tr>
      <tr><td>defense against its own QB</td><td>${pc(sh.dst_vs_own_qb_pct)}</td><td>${pc(Math.round((m.dst_vs_own_qb || 0) * 1000) / 10)}</td></tr>
      <tr><td>salary spent (mean)</td><td>$${Math.round(sh.salary_mean || 0).toLocaleString()}</td><td>$${Math.round(m.salary_used || 0).toLocaleString()}</td></tr>
      <tr><td>most-owned player</td><td>${pc((s.ownership || [{}])[0].pct)}</td><td>${pc(Math.round((m.max_own || 0) * 1000) / 10)}</td></tr>
      <tr><td>two random entries identical</td><td>${du.distinct_pair_collision != null ? du.distinct_pair_collision.toExponential(1) : "-"}</td><td>${m.collision != null ? Number(m.collision).toExponential(1) : "-"}</td></tr></tbody></table>`;
  } else if (sh.team_split_pct) {
    shape = `<div style="margin-top:6px">team splits: ${Object.entries(sh.team_split_pct).map(([k, v]) => `${escapeHtml(k)} ${v}%`).join(" · ")}</div>`;
  }
  const own = (s.ownership || []).slice(0, 20).map((o) => `<tr><td>${escapeHtml(o.name)}</td><td>${escapeHtml(o.pos || "")} ${escapeHtml(o.team || "")}</td><td style="text-align:right">${o.salary ? "$" + o.salary.toLocaleString() : ""}</td><td style="text-align:right"><b>${o.pct}%</b>${o.cpt_pct != null ? ` <span style="color:var(--muted)">(CPT ${o.cpt_pct}%)</span>` : ""}</td><td style="text-align:right">${o.fpts ?? ""}</td></tr>`).join("");
  box.innerHTML = `<div class="small" style="margin-top:8px"><b>${escapeHtml(((s.contest || {}).name) || String(s.contest_id))}</b> · ${(s.entries || 0).toLocaleString()} entries · 1st <b>${pts(p.first)}</b> · top 1% ${pts(p.top_1pct)} · cash line ${pts(p.cash_line)} · median ${pts(p.median)} · ${du.distinct_lineups != null ? du.distinct_lineups.toLocaleString() : "-"} distinct lineups (most copied: ${du.max_copies ?? "-"}) · ${s.max_entry_users_pct}% of entries from 150-max players</div>${shape}
    <div class="scroller" style="overflow-x:auto;margin-top:6px"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">most owned</th><th></th><th>salary</th><th>owned</th><th>DK pts</th></tr></thead><tbody>${own}</tbody></table></div>${typeof dfsPostgameHtml === "function" ? dfsPostgameHtml(d.postgame) : ""}`;
}
let _dfsTourneyPicked = false;   // the player picker's board of the slate (?pick=1)
async function loadDfsTourney(dg, force, picked) {
  const bx = _dfsTourneyBoxes();
  if (!bx) return;
  const sp = ($("dfsSport") || {}).value;
  loadNflWeather();
  loadDfsFields();
  if (typeof loadDfsLearn === "function") loadDfsLearn();
  if (typeof nflBrMount === "function") nflBrMount();   // the Battle Royale draft board (static/nflbr.js), NFL only
  renderDfsTourneyBuild();
  if (typeof dfsPickLoadSheet === "function") dfsPickLoadSheet();
  _dfsTourneyPicked = !!picked;
  if (sp !== "nfl") { bx.main.innerHTML = ""; bx.files.innerHTML = ""; _dfsTourneyDg = null; _dfsTourneyData = null; return; }
  loadDfsTourneyList();
  if (!dg) { bx.main.innerHTML = ""; _dfsTourneyDg = null; _dfsTourneyData = null; return; }
  _dfsTourneyDg = String(dg);
  bx.main.innerHTML = `<div class="small" style="color:var(--muted);margin-top:6px">🏟️ tournament: looking for the PC's build…</div>`;
  try {
    const d = await (await fetch(`/api/dfs/tourney?sport=nfl&dg=${encodeURIComponent(dg)}${_dfsTourneyPicked ? "&pick=1" : ""}`)).json();
    if (String(_dfsTourneyDg) !== String(dg)) return;     // the user moved to another slate
    _dfsTourneyData = d;
    _dfsTourneyCid = null;
    renderDfsTourney(d);
  } catch (e) {
    bx.main.innerHTML = `<div class="small" style="color:var(--muted);margin-top:6px">🏟️ tournament board unavailable.</div>`;
  }
}
// A board stays on the "boards on file" line until its games are over (ends_ts: the contest's start + 4 h for
// a showdown, + 8 h for a classic slate, app._TOURNEY_DONE_S), then moves into the Past boards folder -- the
// owner (2026-11-06): "update the boards on file to disappear after the game ... put them in a tabbed folder
// like the game day weather or real fields". A board whose start did not parse stays on the line.
function _dfsBoardDone(r, now) { return Number(r.ends_ts) > 0 && now >= Number(r.ends_ts); }
async function loadDfsTourneyList() {
  const bx = _dfsTourneyBoxes();
  if (!bx) return;
  try {
    const d = await (await fetch(`/api/dfs/tourney/list?sport=nfl`)).json();
    const rows = d.boards || [];
    const pend = d.pending || [];
    if (!rows.length && !pend.length) { bx.files.innerHTML = ""; return; }
    const now = Date.now() / 1000;
    const link = (r) => `<a href="#" onclick="loadDfsTourney(${Number(r.dg)}, true, ${r.pick ? "true" : "false"});return false" style="margin-right:10px" title="${escapeHtml(r.contest || "")}">${escapeHtml(r.label || (r.teams || []).join(" vs ") || String(r.dg))}</a><span class="small" style="color:var(--faint);margin-right:12px">${agoStr(r.age_s)}</span>`;
    const cur = rows.filter((r) => !_dfsBoardDone(r, now)), past = rows.filter((r) => _dfsBoardDone(r, now));
    const q = pend.length ? `<span class="small" style="color:var(--muted)"> · queued for the PC: ${pend.map((p) => `${escapeHtml(p.label || String(p.dg))}${p.attempt ? ` <span style="color:#e0a656">(⚠ not built: ${escapeHtml(p.attempt.why || "no reason given")})</span>` : ""} <a href="#" onclick="dfsTourneyCancel(${Number(p.dg)});return false" title="take this request back (a build the PC has started still finishes)">✕</a>`).join(", ")}</span>` : "";
    // the folder keeps its open state across a refresh of the list
    const wasOpen = !!($("dfsPastBoards") || {}).open;
    const line = cur.length || q
      ? `<div class="small" style="margin-top:6px;color:var(--muted)">🗂 boards on file: ${cur.length ? cur.map(link).join("") : "none before kickoff"}${q}</div>` : "";
    const folder = past.length
      ? `<details id="dfsPastBoards" class="matchup-card" style="margin-top:10px"${wasOpen ? " open" : ""}><summary class="small">🗂️ Past boards · ${past.length} finished slate${past.length === 1 ? "" : "s"}</summary>
        <div class="small" style="margin-top:6px">${past.map(link).join("")}</div>
        <div class="small" style="margin-top:4px;color:var(--faint)">A board moves here once its games are over: a showdown 4 hours after kickoff, a classic slate 8 hours after its first game.</div></details>` : "";
    bx.files.innerHTML = line + folder;
  } catch (e) { bx.files.innerHTML = ""; }
}
// Build on the PC: a dropdown of every NFL slate by NAME, nothing picked
// until the owner picks. The button used to build whichever slate the
// contest picker showed, and that defaulted to the earliest start -- the
// 14-game Thu-Mon classic, not NE @ CHI (2026-10-22). A classic slate with no
// $1M+ contest is listed but cannot be picked: the PC builds classic boards
// only for those, and such a request sat in the queue answering "nothing to
// build" (the server refuses it too).
function renderDfsTourneyBuild(msg) {
  const bx = _dfsTourneyBoxes();
  if (!bx || !bx.build) return;
  const nfl = _dfsDkSlates.filter((x) => x.sport === "nfl");
  if ((($("dfsSport") || {}).value || "") !== "nfl" || !nfl.length) { bx.build.innerHTML = ""; return; }
  const keep = (($("dfsTourneyPickBuild") || {}).value) || "";
  // Three groups, the owner's ask (2026-10-22): the slates the PC builds on
  // its own first (the primetime showdowns in start order, then the Sunday
  // main slate named by its Millionaire -- /api/dfs/slates "auto", the PC's
  // own rules), then the rest, then the classic slates it cannot build (no
  // $1M+ contest) greyed out at the bottom.
  const off = (x) => (x.games || 1) !== 1 && x.top_pool != null && x.top_pool < 1e6;
  const shortName = (n) => String(n || "").replace(/^NFL\s+/, "").replace(/\s*\[.*$/, "");
  const opt = (x) => `<option value="${x.draft_group_id}"${off(x) ? " disabled" : ""}>${escapeHtml(_dfsSlateWhat(x))}${x.auto === "main" && x.top_name ? ` - ${escapeHtml(shortName(x.top_name))}` : ""} · ${_dfsDkWhen(x.starts)}${off(x) ? " · no $1M+ contest" : x.auto === "showdown" ? " · by itself on game day only" : ""}</option>`;
  const auto = nfl.filter((x) => x.auto).sort((a, b) => (a.auto === "main") - (b.auto === "main"));
  const rest = nfl.filter((x) => !x.auto && !off(x)), none = nfl.filter((x) => !x.auto && off(x));
  const group = (label, xs) => xs.length ? `<optgroup label="${label}">${xs.map(opt).join("")}</optgroup>` : "";
  const opts = group("Built automatically by the PC", auto) + group("Other slates", rest)
    + group("No $1M+ contest - the PC does not build these", none);
  bx.build.innerHTML = `<div class="small" style="margin-top:6px">🛠 Build on the PC: <select id="dfsTourneyPickBuild" style="width:auto;padding:2px 4px"><option value="">- pick a slate -</option>${opts}</select> <button class="track-mini" type="button" onclick="dfsTourneyRequest()" title="Queue exactly the slate picked for the PC's next cycle. It builds requests before anything else: a showdown takes about 20 minutes, a classic slate about an hour.">Build</button>${msg ? ` <span style="color:var(--muted)">${escapeHtml(msg)}</span>` : ""}</div>${typeof vigilBudgetSpot === "function" ? vigilBudgetSpot(null, null, "pc") : ""}<div id="dfsPickPc"></div>`;
  if (keep && nfl.some((x) => String(x.draft_group_id) === keep)) $("dfsTourneyPickBuild").value = keep;
  // the picker for that slate (its pool stays in memory across redraws)
  if (typeof dfsPickLoad === "function" && keep && nfl.some((x) => String(x.draft_group_id) === keep)) dfsPickLoad("pc", keep);
}
async function dfsTourneyRequest() {
  const dg = (($("dfsTourneyPickBuild") || {}).value) || "";
  if (!dg) { renderDfsTourneyBuild("pick the slate to build first"); return; }
  if (_dfsTourneyBusy) return;
  const sl = _dfsSlateOf(dg);
  const showdown = !!sl && (sl.games || 1) === 1;
  _dfsTourneyBusy = true;
  try {
    // the picker's pool for this slate (and its saved picks) first: pressed while it loaded, the Build went out
    // plain and replaced a queued picked one (round-3 review)
    // ... but never for good, and never in silence: a pool that did not answer left the press waiting with nothing on
    // the page, and every press after it ignored. Past 20 s it goes without the pool, unless picks are saved for it
    renderDfsTourneyBuild(`sending ${_dfsSlateWhat(sl)} to the PC's queue...`);
    if (typeof dfsPickReady === "function") {
      const slow = await Promise.race([Promise.resolve(dfsPickReady(dg)).then(() => false),
                                       new Promise((ok) => setTimeout(() => ok(true), 20000))]);
      let picks = false;
      try { picks = !!localStorage.getItem(`vigil.pick.dg.${dg}`); } catch (e) { /* storage blocked: no saved picks */ }
      if (slow && picks) {
        renderDfsTourneyBuild("NOT sent: DraftKings' player list has not loaded, so your picks could not go with it. Press Build again, or reload the page if it keeps saying this.");
        return;
      }
    }
    const r = await (await fetch("/api/dfs/tourney/request", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sport: "nfl", dg: Number(dg), kind: showdown ? "showdown" : "classic",
                             label: `${_dfsSlateWhat(sl)} · ${_dfsDkWhen((sl || {}).starts)}`,
                             pick: typeof dfsPickPayload === "function" ? dfsPickPayload("pc", dg) : null }),
    })).json();
    if (r.queued && _dfsTourneyData && String(_dfsTourneyDg) === String(dg) && !!r.pick === _dfsTourneyPicked) { _dfsTourneyData.queued_ts = r.ts; delete _dfsTourneyData.queued_attempt; renderDfsTourney(_dfsTourneyData); }
    renderDfsTourneyBuild(r.queued ? `queued: ${_dfsSlateWhat(sl)}${r.pick ? ` with your picks (${r.checked})` : ""}${r.replaced ? "; it replaces the build queued for this slate" : ""}` : (r.error || "could not queue it"));
    loadDfsTourneyList();
  } catch (e) { renderDfsTourneyBuild("could not reach the server"); }
  finally { _dfsTourneyBusy = false; }
}
async function dfsTourneyCancel(dg) {
  try {
    await fetch("/api/dfs/tourney/request", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sport: "nfl", dg, cancel: true }),
    });
    if (_dfsTourneyData && String(_dfsTourneyDg) === String(dg)) { delete _dfsTourneyData.queued_ts; delete _dfsTourneyData.queued_attempt; renderDfsTourney(_dfsTourneyData); }
    loadDfsTourneyList();
  } catch (e) { /* the next load shows the queue as it stands */ }
}
function dfsTourneyPick(k) { _dfsTourneyK = String(k); if (_dfsTourneyData) renderDfsTourney(_dfsTourneyData); }
function dfsTourneyAll() { _dfsTourneyAll = !_dfsTourneyAll; if (_dfsTourneyData) renderDfsTourney(_dfsTourneyData); }
function dfsTourneyContest(cid) { _dfsTourneyCid = String(cid); if (_dfsTourneyData) renderDfsTourney(_dfsTourneyData); }
function dfsTourneyListPick(name) { _dfsTourneyList = name; if (_dfsTourneyData) renderDfsTourney(_dfsTourneyData); }
function _dfsTourneyRows(d) {
  // {portfolio: [rows], p_any: [per prefix], lists: {name: rows}, contest}
  if (d.kind === "classic") {
    const rs = (d.results || {})[_dfsTourneyCid] || {};
    const pf = rs.portfolio || {};
    return { portfolio: pf.entries || [], p_any: pf.p_any_top1_pct || [], chalk: rs.chalk, contest: rs.contest || {}, probes: rs.probes || [],
      hasMoney: Array.isArray(rs.top_money), moneyPlaces: rs.money_places,
      lists: { top_top1: rs.top_top1 || [], top_top01: rs.top_top01 || [], top_ev: rs.top_ev || [], top_win: rs.top_win || [], top_money: rs.top_money || [] } };
  }
  const ports = d.portfolio || {};
  const big = ports["20"] || ports["10"] || ports["5"] || { entries: [] };
  const p_any = Object.keys(ports).map((k) => [+k, ports[k].p_any_top1_pct]);
  return { portfolio: big.entries || [], p_any_sizes: p_any, chalk: (d.field_model || {}).chalk, contest: d.contest || {},
    hasMoney: Array.isArray(d.top_money), moneyPlaces: d.money_places,
    lists: { top_top1: d.top_top1 || [], top_ev: d.top_ev || [], top_win: d.top_win || [], top_money: d.top_money || [] } };
}
// The owner, 2026-12-19: the board's whole player table as a CSV to hand on (the NBA DFS page has the same button).
// Every player on the board (not the first 14), the board's own figures; nothing fetched or computed anew.
function dfsTourneyCsv() {
  const d = _dfsTourneyData;
  const players = (d && d.players) || [];
  if (!players.length) return;
  const cell = (v) => { const t = v == null ? "" : String(v); return /[",\n\r]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
  const sd = d.kind !== "classic";
  const head = ["name", "pos", "team", "opp", "salary", "proj"].concat(sd
    ? ["field_cpt_pct", "field_flex_pct", "opt_cpt_pct", "opt_flex_pct"] : ["field_pct", "opt_pct"], ["field_only"]);
  const lines = [head.join(",")].concat(players.map((p) => [p.name, p.depth || p.pos || "", p.team || "", p.opp || "",
    p.salary, p.proj].concat(sd ? [p.field_cpt_pct, p.field_flex_pct, p.opt_cpt_pct, p.opt_flex_pct] : [p.field_pct, p.opt_pct],
    [p.field_only ? "yes" : ""]).map(cell).join(",")));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/csv" }));
  a.download = `Vigil_NFL_${sd ? "showdown" : "classic"}_${d.draft_group_id || "board"}_projections.csv`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
function dfsTourneyCopy(list, i) {
  const d = _dfsTourneyData;
  const rr = _dfsTourneyRows(d);
  const rows = list === "portfolio" ? rr.portfolio : (rr.lists[list] || []);
  const r = rows[i];
  if (!r) return;
  const txt = r.captain ? `CPT ${r.captain}; ${r.flex.join("; ")}` : (r.lineup || []).map((p) => `${p.slot} ${p.name}`).join("; ");
  try { navigator.clipboard.writeText(txt); } catch (e) { /* no clipboard: the row is on screen */ }
}
// What the weekly lines' own adjustments DID on this build (nfl_dfs_sim
// .week_stamp, the payload's `inputs`): the recent-usage update -- who has
// actually been getting targets and carries -- and the WR/RB matchup hook.
// Every board used to stamp the RULE ("usage shares") whether or not it ran;
// a build on Sleeper's bare lines now says so. Boards before 2026-10-29 carry
// no `inputs` and say nothing.
function _nflInputsHtml(inp) {
  if (!inp || !inp.usage) return "";
  const u = inp.usage, m = inp.matchup || {};
  const uTxt = u.applied
    ? `recent usage applied (${nf(u.players_moved || 0)} player lines moved, ${u.mean_abs_ppr_shift} pts on average)`
    : (u.applied === false ? `<b style="color:#e0a656">⚠ recent usage not applied: ${escapeHtml(u.reason || "")}</b>` : escapeHtml(u.reason || ""));
  const mTxt = m.applied
    ? `WR/RB matchup terms applied (${nf(m.players_moved || 0)} players moved)`
    : (m.reason ? `WR/RB matchup terms at weight 0 (${escapeHtml(m.reason)})` : "");
  return `<div class="small" style="color:var(--muted);margin-top:4px">Projections: Sleeper's weekly lines · ${uTxt}${mTxt ? ` · ${mTxt}` : ""}</div>`;
}
// "Build requested by": the owner's Build on the PC, or the PC's own rules
// with the reason (pc_worker._requested_by). A board built before 2026-10-22
// carries neither and says nothing.
// The DraftKings players the board left out of our lineups, each with the board's own reason (`excluded`: "no
// projection this week" from dfs_tourney itself; a depth rank past the keep, an injury tag or a roster lookup from
// nfl_dfs._apply_depth), the field-only men, and the players DraftKings itself lists as unavailable. An outside
// review of KC @ LAR (2026-12-03) asked why Xavier Smith was field-only and Max Klare absent: the board knew (WR4 /
// TE3 by depth chart) but the card named only the field extras. The board KEEPS at most 40 rows (showdown) / 60
// (classic), the unprojected first: 12 of 14 stored classic boards held 60 unprojected rows and none of their
// depth-gated men, so a full list says it is the first N and the field-only men it lost are named apart.
function _dfsTourneyLeftOut(d) {
  const ex = (d && d.excluded) || [];
  const slate = (d && d.slate) || {};
  const cap = d && d.kind === "classic" ? 60 : 40;
  const capEx = ex.length >= cap;
  const named = new Set(ex.map((e) => e.name));
  const lost = (slate.field_only || []).filter((n) => !named.has(n));
  // DraftKings' own unavailable statuses (dk.slate's `dropped`: Out, IR, suspended, ...; the first 40 names)
  const dr = slate.dropped || [];
  if (!ex.length && !dr.length && !lost.length) return "";
  const capped = capEx || dr.length >= 40;
  const drHtml = dr.length ? `<div style="margin-top:2px">DraftKings lists ${dr.length >= 40 ? "these (the board keeps the first 40)" : `these ${dr.length}`} as Out, IR, suspended or the like, which Vigil treats as unavailable, so none of our lineups holds them: ${dr.map(escapeHtml).join(", ")}.</div>` : "";
  const lostHtml = lost.length ? `<div style="margin-top:2px">Kept off our lineups by the depth or roster gate, the field still playing them (this board did not keep their reason lines): ${lost.map(escapeHtml).join(", ")}.</div>` : "";
  const rows = ex.map((e) => `<li>${escapeHtml(e.name || "")} <span style="color:var(--muted)">${escapeHtml(e.pos || "")}${e.team ? " · " + escapeHtml(e.team) : ""}</span>: ${escapeHtml(e.why || "no reason recorded")}${e.field ? " <i>(the field still plays him)</i>" : ""}</li>`).join("");
  const capHtml = capEx ? `<div style="margin-top:2px">The board keeps at most ${cap} of these reason lines, players without a projection first, so this list may be cut short.</div>` : "";
  const n = ex.length + dr.length + lost.length;
  const head = capped ? `at least ${n} on DraftKings' list (the board keeps only the first ${capEx ? cap : 40} of a list)` : `${n} on DraftKings' list, each with its reason`;
  return `<details class="small" style="margin-top:2px;color:var(--muted)"><summary>🪑 Not in our lineups: ${head}</summary>${rows ? `<ul style="margin:4px 0 0 16px;padding:0">${rows}</ul>` : ""}${capHtml}${lostHtml}${drHtml}<div style="margin-top:2px">A depth-gated player the field plays can be admitted for your own build with the player picker's 🧪 eligibility modes; the default (conservative) is changed only by its registered test.</div></details>`;
}

function _dfsTourneyBy(d) {
  const rb = d.requested_by;
  if (!rb || !rb.by) return "";
  return ` · Build requested by: <b>${escapeHtml(rb.by)}</b>${rb.by === "Schedule" && rb.why ? ` (${escapeHtml(rb.why)})` : ""}`;
}
// A request the PC tried and could not build carries its report
// (queued_attempt: when, and why); it used to read "queued" and nothing more
// for days (week 8's main slate, queued 2026-10-24).
function _dfsTourneyQueued(d) {
  if (!d.queued_ts) return "";
  const hm = (ts) => new Date(ts * 1000).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  const a = d.queued_attempt;
  // a picked Build the picker refused is tried again every six hours (sooner near lock), or at once on a new
  // press (pc_worker._PICK_RETRY_S): retried every cycle it repeated most of a classic build ahead of the schedule
  const again = d.picked && /^player picker:/.test(a && a.why || "")
    ? "it tries your picks again every six hours (sooner as lock nears), or at once when you press Build again, until the slate locks or you cancel"
    : "it tries again every cycle until it builds, you cancel, or the slate locks";
  const tried = a && a.ts ? ` · <b style="color:#e0a656">⚠ the PC tried at ${hm(a.ts)} and could not build it: ${escapeHtml(a.why || "no reason given")}</b> - ${again}` : "";
  return `<span class="small" style="color:var(--muted)"> · ⏳ queued ${hm(d.queued_ts)}: the PC picks it up within 10 minutes; a showdown build takes about 20, a classic slate about an hour${tried} · <a href="#" onclick="dfsTourneyCancel(${Number(_dfsTourneyDg)});return false">cancel</a></span>`;
}
// The PC's latest failed try at this slate that no queued request carries:
// its own schedule's (the Saturday-night Millionaire) or an earlier Build's,
// newer than the board on show. A scheduled build that failed used to leave
// nothing on the tab at all (last_attempt, 2026-10-28).
function _dfsTourneyTried(d) {
  const a = d.last_attempt;
  if (!a || !a.ts) return "";
  const t = new Date(a.ts * 1000).toLocaleString("en-US", { weekday: "short", hour: "numeric", minute: "2-digit" });
  const who = a.scheduled ? "the PC's scheduled build" : "the PC's try at an earlier Build";
  return `<div class="small" style="margin-top:4px"><b style="color:#e0a656">⚠ ${who} at ${t} did not build it: ${escapeHtml(a.why || "no reason given")}</b>${d.status === "ok" ? " - this is the board built before it" : ""}</div>`;
}
// The eligibility modes (dfs_eligibility, research/reports/dfs_eligibility.md): only an experimental-mode board
// carries `elig` / `elig_flags` on a player and `eligibility` on the board; a conservative board shows nothing new.
// Flags are information -- returning from an absence, a workload the history cannot vouch for -- never a number.
// How much simulation stands behind a rare figure (dfs_tourney.rare_counts), two things labelled apart: the COUNT of
// worlds in which the lineup scored best, and the duplication-adjusted outright first place (the board's win%),
// whose worlds' worth is a sum of probabilities, not a count. The exact 95% upper bound where either is 0.
function dfsRareTag(r, kind) {
  const c = r && r.rare;
  if (!c) return "";
  const nf = (x) => Number(x || 0).toLocaleString();
  const line = (t, tip) => `<div class="small" style="color:var(--muted);white-space:nowrap" title="${escapeHtml(tip || "")}">${t}</div>`;
  if (kind === "top01") {
    const t = c.top01;
    if (!t) return "";
    return line(t.cp95_upper_pct != null ? `~0 of ${nf(t.of_worlds)} worlds; under ${escapeHtml(String(t.cp95_upper_pct))}% (95%)`
      : `${escapeHtml(String(t.worlds_worth))} worlds' worth of ${nf(t.of_worlds)}`, "a mean of per-world probabilities");
  }
  const w = c.win, b = c.best;
  let out = "";
  if (w) {
    const ties = w.with_ties_worlds_worth != null && w.with_ties_worlds_worth !== w.worlds_worth ? `, ${escapeHtml(String(w.with_ties_worlds_worth))} with ties` : "";
    out += line(`outright, dup-adjusted: ${w.cp95_upper_pct != null ? `~0 of ${nf(w.of_worlds)} worlds, under ${escapeHtml(String(w.cp95_upper_pct))}% (95%)` : `${escapeHtml(String(w.worlds_worth))} worlds' worth of ${nf(w.of_worlds)}${ties}`}`, w.what);
  }
  if (b) {
    out += line(`best in ${escapeHtml(String(b.count))} of ${nf(b.of_worlds)} worlds${b.cp95_upper_pct != null ? ` (under ${escapeHtml(String(b.cp95_upper_pct))}%, 95%)` : ""}`, b.what);
  }
  return out;
}
function dfsEligTag(p) {
  const fl = Array.isArray(p.elig_flags) ? p.elig_flags : [];
  let s = p.elig === "admitted" ? " · admitted by workload" : "";
  if (fl.length) {
    const uncertain = fl.some((f) => /^(returning|no game|one game|promoted)/.test(String(f)));
    s += ` · <span title="${escapeHtml(fl.join("; "))}">${uncertain ? "⚠ uncertain workload: " : ""}${escapeHtml(fl.join("; "))}</span>`;
  }
  return s;
}
function dfsEligNote(d) {
  const e = d && d.eligibility;
  if (!e || !e.mode) return "";
  const adm = (e.admitted || []).map(escapeHtml).join(", ") || "nobody";
  const out = (e.outside_field || []).length ? ` The model also passed ${(e.outside_field || []).map(escapeHtml).join(", ")}, whom the field does not play: left out, so the field stays the conservative board's.` : "";
  return `<div class="small" style="margin-top:4px">🧪 eligibility mode <b>${escapeHtml(e.mode)}</b> (experimental): beyond the depth chart, ${adm} may be in our lineups. Projections are unchanged; the field is the conservative board's.${out}${e.note ? " " + escapeHtml(e.note) : ""}</div>`;
}
// The PC's free disk and its cycle jobs failing now, from its heartbeat (handoff 10.3, 2026-12-17): a tooltip line
// beside the light, "as of" the heartbeat that carried them. The count is failures IN A ROW (a success resets it).
function pcDiagText(pc) {
  if (!pc) return "";
  const bits = [];
  if (pc.disk && pc.disk.free_gb != null) {
    const low = pc.disk.free_gb < PC_DISK_LOW_GB;
    bits.push(`disk ${pc.disk.free_gb} of ${pc.disk.total_gb} GB free${low ? " - LOW: the worlds cache and checkpoints need room" : ""}`);
  }
  if (Array.isArray(pc.failing)) {
    bits.push(pc.failing.length
      ? "failing: " + pc.failing.map((f) => `${f.job} (${f.fails} in a row)`).join(", ")
      : "nothing failing (nightly jobs and the cycle's tasks)");
  }
  if (!bits.length) return "";
  const age = pc.diag_s != null ? ` (as of ${Math.round(pc.diag_s / 60)}m ago)` : "";
  return `\n${bits.join(" · ")}${age}`;
}
// Under this much free disk the light says LOW: the worlds cache alone may hold 12 GB, checkpoints 8 GB (CLAUDE.md).
const PC_DISK_LOW_GB = 25;
function renderDfsTourney(d) {
  const bx = _dfsTourneyBoxes();
  if (!bx) return;
  const box = bx.main;
  const pc = d.pc || {};
  // What the PC is building right now, and who asked (the task note carries
  // "requested by PC request" or "requested by Schedule: <why>").
  const pcTxt = pc.state === "on" ? `PC on${pc.task ? ` · building now: ${escapeHtml(pc.task)}` : ""}`
    : pc.state === "behind" ? (pc.pull_error ? "PC on, but its update (git pull) is failing"
      : `PC on, updating after its current build${pc.task ? ` (${escapeHtml(pc.task)})` : ""}`)
    : `PC off${pc.seen_s != null ? ` (seen ${agoStr(pc.seen_s)})` : ""}`;
  const pickLink = !d.picked && d.picked_built_ts
    ? `<div class="small" style="margin-top:4px">🎯 <a href="#" onclick="loadDfsTourney(${Number(d.draft_group_id)}, true, true);return false">Your picked build of this slate</a> <span style="color:var(--muted)">(built ${agoStr(Math.max(0, Date.now() / 1000 - d.picked_built_ts))})</span></div>` : "";
  const pickBack = d.picked
    ? `<div class="small" style="margin-top:4px"><a href="#" onclick="loadDfsTourney(${Number(d.draft_group_id)}, true, false);return false">Back to the PC's own board</a></div>` : "";
  const pickHtml = (typeof dfsPickBanner === "function" ? dfsPickBanner(d) : "") + pickLink + pickBack + nflProjLine(d);
  if (d.status !== "ok") {
    box.innerHTML = `<div class="small" style="color:var(--muted);margin-top:6px">🏟️ <b>Tournament${d.picked ? " (your picks)" : ""}</b> - ${escapeHtml(d.why || "not built yet")} · ${pcTxt}${_dfsTourneyQueued(d)}</div>${_dfsTourneyTried(d)}${pickHtml}${_nflInputsHtml(d.inputs)}`;
    return;
  }
  const classic = d.kind === "classic";
  // The board says which columns are experimental (the first-place estimate
  // and what rides on it) and why; the headers and the list names carry it.
  const exp = d.experimental && Array.isArray(d.experimental.columns) ? d.experimental : null;
  const expWhy = exp ? escapeHtml(exp.why || "") : "";
  if (classic) {
    const ids = (d.contests || []).map((c) => String(c.id));
    const picked = String((($("dfsDkContest") || {}).value) || "");
    if (!_dfsTourneyCid || !ids.includes(_dfsTourneyCid)) _dfsTourneyCid = ids.includes(picked) ? picked : ids[0];
  }
  const rr = _dfsTourneyRows(d);
  const c = rr.contest, fm = d.field_model || {}, tm = d.timings || {};
  // A board built before engine 5 carries ev_dup and no outright-win column.
  // The tab has to stay readable in the half hour between the deploy and the
  // PC's rebuild, so the old keys are read where the new ones are missing.
  const evOf = (r) => ((r && r.ev != null) ? r.ev : (r || {}).ev_dup);
  const evNoTieOf = (r) => ((r && r.ev_notie != null) ? r.ev_notie : evOf(r));
  const winAnyOf = (r) => ((r && r.win_any_pct != null) ? r.win_any_pct : (r || {}).win_pct);
  const money = (v) => "$" + Math.round(v || 0).toLocaleString();
  const pct = (v, dp) => (v == null ? "-" : Number(v).toFixed(dp == null ? 1 : dp) + "%");
  const roiCls = (v) => (v >= 0 ? "ev pos" : "ev neg");
  // How claims like each column's have done on real results (static/dfslearn.js, the learning record): words in a
  // title and a history row beside the board's own figures, which are printed exactly as the board computed them.
  const calK = classic ? "classic" : "showdown";
  const ct = (claim, shown) => (typeof dfsClaimTitle === "function" ? dfsClaimTitle(calK, claim, shown) : "");
  const tag = (p) => `<span class="small" style="color:var(--faint)"> ${escapeHtml(p.depth || p.pos || "")}${p.team && classic ? "·" + escapeHtml(p.team) : ""}</span>`;
  const lineupCell = (r) => {
    if (r.captain) {
      const cap = (r.lineup || [])[0] || {};
      return `<b>${escapeHtml(r.captain)}</b> <span class="small" style="color:var(--muted)">${escapeHtml(cap.depth || r.captain_pos || "")}${r.captain_team ? " · " + escapeHtml(r.captain_team) : ""}</span> + ${(r.lineup || []).slice(1).map((p) => `${escapeHtml(p.name)}${tag(p)}`).join(", ")}`;
    }
    return (r.lineup || []).map((p) => `<span class="small" style="color:var(--muted)">${p.slot}</span> ${escapeHtml(p.name)}${tag(p)}`).join(", ");
  };
  const table = (rows, list) => rows.length ? `<div style="overflow-x:auto"><table class="small" style="border-collapse:collapse;width:100%;margin-top:4px">
    <tr style="color:var(--muted);text-align:right"><th style="text-align:left">#</th><th style="text-align:left">lineup</th><th>$</th><th>proj</th><th title="finishes in the top 1% of the field">top 1%</th>${classic ? `<th title="finishes in the top 0.1% of the field">top 0.1%</th>` : ""}${exp ? `<th title="experimental: ${expWhy}">experimental win</th>` : `<th title="share of simulated games this lineup finishes first OUTRIGHT - the field mass on its exact score is split the way DraftKings splits it">win</th>`}${list === "top_money" ? `<th title="finishes in a place that pays MORE than the entry fee - the ranking column of this list">win money</th>` : `<th title="finishes in the money">cash</th>`}${exp ? `<th title="experimental: rides on the first-place estimate; ${expWhy}. A modeled GROSS payout of one entry, before the ${money(c.entry_fee)} fee">experimental EV</th>` : `<th title="modeled expected GROSS payout of one entry, before the ${money(c.entry_fee)} fee (simulated, never real money), every tied position split equally as DraftKings splits it">EV payout</th>`}<th title="${classic ? "not estimable on a classic board: the sampled field draws identical lineups 100-400x too rarely (week 1's real pair collision 3.87e-6 against the model's 1.0e-8, research/sprint_2026_11_26/dfs), so its copies read about zero whatever the real field does" : "expected identical lineups in the field"}">copies</th><th></th></tr>
    ${typeof dfsCalRow === "function" ? dfsCalRow(calK, list) : ""}
    ${rows.map((r, i) => `<tr style="text-align:right;border-top:1px solid var(--line,#333)"><td style="text-align:left">${i + 1}</td><td style="text-align:left;white-space:normal">${lineupCell(r)}${classic && typeof nflSaveBtn === "function" ? nflSaveBtn(list, i, d.draft_group_id, r.lineup) : ""}</td><td>${nf(r.salary)}</td><td>${r.proj != null ? r.proj : "-"}</td><td title="${ct("top1", pct(r.top1_pct, 1))}"><b>${pct(r.top1_pct, 1)}</b></td>${classic ? `<td title="${ct("top01", pct(r.top01_pct, 2))}">${pct(r.top01_pct, 2)}${dfsRareTag(r, "top01")}</td>` : ""}<td title="${ct("win", pct(r.win_pct, 3))}">${pct(r.win_pct, 3)}${dfsRareTag(r, "first")}</td>${list === "top_money" ? `<td title="${ct("money", pct(r.money_pct != null ? r.money_pct : r.cash_pct, 1))}"><b>${pct(r.money_pct != null ? r.money_pct : r.cash_pct, 1)}</b></td>` : `<td title="${ct("cash", pct(r.cash_pct, 0))}">${pct(r.cash_pct, 0)}</td>`}<td class="${roiCls(r.roi_pct)}" title="ignoring ties it would be ${money(evNoTieOf(r))}; ${ct("ev", money(evOf(r)) + " (ROI " + r.roi_pct + "%)")}">${money(evOf(r))}${!classic && typeof dfsDupFlag === "function" ? dfsDupFlag(calK, r.expected_copies) : ""}</td><td>${classic ? `<span style="color:var(--muted)" title="not estimable on a classic board: see the column header">n/a</span>` : (typeof dfsCopiesCell === "function" ? dfsCopiesCell(calK, r.expected_copies) : r.expected_copies)}</td><td><a href="#" onclick="dfsTourneyCopy('${list}',${i});return false" title="copy the names">📋</a></td></tr>`).join("")}
  </table></div>` : `<div class="small" style="color:var(--muted)">none</div>`;
  // the portfolio: every prefix of the greedy cover is itself the best cover of that size
  let sizeBtns = "", portRows = [];
  if (rr.p_any_sizes) {
    const sizes = rr.p_any_sizes.map((x) => String(x[0]));
    if (!sizes.includes(_dfsTourneyK)) _dfsTourneyK = sizes[0];
    sizeBtns = rr.p_any_sizes.map(([k, p]) => `<a href="#" onclick="dfsTourneyPick('${k}');return false" style="margin-right:8px;${String(k) === _dfsTourneyK ? "font-weight:bold;text-decoration:underline" : ""}">${k} entries · ${pct(p, 0)} any top 1% (in-sample)</a>`).join("");
    portRows = (((d.portfolio || {})[_dfsTourneyK]) || {}).entries || [];
    // The coverage figure above is a SELECTION score, not a forecast: the
    // shortlist, the greedy cover and the number all read the same worlds.
    // Measured optimism against held-out worlds is +2.7% mean, +7.4% worst,
    // RELATIVE to the held-out figure (about 1.6 and 4.3 points), and two of
    // the eight cells went the other way (research/s4_crossfit). Say the unit
    // next to it: "2.7% lower" beside "62%" reads as points otherwise.
    const basis = (((d.portfolio || {})[_dfsTourneyK]) || {}).p_any_basis;
    if (basis && basis.in_sample) {
      sizeBtns += `<div class="small" style="margin-top:2px;opacity:.75">↑ in-sample: these worlds also chose the lineups. Held-out is about ${basis.measured_optimism_pct.mean}% lower on average (relative, i.e. about ${basis.measured_optimism_pct.points_mean != null ? basis.measured_optimism_pct.points_mean : "?"} points), ${basis.measured_optimism_pct.worst}% at worst; ${basis.measured_optimism_pct.cells_negative != null ? basis.measured_optimism_pct.cells_negative + " of " + basis.measured_optimism_pct.cells + " measured cells went the other way" : ""}.</div>`;
    }
  } else {
    const n = rr.portfolio.length;
    const kk = Math.min(n, Math.max(1, parseInt(_dfsTourneyK, 10) || 5));
    sizeBtns = [1, 2, 3, 5, 10, 20].filter((k) => k <= n).map((k) => `<a href="#" onclick="dfsTourneyPick('${k}');return false" style="margin-right:8px;${k === kk ? "font-weight:bold;text-decoration:underline" : ""}">${k} ${k === 1 ? "entry" : "entries"} · ${pct(rr.p_any[k - 1], 0)} any top 1% (in-sample)</a>`).join("");
    // The classic cover reads the same worlds it was chosen on, as the
    // showdown one does, but its optimism has never been measured on held-out
    // worlds (the DFS audit, 2026-11-26): say so rather than print a bare
    // coverage that reads as a forecast.
    sizeBtns += `<div class="small" style="margin-top:2px;opacity:.75">↑ in-sample: these worlds also chose the lineups; on classic boards how much that flatters the figure has not been measured (the showdown boards' measured +2.7% relative is a different geometry).</div>`;
    portRows = rr.portfolio.slice(0, kk);
  }
  const contestBtns = classic ? `<div class="small" style="margin-top:4px">${(d.contests || []).map((x) => `<a href="#" onclick="dfsTourneyContest('${x.id}');return false" style="margin-right:10px;${String(x.id) === _dfsTourneyCid ? "font-weight:bold;text-decoration:underline" : ""}">${money(x.entry_fee)} · ${escapeHtml((x.name || "").replace(/^NFL /, ""))} · ${nf(x.max_entries)} entries</a>`).join("")}</div>` : "";
  const chalk = rr.chalk;
  const chalkHtml = chalk ? `<div class="small" style="margin-top:4px">📊 the field's most popular build${classic ? "" : ` (~${chalk.expected_copies} copies${exp ? ", experimental: the field model's estimate" : ""})`}: ${lineupCell(chalk)} · top 1% ${pct(chalk.top1_pct)} · ${exp ? "experimental win" : "win"} ${pct(chalk.win_pct, 3)} · ${exp ? "experimental EV" : "EV after the split"} ${money(evOf(chalk))}${!classic && typeof dfsDupFlag === "function" ? dfsDupFlag(calK, chalk.expected_copies) : ""}</div>` : "";
  const players = d.players || [];
  const shown = _dfsTourneyAll ? players : players.slice(0, 14);
  const playersHtml = classic
    ? `<div style="overflow-x:auto"><table class="small" style="border-collapse:collapse;width:100%;margin-top:4px">
    <tr style="color:var(--muted);text-align:right"><th style="text-align:left">player</th><th>$</th><th>proj</th><th title="share of the field model's lineups that hold him">field</th><th title="share of simulated Sundays in which the best possible lineup had him">optimal</th></tr>
    ${shown.map((p) => `<tr style="text-align:right;border-top:1px solid var(--line,#333)${p.field_only ? ";color:var(--muted)" : ""}"><td style="text-align:left">${escapeHtml(p.name)} <span class="small" style="color:var(--muted)">${escapeHtml(p.depth || p.pos || "")}${p.team ? " · " + escapeHtml(p.team) : ""}${p.opp ? " v " + escapeHtml(p.opp) : ""}${p.field_only ? " · field only" : ""}${dfsEligTag(p)}</span></td><td>${nf(p.salary)}</td><td>${p.proj}</td><td>${pct(p.field_pct)}</td><td><b>${pct(p.opt_pct)}</b></td></tr>`).join("")}
  </table></div>`
    : `<div style="overflow-x:auto"><table class="small" style="border-collapse:collapse;width:100%;margin-top:4px">
    <tr style="color:var(--muted);text-align:right"><th style="text-align:left">player</th><th>$</th><th>proj</th><th title="the field model's captain share">field CPT</th><th title="the field model's flex share">field FLEX</th><th title="share of simulated games in which the best possible lineup had him at captain">optimal CPT</th><th title="share of simulated games in which the best possible lineup had him at flex">optimal FLEX</th></tr>
    ${shown.map((p) => `<tr style="text-align:right;border-top:1px solid var(--line,#333)${p.field_only ? ";color:var(--muted)" : ""}"><td style="text-align:left">${escapeHtml(p.name)} <span class="small" style="color:var(--muted)">${escapeHtml(p.depth || p.pos || "")}${p.team ? " · " + escapeHtml(p.team) : ""}${p.field_only ? " · field only" : ""}${dfsEligTag(p)}</span></td><td>${nf(p.salary)}</td><td>${p.proj}</td><td>${pct(p.field_cpt_pct)}</td><td>${pct(p.field_flex_pct)}</td><td><b>${pct(p.opt_cpt_pct)}</b></td><td><b>${pct(p.opt_flex_pct)}</b></td></tr>`).join("")}
  </table></div>`;
  const moreHtml = (players.length > 14 ? `<a href="#" class="small" onclick="dfsTourneyAll();return false">${_dfsTourneyAll ? "fewer" : `all ${players.length} players`}</a>` : "")
    + (players.length ? ` <a href="#" class="small" style="margin-left:10px" onclick="dfsTourneyCsv();return false" title="Every player on this board, its figures, as a CSV file">⬇ Export CSV</a>` : "");
  const eligHtml = dfsEligNote(d);
  const fieldOnly = ((d.slate || {}).field_only || []);
  const listNames = classic
    ? [["top_top1", "Best single entries by top 1%"], ["top_top01", "Best by top 0.1%"], ["top_ev", exp ? "Best by experimental EV" : "Best by EV after duplicates"], ["top_win", exp ? "Best by experimental first place" : "Best by first place"], ["top_money", "💵 Best chance to win money"]]
    : [["top_win", "Best single entries by win%"], ["top_top1", "Best by top 1%"], ["top_ev", "Best by EV after duplicates"], ["top_money", "💵 Best chance to win money"]];
  if (!rr.lists[_dfsTourneyList]) _dfsTourneyList = listNames[0][0];
  // The money list: P(finishing in a place that pays more than the fee).
  // A board built before engine 9 / showdown engine 6 has no such list, and
  // an empty table would read as "no lineup can make money".
  const mp = rr.moneyPlaces, nEnt = c.max_entries;
  const moneyNote = _dfsTourneyList !== "top_money" ? ""
    : !rr.hasMoney ? `<div class="small" style="color:var(--muted);margin-top:2px">This board was built before the money list existed. The PC rebuilds it on its next cycle (a classic slate about an hour, a showdown about 20 minutes), or press Rebuild.</div>`
    : `<div class="small" style="color:var(--muted);margin-top:2px">Ranked by the chance of finishing in a place that pays more than the ${money(c.entry_fee)} entry${mp ? ` - places 1 to ${nf(mp)}${nEnt ? ` of ${nf(nEnt)} (${(100 * mp / nEnt).toFixed(1)}% of the field)` : ""}` : ""}. These are the steady, high-projection builds: compare their top 1% column with the other lists - the price of cashing more often is a much smaller shot at the big prizes, and in a tournament most of the money is paid at the top. The order is the solid part. The percentages are against the board's modelled field, which is weaker than the real public (checked on week 1, the real field spent more salary and built sharper lineups), so they read high - a test build of this week's main slate showed its best lineups cashing about two times in three in a Millionaire that pays under a quarter of the field. Read them as a ranking, not as odds.</div>`;
  const listBtns = listNames.map(([k, lbl]) => `<a href="#" onclick="dfsTourneyListPick('${k}');return false" style="margin-right:10px;${k === _dfsTourneyList ? "font-weight:bold;text-decoration:underline" : ""}">${lbl}</a>`).join("");
  const head = classic
    ? `${nf(d.candidates)} candidate lineups (${nf(d.candidates_allowed)} pass the rules; ${nf(d.optimal_distinct)} are the exact best lineup of some simulated Sunday) × ${nf(d.eval_worlds || d.worlds)} simulated Sundays${d.eval_worlds ? ` (the ${nf(d.opt_worlds)} Sundays that found the candidates are held out)` : ""}, each scored against ${nf((fm.n || 0))} lineups drawn the way the public builds.`
    : `${nf(d.lineups_legal)} legal lineups (${nf(d.lineups_allowed)} pass the rules) × ${nf(d.worlds)} simulated games, every one scored against the field.`;
  // Which model made the worlds: the engine plays each game snap by snap and
  // every score on the board comes off that one box (the stamp says so too).
  const worldsTxt = d.model === "engine"
    ? ` Each simulated game is played snap by snap by the deep engine at the drive model's and its own blended level; every player's, defense's and kicker's points come off that one box score.`
    : (d.model ? ` Worlds: the ${escapeHtml(d.model)} model.` : "");
  box.innerHTML = `<div style="margin-top:10px;padding:8px 10px;border:1px solid var(--line,#333);border-radius:8px">
    <div><b>🏟️ Tournament${d.pick ? " (your picks)" : ""}</b> <span class="small" style="color:var(--muted)">${escapeHtml(c.name || "")} · ${nf(c.max_entries)} entries · ${money(c.entry_fee)} · ${money(c.first_prize)} to 1st · built ${agoStr(d.age_s || 0)}${_dfsTourneyBy(d)} · ${pcTxt}</span>${_dfsTourneyQueued(d)}</div>${_dfsTourneyTried(d)}${pickHtml}${_nflInputsHtml(d.inputs)}
    ${contestBtns}
    <div class="small" style="color:var(--muted);margin-top:2px">${head}${worldsTxt} ${escapeHtml(fm.note || "")}${fieldOnly.length ? ` Our depth and roster gates keep us off ${fieldOnly.slice(0, 8).map(escapeHtml).join(", ")}${fieldOnly.length > 8 ? ` and ${fieldOnly.length - 8} more` : ""}; the field still plays them.` : ""}</div>${_dfsTourneyLeftOut(d)}
    ${typeof dfsCalSummary === "function" ? dfsCalSummary(calK) : ""}
    ${exp ? `<div class="small" style="color:var(--muted);margin-top:2px">⚠️ <b>Experimental win, EV and ROI</b>: ${expWhy}. Top 1% and top 0.1% are the ranking columns; the raw numbers stay on the sheet for comparison while the tail estimator is validated.</div>` : ""}
    ${chalkHtml}
    <div style="margin-top:8px"><b>Portfolio</b> <span class="small" style="color:var(--muted)">- each entry adds the games the ones before it do not cover; the first k rows are the best k</span><div class="small" style="margin-top:2px">${sizeBtns}</div>${typeof vigilBudgetSpot === "function" ? vigilBudgetSpot(portRows.length, c.entry_fee, "portfolio") : ""}${typeof dfsPortCal === "function" ? dfsPortCal(calK) : ""}</div>
    ${table(portRows, "portfolio")}
    ${typeof dfsConcentrationHtml === "function" ? dfsConcentrationHtml(dfsConcentration(portRows, (d.pick || {}).force, ((d.pick || {}).portfolio || {}).player_pct), classic ? ((((d.results || {})[_dfsTourneyCid] || {}).portfolio || {}).limits) : ((((d.portfolio || {})[_dfsTourneyK]) || {}).limits)) : ""}
    ${typeof dfsExposureHtml === "function" ? dfsExposureHtml(classic ? ((((d.results || {})[_dfsTourneyCid] || {}).portfolio || {}).exposure) : ((((d.portfolio || {})[_dfsTourneyK]) || {}).exposure), portRows.length) : ""}
    <div style="margin-top:8px"><b>Single entries</b> <span class="small" style="margin-left:6px">${listBtns}</span></div>
    ${moneyNote}
    ${_dfsTourneyList === "top_money" && !rr.hasMoney ? "" : table((rr.lists[_dfsTourneyList] || []).slice(0, 8), _dfsTourneyList)}
    ${(rr.probes || []).length ? `<div style="margin-top:8px"><b>Probes</b> <span class="small" style="color:var(--muted)">- fixed lineups scored against this board as passengers; they never enter the candidates or the portfolio</span></div>
    ${(rr.probes || []).map((p) => p.available === false ? `<div class="small" style="color:var(--muted)">${escapeHtml((p.names || []).join(", "))} · not on this pool (${escapeHtml((p.missing || []).join(", "))})</div>`
      : `<div class="small">${lineupCell(p)} · $${nf(p.salary)} · ${p.legal ? "legal" : "<b>not legal</b>"}${p.legal && !p.legal_under_cap4 ? " (fails a cap of four)" : ""} · top 1% <b>${pct(p.top1_pct, 1)}</b> #${(p.rank || {}).top1 || "-"} · top 0.1% <b>${pct(p.top01_pct, 2)}</b> #${(p.rank || {}).top01 || "-"} of ${nf((p.rank || {}).of)} · p10/p50/p90/p99 ${p.p10}/${p.median}/${p.p90}/${p.p99}${exp ? ` · experimental win ${pct(p.win_pct, 3)} outright (${pct(winAnyOf(p), 3)} incl. a share) · experimental EV ${money(evOf(p))} (${money(evNoTieOf(p))} ignoring ties)` : ` · win ${pct(p.win_pct, 3)} · EV ${money(evOf(p))}`}</div>`).join("")}` : ""}
    <div style="margin-top:8px"><b>Players</b> <span class="small" style="color:var(--muted)">- what the field does with them vs where the winning lineups actually had them</span></div>
    ${playersHtml}${moreHtml}${eligHtml}
    <div class="small" style="color:var(--muted);margin-top:6px">⏱ sims ${Math.round(tm.sims_s || 0)}s${classic ? ` · best lineups ${Math.round(tm.optimal_s || 0)}s · field ${Math.round(tm.field_s || 0)}s` : ` · enumerate ${Math.round(tm.enumerate_s || 0)}s`} · score ${Math.round(tm.score_s || 0)}s · portfolio ${Math.round(tm.portfolio_s || 0)}s${(d.rules_display || d.rules) ? ` · 📐 ${(d.rules_display || d.rules).map(escapeHtml).join(" · ")}` : ""}</div>
  </div>`;
  // the lineup evaluator under the board (static/dfseval.js)
  if (typeof dfsEvalRender === "function") dfsEvalRender(d);
}
function initDfsPicker() {
  const sel = $("dfsDkSlate"), csel = $("dfsDkContest");
  if (!sel || !csel || sel.dataset.wired) return;
  sel.dataset.wired = "1";
  sel.addEventListener("change", () => loadDfsContests(null));
  csel.addEventListener("change", () => applyDfsContest(csel.value));
  if ($("dfsDkFee")) $("dfsDkFee").addEventListener("input", renderDfsContestOptions);
  if ($("dfsDkReload")) $("dfsDkReload").addEventListener("click", (ev) => { ev.preventDefault(); loadDfsSlates(); });
  $("dfsSport").addEventListener("change", loadDfsSlates);
  loadDfsSlates();
}

// ---- client-side error reporting -------------------------------------------
// A JS exception used to break a page feature in total silence: the server
// never heard, the user saw a button that "did nothing", and the hunt started
// from zero. Uncaught errors and rejected promises now report themselves to
// /api/errors/client, where they land in the same ledger as everything else
// (IDs JS-error / JS-promise). Capped per page load so a render loop cannot
// spam the server; the server dedups and rate-limits on top.
let _errSent = 0;
function reportClientError(code, msg, src) {
  try {
    if (_errSent >= 8) return;
    _errSent++;
    fetch("/api/errors/client", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, msg: String(msg).slice(0, 1500),
                             src: String(src || "").slice(0, 300),
                             page: location.pathname + location.hash }),
    }).catch(() => {});
  } catch (e) { /* the error reporter must never throw */ }
}
window.addEventListener("error", (e) => {
  reportClientError("JS-error", e.message || e.error,
                    `${e.filename || ""}:${e.lineno || 0}:${e.colno || 0}`);
});
window.addEventListener("unhandledrejection", (e) => {
  const r = e.reason || {};
  reportClientError("JS-promise", r.message || String(r),
                    (r.stack || "").split("\n")[1] || "");
});
