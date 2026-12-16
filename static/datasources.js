// The Data sources card (Research tab, 2026-12-16; data_sources.py, research/reports/data_sources.md). It shows where
// each kind of data comes from, the order Vigil asks, each source's terms as last read, what is switched off, and the
// owner's own entries. It also takes a new entry. It reads /api/data/sources and writes only /api/data/import: no
// other site is ever called from the page. Times show in Mountain time, the owner's clock.
(function () {
  "use strict";
  var _loaded = false;
  var _kinds = [];
  var TERMS = {permitted: ["permitted", "pos"], restricted: ["restricted", "neg"],
               unclear: ["terms unclear", "warn"], unverified: ["terms not yet read", "warn"],
               owner: ["your entry", ""]};

  function h(x) {
    return String(x == null ? "" : x).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }

  function mt(ts) {
    if (typeof ts !== "number" || !isFinite(ts)) return "";
    var d = new Date(ts * 1000);
    try {
      return d.toLocaleString("en-US", {timeZone: "America/Denver", month: "short", day: "numeric",
                                        hour: "numeric", minute: "2-digit"}) + " MT";
    } catch (e) {
      return d.toISOString().slice(0, 16).replace("T", " ") + " UTC";
    }
  }

  function dur(s) {
    if (typeof s !== "number") return "";
    if (s >= 3600) return Math.round(s / 360) / 10 + " h";
    if (s >= 60) return Math.round(s / 60) + " min";
    return Math.round(s) + " s";
  }

  function termsPill(t) {
    var x = TERMS[t] || [t || "unknown", "warn"];
    return '<span class="leanchip ' + x[1] + '">' + h(x[0]) + "</span>";
  }

  function provRow(kind, p, info) {
    var why = [];
    if (p.off) why.push("switched off");
    if (p.blocked_as_fallback) why.push("restricted: not asked when a source ahead of it fails");
    if (!p.adapter) why.push("no reader for this kind");
    if (p.key_needed && !p.key_present) why.push("no key set (" + h(p.key_needed) + ")");
    var last = [];
    if (p.ok_ts) last.push("last answered " + mt(p.ok_ts));
    if (p.fail_ts) last.push("last failed " + mt(p.fail_ts) + (p.fail_why ? " (" + h(p.fail_why) + ")" : ""));
    return '<li style="margin:4px 0"><b>' + h((info && info.label) || p.provider) + "</b> " + termsPill(p.terms) +
      (why.length ? ' <span class="sub">' + why.join("; ") + "</span>" : "") +
      (last.length ? '<div class="sub" style="word-break:break-word">' + last.join(" · ") + "</div>" : "") +
      "</li>";
  }

  function kindBlock(k, providers) {
    var c = k.counts || {};
    var extra = [];
    if (k.ttl_s) extra.push("an answer is kept " + dur(k.ttl_s));
    if (k.max_stale_s) extra.push("the last good answer is served, marked stale, up to " + dur(k.max_stale_s));
    var seen = ["cached", "stale", "conflict", "restricted_fallback"].filter(function (w) { return c[w]; })
      .map(function (w) { return w.replace("_", " ") + " " + c[w]; });
    return '<div class="card" style="margin:8px 0;padding:10px 12px">' +
      '<div class="row-between"><b><code>' + h(k.kind) + "</code></b>" +
      (k.manual ? '<span class="sub">' + h(k.manual) + " of your entries</span>" : "") + "</div>" +
      (k.schema ? '<p class="sub" style="margin:4px 0">' + h(k.schema) + "</p>" : "") +
      '<ol style="margin:6px 0 4px 18px;padding:0">' +
      (k.providers || []).map(function (p) { return provRow(k.kind, p, providers[p.provider]); }).join("") +
      "</ol>" +
      (extra.length ? '<p class="sub" style="margin:4px 0">' + extra.join("; ") + ".</p>" : "") +
      (seen.length ? '<p class="sub" style="margin:4px 0">This process: ' + h(seen.join(", ")) + ".</p>" : "") +
      "</div>";
  }

  function entryRow(e) {
    var data = Array.isArray(e.data)
      ? e.data.map(function (r) { return h(r.away) + " @ " + h(r.home); }).join(", ")
      : h(JSON.stringify(e.data));
    var params = Object.keys(e.params || {}).map(function (k) { return h(k) + " " + h(e.params[k]); }).join(", ");
    return '<div class="card" style="margin:6px 0;padding:8px 12px">' +
      '<div class="row-between"><b><code>' + h(e.kind) + "</code>" + (params ? " · " + params : "") + "</b>" +
      '<button type="button" class="ds-del" data-id="' + h(e.id) + '" style="min-height:32px">Remove</button></div>' +
      '<p style="margin:4px 0;word-break:break-word">' + data + "</p>" +
      '<p class="sub" style="margin:2px 0">Source: ' + h(e.source) +
      (e.source_ts ? " (read " + mt(e.source_ts) + ")" : "") + " · entered " + mt(e.entered_ts) +
      (e.note ? " · " + h(e.note) : "") + "</p></div>";
  }

  function render(d) {
    _kinds = d.kinds || [];
    var providers = d.providers || {};
    var off = d.off || [];
    document.getElementById("dsCounts").innerHTML =
      '<span class="stat">kinds <b>' + _kinds.length + "</b></span>" +
      (off.length ? ' <span class="stat">off <b>' + h(off.join(", ")) + "</b></span>" : "");
    document.getElementById("dsScope").textContent = d.scope || "";
    var every = Object.keys(providers).map(function (k) {
      var p = providers[k];
      return '<li style="margin:6px 0"><b>' + h(p.label || k) + "</b> " + termsPill(p.terms) +
        (p.key ? ' <span class="sub">needs a key (' + h(p.key) + ")</span>" : "") +
        '<div class="sub" style="word-break:break-word">' + h(p.terms_note || "") + "</div></li>";
    }).join("");
    document.getElementById("dsKinds").innerHTML = _kinds.map(function (k) { return kindBlock(k, providers); })
      .join("") + '<details class="nd-help"><summary class="sub">Every source, as last read (' +
      Object.keys(providers).length + ")</summary><ul>" + every + "</ul></details>" + (d.allow_restricted_fallback
        ? '<p class="leanwarn">The configuration allows a restricted source as a fallback.</p>'
        : "");
    var sel = document.getElementById("dsKind");
    var cur = sel.value;
    sel.innerHTML = _kinds.filter(function (k) { return k.schema; }).map(function (k) {
      return '<option value="' + h(k.kind) + '">' + h(k.kind) + "</option>";
    }).join("");
    if (cur) sel.value = cur;
    shapeForm();
    document.getElementById("dsManual").innerHTML = (d.manual || []).length
      ? d.manual.map(entryRow).join("") : '<p class="sub">No entries.</p>';
  }

  function kindOf(name) {
    for (var i = 0; i < _kinds.length; i++) if (_kinds[i].kind === name) return _kinds[i];
    return null;
  }

  function shapeForm() {
    var k = kindOf(document.getElementById("dsKind").value) || {};
    var hasDate = (k.params || []).indexOf("date") >= 0;
    document.getElementById("dsDateWrap").hidden = !hasDate;
    var rows = k.kind === "nba.scores";
    document.getElementById("dsDataLabel").textContent = rows
      ? "Games, one a line: AWAY @ HOME in ESPN's codes (e.g. BOS @ NY)" : "Value (a whole number)";
    document.getElementById("dsHelp").textContent = k.schema || "";
  }

  function parseData(kind, text) {
    if (kind === "nba.scores") {
      return text.split(/\n+/).map(function (l) { return l.trim(); }).filter(Boolean).map(function (l) {
        var m = l.split(/\s*@\s*/);
        if (m.length !== 2) throw new Error("each line: AWAY @ HOME");
        return {away: m[0].toUpperCase(), home: m[1].toUpperCase()};
      });
    }
    var n = Number(text.trim());
    if (!Number.isInteger(n)) throw new Error("a whole number");
    return n;
  }

  function msg(t, bad) {
    var el = document.getElementById("dsMsg");
    el.innerHTML = t ? '<p class="sub"' + (bad ? ' style="color:var(--neg,#c0392b)"' : "") + ">" + h(t) + "</p>" : "";
  }

  function post(body) {
    return fetch("/api/data/import", {method: "POST", headers: {"Content-Type": "application/json"},
                                      body: JSON.stringify(body)})
      .then(function (r) { return r.json().then(function (j) { return [r.ok, j]; }); });
  }

  function load() {
    return fetch("/api/data/sources").then(function (r) { return r.json(); }).then(render);
  }

  function save(ev) {
    ev.preventDefault();
    var kind = document.getElementById("dsKind").value;
    var k = kindOf(kind) || {};
    var body = {kind: kind, source: document.getElementById("dsSource").value,
                note: document.getElementById("dsNote").value, params: {}};
    try {
      body.data = parseData(kind, document.getElementById("dsData").value);
    } catch (e) {
      msg("Not saved: " + e.message, true);
      return;
    }
    if ((k.params || []).indexOf("date") >= 0) body.params.date = document.getElementById("dsDate").value;
    var when = document.getElementById("dsWhen").value;
    if (when) {
      var t = new Date(when).getTime();          // the browser's own clock zone: the owner's
      if (isFinite(t)) body.source_ts = t / 1000;
    }
    post(body).then(function (x) {
      if (!x[0]) { msg("Not saved: " + (x[1].error || "refused"), true); return; }
      msg("Saved. Vigil uses it when no source before it in the order answers.");
      document.getElementById("dsData").value = "";
      load();
    }).catch(function (e) { msg("Not saved: " + (e && e.message), true); });
  }

  window.initDataSources = function () {
    if (_loaded) return;
    _loaded = true;
    document.getElementById("dsKind").addEventListener("change", shapeForm);
    document.getElementById("dsForm").addEventListener("submit", save);
    document.getElementById("dsManual").addEventListener("click", function (ev) {
      var b = ev.target.closest && ev.target.closest(".ds-del");
      if (!b) return;
      post({"delete": b.getAttribute("data-id")}).then(function () { load(); });
    });
    document.getElementById("dsKinds").innerHTML = '<p class="sub">Loading…</p>';
    load().catch(function (err) {
      _loaded = false;
      document.getElementById("dsKinds").innerHTML =
        '<p class="sub">Could not load the sources (' + h(err && err.message) + ").</p>";
    });
  };
})();
