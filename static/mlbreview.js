// The MLB season review (2026-12-03): the finished 2026 season against the deep simulator's nightly
// projections. The owner: "reopen the MLB tab BUT ONLY for data. I want to see how close the deep simulator
// was with the actual season ... But don't let the simulations continue for mlb."
//
// READ-ONLY by construction: this file makes ONE request, GET /api/mlb/review, which serves a committed file.
// It never calls a slate, parlay, futures or deep-run route (tests/guards_auto_mlb_review.py reads this source
// for them), so opening the review cannot start a simulation.
//
// Entry point: window.renderMlbReview(el) -- draws into `el`, returns a promise.
// Every figure is printed as the file computed it; nothing is recomputed here except picking rows to show.
// Every interpolated string goes through E() (the app's escapeHtml when the page has one).
(function () {
  "use strict";

  function E(x) {
    if (typeof window.escapeHtml === "function") return window.escapeHtml(x);
    return String(x == null ? "" : x).replace(/[&<>"']/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  // A snapshot's date is a calendar day (the Eastern date of the nightly run), not a moment: it is printed
  // from its own digits, never through a Date, so no time zone can move it a day.
  function day(s) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || ""));
    return m ? `${MON[+m[2] - 1]} ${+m[3]}` : String(s || "");
  }
  // Moments (when a run finished, when the file was built) are the owner's Mountain time.
  function mt(t) {
    try {
      const d = typeof t === "number" ? new Date(t * 1000) : new Date(t);
      if (isNaN(d)) return "";
      return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
        timeZone: "America/Denver" }) + " MT";
    } catch (e) { return ""; }
  }
  const f1 = (x) => (x == null || isNaN(x) ? "–" : Number(x).toFixed(1));
  const f2 = (x) => (x == null || isNaN(x) ? "–" : Number(x).toFixed(2));
  const f3 = (x) => (x == null || isNaN(x) ? "–" : Number(x).toFixed(3));
  // The sign is taken AFTER rounding: -0.03 printed "-0.0", a direction the figure does not have.
  const signed = (x, dp) => {
    if (x == null || isNaN(x)) return "–";
    const v = Number(Number(x).toFixed(dp == null ? 1 : dp));
    return (v > 0 ? "+" : "") + v.toFixed(dp == null ? 1 : dp);
  };

  const TD = "padding:5px 8px;border-bottom:1px solid var(--border, rgba(255,255,255,0.07));white-space:nowrap";
  const TH = TD + ";color:var(--muted);font-weight:600;text-align:right";
  function table(head, rows, firstLeft) {
    const al = (i) => (i === 0 || (firstLeft && i < firstLeft) ? "left" : "right");
    return `<div style="overflow-x:auto;-webkit-overflow-scrolling:touch">` +
      `<table class="small" style="border-collapse:collapse;min-width:100%">` +
      `<thead><tr>${head.map((h, i) => `<th style="${TH};text-align:${al(i)}">${h}</th>`).join("")}</tr></thead>` +
      `<tbody>${rows.map((r) => `<tr>${r.map((c, i) =>
        `<td style="${TD};text-align:${al(i)}">${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }

  // One or two lines over the nights, on a shared scale. `series` = [{vals, color, label}].
  function spark(series, labels, unit) {
    const all = [].concat(...series.map((s) => s.vals)).filter((v) => v != null);
    if (!all.length) return "";
    const W = 320, H = 84, P = 4, hi = Math.max(...all), lo = Math.min(0, ...all);
    const n = series[0].vals.length;
    const x = (i) => P + (n > 1 ? (i * (W - 2 * P)) / (n - 1) : 0);
    const y = (v) => H - P - ((v - lo) / ((hi - lo) || 1)) * (H - 2 * P);
    const path = (vals) => vals.map((v, i) => (v == null ? "" : `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`))
      .join(" ");
    const lines = series.map((s) =>
      `<path d="${path(s.vals)}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round"/>`).join("");
    const key = series.map((s) =>
      `<span style="white-space:nowrap"><span style="display:inline-block;width:10px;height:2px;background:${s.color};` +
      `vertical-align:middle;margin-right:5px"></span>${E(s.label)}</span>`).join(" &nbsp; ");
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${E(series.map((s) => s.label).join(", "))}" ` +
      `style="width:100%;max-width:520px;height:auto;display:block;margin:8px 0 2px">` +
      `<line x1="${P}" x2="${W - P}" y1="${y(lo)}" y2="${y(lo)}" stroke="var(--border, rgba(255,255,255,0.07))"/>` +
      `${lines}</svg>` +
      `<div class="small" style="color:var(--muted)">${key} &nbsp;·&nbsp; ${E(labels[0])} to ${E(labels[1])}, ` +
      `top of scale ${E(f1(hi))}${E(unit)}</div>`;
  }

  function card(title, body) {
    return `<div class="card"><h2>${E(title)}</h2>${body}</div>`;
  }
  const sub = (t) => `<p class="sub" style="color:var(--muted);margin:6px 0 10px">${t}</p>`;

  function headline(d) {
    const h = d.headline || {}, s = d.sample || {};
    const one = (k) => {
      const c = h[k];
      if (!c) return "";
      return `<b>${E(f1(c.sim_mae))} wins</b> on ${E(day(c.date))} ` +
        `<span style="color:var(--muted)">(clubs had played ${E(f1(c.games_played_avg))} of 162; ` +
        `the plain win-pace guess was off ${E(f1(c.pace_mae))})</span>`;
    };
    const live = (d.snapshots || []).filter((x) => x.phase === "in_season");
    const first = h.first || {};
    const verdict = first.sim_mae != null && first.pace_mae != null && first.sim_mae > first.pace_mae
      ? `On the first night on file the simulator was <b>further off than the plain pace guess</b> ` +
        `(${E(f1(first.sim_mae))} against ${E(f1(first.pace_mae))}). `
      : "";
    return card("How close was the deep simulator?",
      `<p style="margin:6px 0">Projected final wins were off, on average per club, by ${one("first")}, ` +
      `${one("sep1")} and ${one("last")}.</p>` +
      `<p class="stats" style="margin:6px 0">${verdict}Over the ${E(h.nights)} regular-season nights on file it was ` +
      `closer than the pace guess on <b>${E(h.nights_sim_beats_pace)}</b> and closer than "everyone plays .500 from ` +
      `here" on <b>${E(h.nights_sim_beats_coin)}</b>.</p>` +
      spark([{ vals: live.map((x) => x.metrics.wins.sim.mae), color: "var(--accent, #5b8cff)", label: "simulator" },
        { vals: live.map((x) => x.metrics.wins.pace.mae), color: "var(--muted, #95a1b3)", label: "win pace" }],
      [day(s.first), day(s.last_in_season)], " wins off") +
      sub(`Average miss in wins across the 30 clubs, night by night. One season, 30 clubs, and only from ` +
        `${E(day(s.first))}: by then most of every win total was already banked, so this says nothing about ` +
        `the preseason projection.`));
  }

  function checkpoints(d) {
    const by = {};
    (d.snapshots || []).forEach((s) => { by[s.date] = s; });
    const rows = (d.checkpoints || []).map((dt) => {
      const s = by[dt], w = s.metrics.wins;
      const gp = Object.values(s.rows).reduce((a, r) => a + r[0] + r[1], 0) / Object.keys(s.rows).length;
      return [E(day(dt)), E(f1(gp)), `<b>${E(f2(w.sim.mae))}</b>`, E(f2(w.sim.rmse)), E(signed(w.sim.bias, 2)),
        E(f2(w.pace.mae)), E(f2(w.coin.mae))];
    });
    return card("Projected wins, week by week",
      sub(`Miss = projected final wins minus the real final wins. "Average miss" ignores direction; "typical miss" ` +
        `(RMSE) punishes the big ones; "lean" is the average with its sign (0 = neither high nor low).`) +
      table(["Night", "Games played", "Sim avg miss", "Sim typical miss", "Lean", "Pace avg miss", ".500 avg miss"], rows));
  }

  function teams(d) {
    const h = d.headline || {}, by = {};
    (d.snapshots || []).forEach((s) => { by[s.date] = s; });
    const cps = ["first", "sep1", "last"].map((k) => h[k] && h[k].date).filter((x) => x && by[x]);
    const ids = Object.keys(d.teams || {}).sort((a, b) =>
      d.teams[b].final_w - d.teams[a].final_w || String(d.teams[a].name).localeCompare(String(d.teams[b].name)));
    const rows = ids.map((id) => {
      const t = d.teams[id];
      const cells = [`<b>${E(t.name)}</b>`, `${E(t.final_w)}-${E(t.final_l)}`];
      cps.forEach((dt) => {
        const r = by[dt].rows[id];
        if (!r) { cells.push("–"); return; }
        const err = r[2] - t.final_w;
        const col = Math.abs(err) >= 5 ? "var(--no, #f87171)" : Math.abs(err) < 1.5 ? "var(--yes, #34d399)" : "var(--muted)";
        cells.push(`${E(f1(r[2]))} <span style="color:${col}">${E(signed(err))}</span>`);
      });
      cells.push(`<span style="color:var(--muted)">${E(t.exit)}${t.div ? " · won the division" : ""}</span>`);
      return cells;
    });
    return card("Every club",
      sub(`Projected final wins on each night, then how far off that was (green within 1.5 wins, red 5 or more).`) +
      table(["Club", "Final"].concat(cps.map((c) => E(day(c)))).concat(["Season"]), rows, 1));
  }

  const MK = { playoffs: "Made the playoffs", div: "Won the division", pennant: "Won the pennant", ws: "Won the World Series" };
  function probs(d) {
    const p = d.probs_pooled || {}, n = (d.headline || {}).nights;
    const rows = Object.keys(MK).filter((m) => p[m]).map((m) => {
      const q = p[m], better = q.brier < q.base_brier;
      return [E(MK[m]),
        `<b style="color:${better ? "var(--yes, #34d399)" : "var(--no, #f87171)"}">${E(f3(q.brier))}</b>`,
        E(f3(q.base_brier)), q.standings_brier == null ? "–" : E(f3(q.standings_brier)),
        E(f3(q.logloss)), E(f3(q.base_logloss)),
        `${E(q.nights_beating_base_brier)} of ${E(n)}`,
        q.nights_beating_standings_brier == null ? "–" : `${E(q.nights_beating_standings_brier)} of ${E(n)}`];
    });
    const pen = p.pennant && p.ws && p.pennant.brier > p.pennant.base_brier && p.ws.brier > p.ws.base_brier
      ? `<p class="stats" style="margin:8px 0 0">Pennant and title odds scored <b>worse than giving every club the ` +
        `same chance</b>: with two pennants and one title in the whole sample, that is one favourite losing in ` +
        `October, not a measured flaw.</p>` : "";
    return card("Chances against what happened",
      sub(`Brier score and log loss, averaged over the ${E(n)} regular-season nights (lower is better; 0 is perfect). ` +
        `"Same for all" gives every club the format's own rate (12, 6, 2 and 1 of 30). "Standings" says the clubs ` +
        `holding the spots that night keep them.`) +
      table(["Question", "Sim Brier", "Same for all", "Standings", "Sim log loss", "Same for all", "Nights better than same-for-all",
        "Nights better than standings"], rows) + pen);
  }

  function calibration(d) {
    const c = d.calibration || {};
    const rows = (c.buckets || []).filter((b) => b.n).map((b) => {
      const lab = b.lo === b.hi ? `exactly ${b.lo}%` : `over ${b.lo}% to ${b.hi === 100 ? "under 100" : b.hi}%`;
      return [E(lab), E(b.n), E(b.clubs), E(f1(b.mean_pct)) + "%", `<b>${E(f1(b.hit_pct))}%</b>`];
    });
    return card("When it said X%, how often did it happen?",
      sub(`Playoff chances, every club on every regular-season night. A row's count is club-NIGHTS: the same few ` +
        `clubs sit in a row for weeks, so a row is far fewer independent tests than its count (the Clubs column).`) +
      table(["Sim said", "Club-nights", "Clubs", "Average said", "Made the playoffs"], rows));
  }

  function postseason(d) {
    const c = d.champion || {}, tr = c.track || [], t = d.teams || {};
    const nm = (id) => (t[id] ? t[id].name : id);
    const series = (d.postseason || []).map((s) =>
      `<li>${E(s.round_name)}: <b>${E(nm(s.winner))}</b> beat ${E(nm(s.loser))} ${E(s.games)} ` +
      `<span style="color:var(--muted)">(${E(day(s.ended))})</span></li>`).join("");
    if (!c.id || !tr.length) {
      return card("The postseason", series ? `<ul class="small" style="padding-left:18px">${series}</ul>`
        : `<div class="empty">No postseason result in the file.</div>`);
    }
    const cps = new Set(d.checkpoints || []);
    const rows = tr.filter((x) => cps.has(x.date)).map((x) =>
      [E(day(x.date)), `<b>${E(f1(x.ws))}%</b>`, `${E(x.rank)} of 30`, `${E(nm(x.favourite))} ${E(f1(x.favourite_ws))}%`]);
    const live = tr.filter((x) => x.phase === "in_season");
    return card("The postseason",
      `<p style="margin:6px 0">The <b>${E(c.name)}</b> won the World Series. Their title chance in the simulator, ` +
      `night by night:</p>` +
      spark([{ vals: live.map((x) => x.ws), color: "var(--accent, #5b8cff)", label: `${c.name} title chance` },
        { vals: live.map((x) => x.favourite_ws), color: "var(--muted, #95a1b3)", label: "the simulator's favourite" }],
      [day(live[0].date), day(live[live.length - 1].date)], "%") +
      table(["Night", `${E(c.name)}`, "Rank", "Sim's favourite"], rows) +
      `<details class="legend" style="margin-top:10px"><summary>Every series</summary>` +
      `<ul>${series}</ul></details>`);
  }

  function caveats(d) {
    const s = d.sample || {}, k = d.kalshi || {};
    const short = Object.keys(s.nights_short || {}).map((x) => `${day(x)} (${s.nights_short[x]})`).join(", ");
    const notes = (d.notes || []).map((n) => `<li>${E(n)}</li>`).join("");
    const last = (d.snapshots || []).filter((x) => x.phase === "in_season").slice(-1)[0];
    return card("What this can and cannot say",
      `<ul class="small" style="padding-left:18px;margin:6px 0">${notes}` +
      (k.available ? "" : `<li><b>No market comparison.</b> ${E(k.why)}</li>`) + `</ul>` +
      `<p class="small" style="color:var(--muted);margin:8px 0 0">${E(s.clubs)} clubs, ${E(s.seasons)} season, ` +
      `${E(s.nights)} nightly runs (${E(day(s.first))} to ${E(day(s.last))}), ${E(s.nights_in_season)} of them scored. ` +
      (short ? `Nights a few games short: ${E(short)}. ` : "") +
      (last ? `Last scored run finished ${E(mt(last.generated_at))}. ` : "") +
      `Review built ${E(mt(d.built))}. Night labels are the Eastern date of each run.</p>`);
  }

  function draw(el, d) {
    if (!d || d.error || !d.snapshots) {
      el.innerHTML = `<div class="empty">${E((d && d.error) || "The season review could not be read.")}</div>`;
      return;
    }
    const paused = d.paused
      ? `<p class="sub" style="color:var(--muted);margin:0 0 4px">${E(d.paused_note)} This page only reads the ` +
        `finished season.</p>` : "";
    el.innerHTML = `<div class="markets">${paused}${headline(d)}${checkpoints(d)}${teams(d)}${probs(d)}` +
      `${calibration(d)}${postseason(d)}${caveats(d)}</div>`;
  }

  window.renderMlbReview = async function (el) {
    if (!el) return;
    el.innerHTML = `<div class="empty">Loading the season review…</div>`;
    try {
      const r = await fetch("/api/mlb/review");
      draw(el, await r.json());
    } catch (e) {
      el.innerHTML = `<div class="empty">The season review could not be loaded: ${E(e && e.message)}</div>`;
    }
  };
  // For the guard file (node): draw from a payload without a fetch.
  window.renderMlbReview.draw = draw;
})();
