// Vigil AI's page (AI-D/AI-E of research/reports/vigil_ai_plan.md, 2026-12-08). The owner types a question; the site
// QUEUES it (/api/ai/ask) and the PC's --ai lane answers it with the local model, whose tools read only this site's own
// data. This page shows the answer as the PC posted it: the grounded text (a sentence holding a figure the model was not
// shown was REMOVED before it got here; the page is told how many, never their words -- the owner: "block or remove
// them"), which tools it read, the model and the time. Display only: nothing here can bet, enter, order or change a
// setting, and neither can the model.
//
// The owner's resource rules (2026-12-08) show here too: the indicator says whether the PC is free, answering, running
// Vigil's own simulations (which always come first) or waiting for memory; the model list is ONLY the PC's approved
// models (vigil-pc.cfg), installed and through their JSON check -- the others are listed, greyed, with the reason; a
// question runs on exactly the model picked, never another.
(function () {
  "use strict";
  var LAST = "vigil.aiLast";           // the last question's id: a reload brings its answer back (kept six hours)
  var PICK = "vigil.aiModel";          // the model picked last
  var _gen = 0;                        // only the latest question's polling may draw
  var _jid = null;
  var _wired = false;
  var _statusTimer = null;
  var STATUS = {
    queued: "Waiting for the PC to pick it up",
    running: "The PC has it",
    done: "Answered",
    failed: "Not answered",
    expired: "Not answered",
    cancelled: "Cancelled",
    unknown: "No such question (answers are kept six hours)"
  };
  var LANE = {
    idle: ["on", "PC available"],
    answering: ["busy", "Answering a question"],
    simulations: ["busy", "Running Vigil's simulations (questions wait; they come first)"],
    waiting_resources: ["wait", "Waiting for memory to free up"],
    checking: ["busy", "Checking a model's JSON"],
    benchmarking: ["busy", "Benchmarking a model"],
    probing: ["busy", "Probing a model's compatibility"]
  };
  // why Vigil stopped a model's thinking and asked for the answer at once (ai_reasoning)
  var CUT = {
    budget: "its thinking reached the budget",
    replan: "it had settled on its answer and kept deliberating",
    loop: "its reasoning was repeating itself",
    answer_cap: "its answer passed the length limit",
    length: "it reached the output limit"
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
  function gb(x) { return x == null ? "?" : Number(x).toFixed(1) + " GB"; }
  function mins(s) { s = Number(s) || 0; return s >= 120 ? Math.round(s / 60) + " min" : s + " s"; }

  // ---- the resource indicator ------------------------------------------------------------------------------------
  function drawStatus(st) {
    var lane = st.lane || {};
    var off = !st.fresh;
    var row = off ? ["off", "PC not heard from" + (st.heard_s != null ? " for " + mins(st.heard_s) : "") +
                     " (questions wait for it, then expire)"] : (LANE[lane.state] || ["busy", String(lane.state || "")]);
    var res = lane.resources || {};
    var ram = res.ram, vram = res.vram;
    var loaded = (res.loaded || []).map(function (m) { return h(m.name); }).join(", ");
    var acts = (lane.activity || []).map(function (a) { return h(a.label); }).join("; ");
    var q = st.queue || {};
    $("aiLight").innerHTML = '<span class="badge ' + (row[0] === "on" ? "yes" : row[0] === "off" ? "no" : "hold") +
      '">' + h(row[1]) + "</span>" + (lane.detail && !off ? ' <span class="sub">' + h(lane.detail) + "</span>" : "") +
      '<p class="sub" style="margin:4px 0 0">' +
      (ram ? "RAM free " + gb(ram.avail_gb) + " of " + gb(ram.total_gb) : "RAM unreadable") + " · " +
      (vram ? "VRAM free " + gb(vram.free_gb) + " of " + gb(vram.total_gb) : "VRAM unreadable") +
      (loaded ? " · loaded: " + loaded : " · no model loaded") +
      (acts ? " · Vigil running: " + acts : "") +
      " · " + (q.queued || 0) + " waiting, " + (q.running || 0) + " running" + "</p>";
    drawModels(lane.models || [], lane.default);
  }

  function drawModels(models, dflt) {
    var sel = $("aiModel");
    var keep = sel.value || recall(PICK) || dflt || "";
    sel.innerHTML = models.length ? models.map(function (m) {
      var tag = (m.experimental ? "🧪 experimental · " : "") + h(m.label) + " — " + h(m.name) + " (up to " +
        mins(m.timeout_s) + (m.reasoning ? ", reasoning" : "") + ")";
      return '<option value="' + h(m.name) + '"' + (m.eligible ? "" : " disabled") + ">" + tag +
        (m.eligible ? "" : " — " + h(m.why || "not available")) + "</option>";
    }).join("") : '<option value="">No models reported by the PC yet</option>';
    var ok = models.filter(function (m) { return m.eligible; }).map(function (m) { return m.name; });
    sel.value = ok.indexOf(keep) >= 0 ? keep : (ok.indexOf(dflt) >= 0 ? dflt : (ok[0] || ""));
    drawCheckEvidence(sel, models);
  }

  // what a model left out of the list sent on its failing JSON-check turns (the check's own prompts, never a question
  // of the owner's) and how its reasoning ended -- the evidence to judge it by, not a verdict
  function drawCheckEvidence(sel, models) {
    var box = $("aiModelWhy");
    if (!box) {
      box = document.createElement("div");
      box.id = "aiModelWhy";
      sel.parentNode.insertBefore(box, sel.nextSibling);
    }
    var parts = models.filter(function (m) { return (m.check_failed || []).length; }).map(function (m) {
      var turns = m.check_failed.map(function (t) {
        var sent = t.action === "tool" ? "asked for the tool <code>" + h(t.tool || "?") + "</code>" +
          (t.args ? " with " + h(t.args) : "") : t.action === "answer" ? "answered: “" + h(t.text || "") + "”" :
          h(t.why || "no step");
        // "args": the sixth turn (2026-12-11), the calculator asked for WITH its inputs
        var want = t.want === "args" ? "the calculator with its inputs" : (t.want || "?");
        return "<li><b>“" + h(t.q || "") + "”</b> (wanted " + h(want) + "): " + sent +
          (t.why ? ' <span class="sub">— ' + h(t.why) + "</span>" : "") +
          (t.thinking_tail ? '<br><span class="sub">its reasoning ended: “…' + h(t.thinking_tail) + "”</span>" : "") +
          "</li>";
      }).join("");
      return "<details><summary>Why " + h(m.label) + " is not offered (its JSON check)</summary><ul>" + turns +
        "</ul></details>";
    });
    box.innerHTML = parts.join("");
    box.style.display = parts.length ? "" : "none";
  }

  function loadStatus() {
    fetch("/api/ai/status").then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(drawStatus).catch(function (err) {
      $("aiLight").innerHTML = '<span class="badge no">status unreadable (' + h(err && err.message) + ")</span>";
    });
  }

  function statusLoop() {
    if (_statusTimer) clearInterval(_statusTimer);
    _statusTimer = setInterval(function () { if (!document.hidden) loadStatus(); }, 15000);
  }

  // ---- a question ------------------------------------------------------------------------------------------------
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
    var calcs = r.calcs || [];
    if (calcs.length) {
      // every calculation Vigil's calculator made for this answer (ai_calc): what, from what, the result's kind --
      // the inputs' sources are the provenance the owner asked for ("retrieved", "your question", an earlier one)
      parts.push('<details class="aiFold"><summary>Calculated by Vigil (' + calcs.length + ")</summary><ul>" +
        calcs.map(function (c) {
          var ins = Object.keys(c.inputs || {}).filter(function (k) {
            var p = c.inputs[k] || {};
            return p.kind !== "default" && p.kind !== "setting";
          }).map(function (k) {
            var p = c.inputs[k] || {};
            var from = Array.isArray(p.from) ? p.from.join(", ") : (p.from || p.kind || "?");
            return h(k) + " = " + h(p.value) + " <span class=\"sub\">(" + h(p.kind === "question" ? "your question" :
              p.kind === "assumed" ? "assumed: " + (p.why || "") : p.kind === "hypothetical" ? "hypothetical" : from) +
              (p.rounded ? ", rounded" : "") + ")</span>";
          }).join("; ");
          var used = (r.calc_used || []).indexOf(c.id) >= 0;
          return "<li>" + (c.kind === "hypothetical" ? '<span class="badge no">hypothetical</span> ' : "") +
            h(c.summary || c.op) + (ins ? "<br><span class=\"sub\">" + ins + "</span>" : "") +
            (used ? "" : ' <span class="sub">(not quoted in the answer)</span>') + "</li>";
        }).join("") + "</ul></details>");
    }
    var u = r.usage;
    if (u && (u.thinking_tokens || u.forced)) {
      var calls = u.calls || [];
      var cut = (u.cuts || [])[0];
      var pr = calls.reduce(function (a, c) {
        return {t: a.t + (Number(c.prompt_tokens) || 0), c: a.c + (Number(c.prompt_cached) || 0)};
      }, {t: 0, c: 0});
      var load = calls.reduce(function (a, c) { return a + (Number(c.load_ms) || 0); }, 0);
      // the thinking count is Vigil's STREAMED estimate (one chunk = one token); Ollama's own count is exact but only a
      // call that finished carries it -- each is named as what it is (the owner: "Do not present estimates as exact")
      var bits = ["Thinking \u2248" + Number(u.thinking_tokens || 0).toLocaleString() + " tokens (streamed estimate)"];
      if (u.generated_exact != null) bits.push(Number(u.generated_exact).toLocaleString() +
        " generated (Ollama's exact count" + (u.calls_without_exact ? ", " + u.calls_without_exact +
        " stopped call" + (u.calls_without_exact === 1 ? "" : "s") + " not counted" : "") + ")");
      if (u.forced) bits.push("answer forced: " + h(CUT[cut && cut.cut] || (cut && cut.cut) || "stopped"));
      if (pr.t || pr.c) bits.push("prompt " + (pr.t + pr.c).toLocaleString() + " tokens, " + pr.c.toLocaleString() +
                                  " from the cache");
      if (load > 1000) bits.push("model load " + (load / 1000).toFixed(1) + " s");
      parts.push('<p class="sub" style="margin:6px 0 0">' + bits.join(" · ") + "</p>");
    }
    var meta = [];
    if (r.model) meta.push(h(r.model));
    if (r.turns != null) meta.push(h(r.turns) + " turn" + (r.turns === 1 ? "" : "s"));
    if (r.ms != null) meta.push((r.ms / 1000).toFixed(1) + " s");
    if (r.error) meta.push('<span class="badge no">' + h(r.error) + "</span>");
    if (meta.length) parts.push('<p class="sub" style="margin:6px 0 0">' + meta.join(" · ") + "</p>");
    return parts.join("");
  }

  function phaseLine(j) {
    if (j.status === "running" && j.phase === "waiting_resources") return "Waiting for memory: " + (j.detail || "");
    if (j.status === "running" && j.phase === "answering") return "Answering on " + (j.model || "the PC's default");
    if (j.status === "queued" && j.note) return j.note;
    if (j.status === "queued") return "Waiting for the PC" + (j.model ? " (" + j.model + ")" : "");
    return "";
  }

  function draw(j) {
    var st = j.status || "unknown";
    var busy = st === "queued" || st === "running";
    var line = phaseLine(j);
    $("aiStatus").innerHTML = "<b>" + h(STATUS[st] || st) + "</b>" +
      (line ? ' <span class="sub">' + h(line) + "</span>" : "") +
      (j.question ? '<p class="sub" style="margin:4px 0 0">' + h(j.question) + "</p>" : "");
    $("aiCancel").hidden = !busy;
    $("aiAnswer").innerHTML = j.result ? drawAnswer(j) : (j.error && !busy ? '<p class="sub">' + h(j.error) + "</p>" : "");
    return busy;
  }

  function poll(jid, gen, until) {
    if (gen !== _gen) return;
    // the server says how long it could still be waiting on this question (its model's own time limit included)
    var live = function () { return !until || Date.now() / 1000 < until + 30; };
    fetch("/api/ai/job?id=" + encodeURIComponent(jid)).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);   // a server error is not "no such question": look again
      return r.json();
    }).then(function (j) {
      if (gen !== _gen) return;
      if (j.poll_until) until = j.poll_until;
      if (draw(j) && live()) setTimeout(function () { poll(jid, gen, until); }, document.hidden ? 6000 : 2000);
    }).catch(function () {
      if (gen === _gen && live()) setTimeout(function () { poll(jid, gen, until); }, 6000);
    });
  }

  function ask(q) {
    q = String(q || "").trim();
    if (!q) return;
    var gen = ++_gen;
    var model = $("aiModel").value || null;
    if (model) store(PICK, model);
    $("aiAsk").disabled = true;
    $("aiStatus").innerHTML = "<b>Sending…</b>";
    $("aiAnswer").innerHTML = "";
    fetch("/api/ai/ask", {method: "POST", headers: {"Content-Type": "application/json"},
                          body: JSON.stringify({question: q, model: model, context: {page: "ai"}})})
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
        draw({status: "queued", question: q, model: x.j.model});
        poll(_jid, gen, null);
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
      .then(function () { var gen = ++_gen; poll(jid, gen, null); })
      .catch(function () { /* the next look shows where it stands */ });
  }

  // ---- the benchmark ---------------------------------------------------------------------------------------------
  function loadBench() {
    fetch("/api/ai/bench").then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (d) {
      var latest = {}, probes = {};
      (d.runs || []).forEach(function (run) {
        if (!run || !run.model) return;
        if ((run.metrics || {}).kind === "probe") probes[run.model] = run; else latest[run.model] = run;
      });
      drawProbes(probes);
      var names = Object.keys(latest);
      if (!names.length) { $("aiBench").innerHTML = '<p class="sub">No benchmark yet: the PC runs one for each model ' +
        "after its JSON check, when it is free.</p>"; return; }
      var pct = function (x) { return x == null ? "?" : Math.round(x * 100) + "%"; };
      $("aiBench").innerHTML = '<div style="overflow-x:auto"><table class="small"><thead><tr><th>Model</th>' +
        "<th>Workflow picked</th><th>Verdict right</th><th>Research complete</th><th>Removed</th><th>Median</th>" +
        "<th>Slowest</th><th>Peak RAM</th><th>Peak VRAM</th></tr></thead><tbody>" + names.map(function (n) {
          var m = latest[n].metrics || {};
          return "<tr><td>" + h(n) + "</td><td>" + pct(m.workflow_selection) + "</td><td>" + pct(m.verdict_correct) +
            "</td><td>" + pct(m.research_completeness) + "</td><td>" + h(m.unsupported_removed) + " (" +
            pct(m.unsupported_share) + ")</td><td>" + h(m.response_median_s) + " s</td><td>" + h(m.response_max_s) +
            " s</td><td>" + gb(m.peak_ram_gb) + "</td><td>" + gb(m.peak_vram_gb) + "</td></tr>";
        }).join("") + "</tbody></table></div>" +
        '<p class="sub" style="margin:6px 0 0">The same frozen questions on the same frozen data for every model. ' +
        "The verdict checks are word rules (approximate); the answers are kept with each run.</p>";
    }).catch(function () { $("aiBench").innerHTML = '<p class="sub">The benchmark could not be read.</p>'; });
  }

  // ---- the compatibility probe (ai_probe: `python pc_worker.py --ai-probe <model>`) -------------------------------
  function drawProbes(probes) {
    var el = $("aiProbe");
    if (!el) return;
    var names = Object.keys(probes);
    if (!names.length) { el.innerHTML = '<p class="sub">No probe yet. An experimental model is offered only after ' +
      "its probe passes: run <code>python pc_worker.py --ai-probe &lt;model&gt;</code> on the PC.</p>"; return; }
    el.innerHTML = names.map(function (n) {
      var run = probes[n], m = run.metrics || {};
      var tr = m.transition || {};
      var rows = Object.keys(tr).map(function (b) {
        var t = tr[b];
        return "<tr><td>" + h(b) + "</td><td>" + h(t.self_finished) + "</td><td>" + h(t.forced_answered) + "</td><td>" +
          (t.no_answer ? '<span class="badge no">' + h(t.no_answer) + "</span>" : "0") + "</td><td>" + h(t.attempts) +
          "</td><td>" + h(t.thinking_median) + "</td><td>" + h(t.seconds_median) + " s / " + h(t.seconds_worst) +
          " s</td></tr>";
      }).join("");
      var share = m.gpu_share == null ? "?" : Math.round(m.gpu_share * 100) + "%";
      return '<div style="margin:0 0 10px"><b>' + h(n) + "</b> " + (run.ok ? '<span class="badge ok">compatible</span>'
        : '<span class="badge no">not compatible</span>') + '<p class="sub" style="margin:4px 0">' +
        "On the GPU " + share + " · loaded " + gb(m.loaded_gb) + " (context cache " + gb(m.kv_gb_measured) + ")" +
        " · cold load " + h(m.load_cold_s) + " s · long prompt " + h(m.prompt_rate_long) + " tokens/s" +
        " · repeat from cache " + (m.cached_share_repeat == null ? "?" : Math.round(m.cached_share_repeat * 100) + "%") +
        " · generation " + h(m.gen_rate) + " tokens/s</p>" +
        ((run.failures || []).length ? '<p class="sub" style="margin:4px 0">Failed: ' + (run.failures || []).map(h).join("; ") +
          "</p>" : "") + ((run.warnings || []).length ? '<details class="aiFold"><summary>' + run.warnings.length +
          " warning" + (run.warnings.length === 1 ? "" : "s") + "</summary><ul>" + run.warnings.map(function (w) {
            return "<li>" + h(w) + "</li>"; }).join("") + "</ul></details>" : "") +
        (rows ? '<div style="overflow-x:auto"><table class="small"><thead><tr><th>Thinking budget</th>' +
          "<th>Finished alone</th><th>Forced, answered</th><th>No answer</th><th>Attempts</th><th>Thinking (median)</th>" +
          "<th>Time median / worst</th></tr></thead><tbody>" + rows + "</tbody></table></div>" : "") + "</div>";
    }).join("") + '<p class="sub" style="margin:6px 0 0">The transition test: the arena question at each thinking ' +
      "budget, three seeded attempts. A model must answer every attempt at its configured budget; an attempt with no " +
      "answer is a failure, never averaged away.</p>";
  }

  window.initVigilAI = function () {
    if (!_wired) {
      _wired = true;
      $("aiAsk").addEventListener("click", function () { ask($("aiQ").value); });
      $("aiQ").addEventListener("keydown", function (e) {
        if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) ask($("aiQ").value);
      });
      $("aiCancel").addEventListener("click", cancel);
      $("aiModel").addEventListener("change", function () { store(PICK, $("aiModel").value); });
      document.querySelectorAll("#aiStarters [data-q]").forEach(function (b) {
        b.addEventListener("click", function () { $("aiQ").value = b.dataset.q; ask(b.dataset.q); });
      });
      document.addEventListener("visibilitychange", function () { if (!document.hidden) loadStatus(); });
    }
    loadStatus();
    statusLoop();
    loadBench();
    var last = recall(LAST);
    if (last && !_jid) {
      _jid = last;
      var gen = ++_gen;
      poll(last, gen, null);
    }
  };
})();
