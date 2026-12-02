"use strict";
// Where an NFL projection comes from, on one line (2026-12-02; nfl_projection.py, research/reports/nfl_projection_map.md):
//   Projection: <model> · data <time MT> · <validation>
// Every NFL payload carries `projection_meta`; this draws it, escaped, with the adjustments and the validation text
// in the tooltip. The same fields and the same wording as nfl_projection.line (a guard runs both on one meta).
const _NP_WORD = { tested: "tested", partly: "partly tested", negative: "tested: trails the market", untested: "not validated",
  recorder: "recorder, not a model", screen: "a screen of other models" };
function _npEsc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
// 'Dec 2 3:41 PM' in Mountain time, the format nfl_projection._mt writes
function _npMt(ts) {
  if (ts == null || !isFinite(ts)) return null;
  const p = new Intl.DateTimeFormat("en-US", { timeZone: "America/Denver", month: "short", day: "numeric", hour: "numeric",
    minute: "2-digit", hour12: true }).formatToParts(new Date(Number(ts) * 1000));
  const g = (t) => (p.find((x) => x.type === t) || {}).value || "";
  return `${g("month")} ${g("day")} ${g("hour")}:${g("minute")} ${g("dayPeriod")}`;
}
function nflProjText(m) {
  if (!m || typeof m !== "object") return "";
  const ts = m.data_ts || m.projection_ts;
  const when = ts ? _npMt(ts) : "time not recorded";
  const v = m.validation || {};
  return `Projection: ${m.model} · data ${when} MT · ${_NP_WORD[v.status] || "not validated"}`;
}
// the one-line label for a payload (d.projection_meta), or "" when it carries none
function nflProjLine(d) {
  const m = d && d.projection_meta;
  if (!m) return "";
  const adj = (m.adjustments || []).map((a) => `${a.name}: ${a.applied === true ? "applied" : a.applied === false ? "not applied" : "n/a"} - ${a.note}`).join("\n");
  const tip = `${(m.validation || {}).text || ""}\n\nBuilt ${_npMt(m.projection_ts) || "?"} MT · ${m.version || ""}\nData: ${m.data_basis || ""}\n\n${adj}`;
  return `<div class="small nfl-projline" style="color:var(--muted);margin-top:4px" title="${_npEsc(tip)}">${_npEsc(nflProjText(m))}</div>`;
}
