// Vigil AI's page (AI-D of research/reports/vigil_ai_plan.md, 2026-12-08). The owner types a question; the site QUEUES
// it (/api/ai/ask) and the PC's --ai lane answers it with the local model, whose tools read only this site's own data.
// This page shows the answer as the PC posted it: the grounded text (a sentence holding a figure the model was not
// shown was REMOVED before it got here; the page is told how many, never their words -- the owner: "block or remove
// them"), which tools it read, the model and the time. Display only: nothing here can bet, enter, order or change a
// setting, and neither can the model.
(function () {
  "use strict";
  var LAST = "vigil.aiLast";           // the last question's id: a reload brings its answer back (kept six hours)
  var _gen = 0;                        // only the latest question's polling may draw
  var _jid = null;
  var _wired = false;
  var STATUS = {
    queued: "Waiting for the PC to pick it up",
    running: "The PC is answering",
    done: "Answered",
    failed: "Not answered",
    expired: "Not answered: the PC did not pick it up (it may be off)",
    cancelled: "Cancelled",
    unknown: "No such question (answers are kept six hours)"
  };

  function h(x) {
    return String(x == null ? "" : x).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }
  function $(id) { return document.getElementById(id); }
  function store(k, v) {
    try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* private window */ }
  }
  function recall(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }

  function pcLine(pc) {
    if (!pc || !pc.state) return "";
    if (pc.state === "on") return "";
    return ' <span class="badge hold">PC ' + h(pc.state === "off" ? "off: the question waits ten minutes for it"
                                                              : "behind on code") + "</span>";
  }

  function drawAnswer(j) {
    var r = j.result || {};
    var parts = [];
    var text = String(r.text || "");
    parts.push('<div class="aiText">' + h(text).replace(/\n/g, "<br>") + "</div>");
    var removed = Number(r.removed_n) || 0;
    if (removed > 0) {
      parts.push('<p class="sub" style="margin:6px 0 0">' + removed + " sentence" + (removed === 1 ? " was" : "s were") +
                 " removed: each held a figure the data it read did not show.</p>");
    }
    var audit = r.audit || [];
    if (audit.length) {
      parts.push('<details class="aiFold"><summary>What it read (' + audit.length + " tool" +
                 (audit.length === 1 ? "" : "s") + ")</summary><ul>" + audit.map(function (a) {
                   return "<li><code>" + h(a.tool) + "</code> " + (a.ok === false ? '<span class="badge no">' +
                     h(a.why || "refused") + "</span>" : "ok") + (a.ms != null ? " · " + h(a.ms) + " ms" : "") + "</li>";
                 }).join("") + "</ul></details>");
    }
    var meta = [];
    if (r.model) meta.push(h(r.model));
    if (r.turns != null) meta.push(h(r.turns) + " turn" + (r.turns === 1 ? "" : "s"));
    if (r.ms != null) meta.push((r.ms / 1000).toFixed(1) + " s");
    if (r.error) meta.push('<span class="badge no">' + h(r.error) + "</span>");
    if (meta.length) parts.push('<p class="sub" style="margin:6px 0 0">' + meta.join(" · ") + "</p>");
    return parts.join("");
  }

  function draw(j) {
    var st = j.status || "unknown";
    var busy = st === "queued" || st === "running";
    $("aiStatus").innerHTML = '<b>' + h(STATUS[st] || st) + "</b>" + (busy ? pcLine(j.pc) : "") +
      (j.question ? '<p class="sub" style="margin:4px 0 0">' + h(j.question) + "</p>" : "");
    $("aiCancel").hidden = !busy;
    $("aiAnswer").innerHTML = j.result ? drawAnswer(j) : (j.error && !busy ? '<p class="sub">' + h(j.error) + "</p>" : "");
    return busy;
  }

  function poll(jid, gen, t0) {
    if (gen !== _gen) return;
    // a question lives ten minutes waiting and ten more answering: past twenty-five the page stops asking
    var live = function () { return Date.now() - t0 < 25 * 60 * 1000; };
    fetch("/api/ai/job?id=" + encodeURIComponent(jid)).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);   // a server error is not "no such question": look again
      return r.json();
    }).then(function (j) {
      if (gen !== _gen) return;
      if (draw(j) && live()) setTimeout(function () { poll(jid, gen, t0); }, document.hidden ? 6000 : 2000);
    }).catch(function () {
      if (gen === _gen && live()) setTimeout(function () { poll(jid, gen, t0); }, 6000);
    });
  }

  function ask(q) {
    q = String(q || "").trim();
    if (!q) return;
    var gen = ++_gen;
    $("aiAsk").disabled = true;
    $("aiStatus").innerHTML = "<b>Sending…</b>";
    $("aiAnswer").innerHTML = "";
    fetch("/api/ai/ask", {method: "POST", headers: {"Content-Type": "application/json"},
                          body: JSON.stringify({question: q, context: {page: "ai"}})})
      .then(function (r) { return r.json().then(function (j) { return {ok: r.ok, j: j}; }); })
      .then(function (x) {
        $("aiAsk").disabled = false;
        if (gen !== _gen) return;
        if (!x.ok || !x.j.id) {
          $("aiStatus").innerHTML = '<span class="badge no">' + h(x.j.error || "could not ask") + "</span>";
          return;
        }
        _jid = x.j.id;
        store(LAST, _jid);
        draw({status: "queued", question: q, pc: x.j.pc});
        poll(_jid, gen, Date.now());
      })
      .catch(function (err) {
        $("aiAsk").disabled = false;
        if (gen === _gen) $("aiStatus").innerHTML = '<span class="badge no">could not ask (' + h(err && err.message) + ")</span>";
      });
  }

  function cancel() {
    if (!_jid) return;
    var jid = _jid;
    fetch("/api/ai/cancel", {method: "POST", headers: {"Content-Type": "application/json"},
                             body: JSON.stringify({id: jid})})
      .then(function () { var gen = ++_gen; poll(jid, gen, Date.now()); })
      .catch(function () { /* the next look shows where it stands */ });
  }

  window.initVigilAI = function () {
    if (!_wired) {
      _wired = true;
      $("aiAsk").addEventListener("click", function () { ask($("aiQ").value); });
      $("aiQ").addEventListener("keydown", function (e) {
        if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) ask($("aiQ").value);
      });
      $("aiCancel").addEventListener("click", cancel);
      document.querySelectorAll("#aiStarters [data-q]").forEach(function (b) {
        b.addEventListener("click", function () { $("aiQ").value = b.dataset.q; ask(b.dataset.q); });
      });
    }
    var last = recall(LAST);
    if (last && !_jid) {
      _jid = last;
      var gen = ++_gen;
      poll(last, gen, Date.now());
    }
  };
})();
