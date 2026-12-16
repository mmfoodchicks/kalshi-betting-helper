// The Model health card (Research tab, 2026-12-16; handoff 7.7 and 9.4). Every graded bucket's model against the
// market on the SAME rows (predlog.comparable via /api/predlog/cross): how many graded, how many had a price beside
// them, the log-loss edge with its SE clustered by event day, each side's calibration error, and a verdict by the
// fixed 2-SE rule. Buckets are different events and populations: the card never ranks one against another, and says
// so. A bucket sealed for a registered read shows counts only; one a registered read decides shows its figures with
// no SE, z or verdict (predlog.REGISTERED). Read only: this card writes nothing.
(function () {
  "use strict";
  var _loaded = false;

  function h(x) {
    return String(x == null ? "" : x).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }

  function num(v, d) {
    return (typeof v === "number" && isFinite(v)) ? v.toFixed(d) : "-";
  }

  function verdictPill(b) {
    var v = b.verdict || "";
    var cls = /^model better/.test(v) ? "pos" : /^market better/.test(v) ? "neg" : "warn";
    return '<span class="leanchip ' + cls + '">' + h(v) + "</span>";
  }

  window.modelHealthHtml = function (d) {
    if (!d || !d.buckets) return '<p class="sub">No record yet.</p>';
    var names = Object.keys(d.buckets).sort();
    var rows = names.map(function (m) {
      var b = d.buckets[m] || {};
      if (b.sealed) {
        return "<tr><td>" + h(m) + '</td><td colspan="6" class="sub">sealed for a registered read: ' + h(b.graded) +
          " graded over " + h(b.days) + " day(s); counts only (" + h(b.sealed) + ")</td></tr>";
      }
      var scored = b.edge != null;
      return "<tr><td>" + h(m) + "</td><td>" + h(b.graded) + " / " + h(b.paired) +
        (b.no_market ? ' <span class="sub" title="' + h(b.missing) + '">(' + h(b.no_market) + " no price)</span>" : "") +
        "</td><td>" + h(b.days) + "</td><td>" + (scored ? num(b.model_logloss, 4) + " / " + num(b.market_logloss, 4) : "-") +
        "</td><td>" + (scored ? (b.edge >= 0 ? "+" : "") + num(b.edge, 4) +
          (b.edge_se != null ? " ± " + num(b.edge_se, 4) : ' <span class="sub">(no SE: ' +
            (b.registered ? "a registered read decides it" : "one day") + ")</span>") : "-") +
        "</td><td>" + (scored ? num(b.model_ece, 3) + " / " + num(b.market_ece, 3) : "-") +
        "</td><td>" + verdictPill(b) + "</td></tr>";
    }).join("");
    return '<div style="overflow-x:auto"><table class="small" style="border-collapse:collapse;width:100%">' +
      '<tr style="color:var(--muted);text-align:left"><th>bucket</th>' +
      '<th title="graded rows / rows with a market price logged beside them">graded / with price</th>' +
      '<th title="distinct event days (the SE is clustered by day)">days</th>' +
      '<th title="mean log loss on the rows with a price: the model / the market">log loss (model / market)</th>' +
      '<th title="market log loss minus the model\'s, per row; positive: the model carried information the price did not">edge ± SE</th>' +
      '<th title="expected calibration error over ten bins: the model / the market">calibration error</th>' +
      "<th>verdict (2 SE by day)</th></tr>" + rows + "</table></div>" +
      '<p class="sub" style="margin:6px 0 0">' + h(d.note) + ". A bucket needs " + h(d.min_n) + " priced rows over " +
      h(d.min_days) + " days before it is compared.</p>";
  };

  window.initModelHealth = function () {
    if (_loaded) return;
    var el = document.getElementById("mhList");
    if (!el) return;
    _loaded = true;
    el.innerHTML = '<p class="sub">Loading…</p>';
    fetch("/api/predlog/cross").then(function (r) { return r.json(); }).then(function (d) {
      if (d && d.error) throw new Error(d.error);
      el.innerHTML = window.modelHealthHtml(d);
    }).catch(function (err) {
      _loaded = false;
      el.innerHTML = '<p class="sub">Could not load the record (' + h(err && err.message) + ").</p>";
    });
  };
})();
