// The remote arena (ai_arena_remote, 2026-12-09): authorize, pause, resume and cancel arena runs on the PC from this
// page. The owner: "authorize doctor, smoke, individual benchmarks, or entire Arena stages remotely through Vigil".
// Nothing starts without the owner pressing Authorize and confirming the plan; the PC's --arena-lane picks the job up
// within about a minute and runs it with Vigil's own jobs first. Mounted on Tools > Vigil AI (initArenaRemote).
(function () {
  "use strict";
  var _timer = null, _tick = null, _data = null, _runs = [], _busy = false, _skew = 0;
  var ACTIVE = { authorized: 1, running: 1, paused: 1, stalled: 1 };
  var RESUMABLE = { paused: 1, stalled: 1, stopped: 1, ollama_down: 1, no_room: 1, failed: 1, doctor_failed: 1, refused: 1 };
  var CMD = { doctor: "Doctor (checks only, nothing loaded)", smoke: "Smoke test", run: "Run a stage", resume: "Resume a run" };

  function h(x) {
    return String(x == null ? "" : x).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function $(id) { return document.getElementById(id); }
  function nowS() { return Date.now() / 1000 + _skew; }
  function dur(s) {
    s = Math.max(0, Math.round(Number(s) || 0));
    if (s < 90) return s + " s";
    if (s < 5400) return Math.round(s / 60) + " min";
    return (s / 3600).toFixed(1) + " h";
  }
  function when(ts) {
    if (!ts) return "";
    try { return new Date(ts * 1000).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }); }
    catch (e) { return ""; }
  }
  function visible() { var c = $("arCard"); return !!(c && c.offsetParent !== null && !document.hidden); }

  function post(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || ("HTTP " + r.status)); return j; }); });
  }

  function laneLine(lane) {
    if (!lane || !lane.seen) {
      return '<span class="sub">The PC\'s arena lane has not been heard from. It starts with the code that added it: pc_loop pulls ' +
        'and restarts on its own within a minute of a push, between builds.</span>';
    }
    var ago = nowS() - lane.seen;
    var st = lane.online ? (lane.busy ? "busy: " + h(lane.busy) : "ready") : "not heard from for " + dur(ago);
    return '<span class="' + (lane.online ? "" : "sub") + '">PC arena lane: <b>' + st + "</b> · code " + h(lane.commit || "?") +
      " · seen " + dur(ago) + " ago</span>";
  }

  function suiteOf(name) {
    var ss = (_data && _data.suites) || [];
    for (var i = 0; i < ss.length; i++) if (ss[i].name === name) return ss[i];
    return null;
  }

  function drawForm() {
    var ss = (_data && _data.suites) || [];
    var sel = $("arSuite");
    if (!sel || sel.options.length) return;
    sel.innerHTML = ss.map(function (s) { return '<option value="' + h(s.name) + '">' + h(s.name) + "</option>"; }).join("");
    $("arCmd").innerHTML = Object.keys(CMD).map(function (k) { return '<option value="' + k + '">' + h(CMD[k]) + "</option>"; }).join("");
    formChanged();
  }

  function formChanged() {
    var s = suiteOf($("arSuite").value), cmd = $("arCmd").value;
    $("arStageRow").hidden = cmd !== "run";
    $("arRunRow").hidden = cmd !== "resume";
    if (s && cmd === "run") {
      $("arStage").innerHTML = Object.keys(s.stages).map(function (k) {
        var st = s.stages[k];
        return '<option value="' + h(k) + '">' + h(k) + " · " + st.attempts + " attempts · at most " + dur(st.worst_case_s) +
          (st.requires ? " · needs " + h(st.requires) + " first" : "") + "</option>";
      }).join("");
    }
    if (cmd === "resume") {
      var name = $("arSuite").value, seen = {}, opts = [];
      (_data.jobs || []).forEach(function (j) {
        if (j.run && j.suite === name && !seen[j.run]) { seen[j.run] = 1; opts.push([j.run, j.state]); }
      });
      _runs.forEach(function (r) {
        if (r.run && !seen[r.run] && (s && r.suite === s.suite) && r.status !== "finished") {
          seen[r.run] = 1; opts.push([r.run, r.status || "?"]);
        }
      });
      $("arRun").innerHTML = opts.length ? opts.map(function (o) {
        return '<option value="' + h(o[0]) + '">' + h(o[0]) + " (" + h(o[1]) + ")</option>";
      }).join("") : '<option value="">no unfinished run of this suite</option>';
    }
    $("arPlan").innerHTML = "";
  }

  function spec() {
    var cmd = $("arCmd").value, d = { suite: $("arSuite").value, cmd: cmd };
    if (cmd === "run") d.stage = $("arStage").value;
    if (cmd === "resume") d.run = $("arRun").value;
    return d;
  }

  function preview() {
    var d = spec(), q = Object.keys(d).map(function (k) { return k + "=" + encodeURIComponent(d[k] || ""); }).join("&");
    return fetch("/api/ai/arena/remote/plan?" + q).then(function (r) {
      return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || ("HTTP " + r.status)); return j; });
    }).then(function (j) {
      $("arPlan").innerHTML = '<p class="sub" style="margin:6px 0">' + h(j.plan) + "</p>";
      return j;
    }).catch(function (e) { $("arPlan").innerHTML = '<p class="sub">' + h(e.message) + "</p>"; throw e; });
  }

  function authorize() {
    if (_busy) return;
    preview().then(function (j) {
      // the owner's approval, in words, every time (nothing runs on a click alone)
      if (!window.confirm("Authorize this on your PC?\n\n" + j.argv.join(" ") + "\n\n" + j.plan)) return;
      _busy = true;
      return post("/api/ai/arena/remote/start", spec()).then(function () { load(); })
        .catch(function (e) { $("arPlan").innerHTML = '<p class="sub">' + h(e.message) + "</p>"; });
    }).catch(function () {}).then(function () { _busy = false; });
  }

  function act(id, action) {
    if (action === "cancel" && !window.confirm("Cancel this arena job? An attempt in flight is stopped and recorded as interrupted.")) return;
    post("/api/ai/arena/remote/control", { id: id, action: action }).then(load)
      .catch(function (e) { window.alert(e.message); });
  }

  // A model's name as the owner knows it: the last path segment (an hf.co/<org>/ pull drops its prefix) with a short
  // tag kept (gemma4:12b and gemma4:26b are different models); a long file-name tag is left to the tooltip.
  function shortModel(m) {
    var s = String(m || ""), base = s.slice(s.lastIndexOf("/") + 1), i = base.indexOf(":");
    if (i < 0) return base;
    var tag = base.slice(i + 1);
    return tag.length <= 12 ? base : base.slice(0, i);
  }

  function modelCell(m) {
    return '<span title="' + h(m) + '">' + h(shortModel(m)) + "</span>";
  }

  function summaryTable(rows) {
    if (!rows || !rows.length) return "";
    return '<div style="overflow-x:auto"><table class="small"><tr><th>Model</th><th>Budget</th><th>Prompt</th>' +
      "<th>Attempts</th><th>Natural</th><th>Forced</th><th>Failed</th><th>Interrupted</th><th>Median s</th><th>Worst s</th></tr>" +
      rows.map(function (r) {
        return "<tr><td>" + modelCell(r.model) + "</td><td>" + h(r.budget) +
          (r.budget_total ? ' <span class="sub">a step, ' + h(r.budget_total) + " the question</span>" : "") +
          "</td><td>" + h(r.prompt) +
          "</td><td>" + h(r.attempts) + "</td><td>" + h(r.self) + "</td><td>" + h(r.forced) + "</td><td>" + h(r.failed) +
          "</td><td>" + h(r.interrupted) + "</td><td>" + h(r.seconds_median == null ? "" : r.seconds_median) + "</td><td>" +
          h(r.seconds_worst == null ? "" : r.seconds_worst) + "</td></tr>";
      }).join("") + "</table></div>";
  }

  function jobCard(j, full) {
    var p = j.progress || {}, cur = p.current, shown = j.shown || j.state;
    var btn = [];
    if (j.state === "running") btn.push('<button class="track-mini" data-act="pause" data-id="' + h(j.id) + '">Pause</button>');
    if (RESUMABLE[j.state]) btn.push('<button class="track-mini" data-act="resume" data-id="' + h(j.id) + '">Resume</button>');
    if (ACTIVE[j.state] || j.state in RESUMABLE) btn.push('<button class="track-mini" data-act="cancel" data-id="' + h(j.id) + '">Cancel</button>');
    var lines = ['<div class="row-between"><b>' + h(j.argv.slice(1).join(" ")) + "</b> <span>" + btn.join(" ") + "</span></div>",
      '<div class="sub">' + h(j.suite) + " · " + h(shown) + (j.run ? " · run " + h(j.run) : "") + " · authorized " + h(when(j.created)) +
      (j.recoveries ? " · taken back after " + j.recoveries + " restart" + (j.recoveries === 1 ? "" : "s") : "") + "</div>"];
    if (j.state === "authorized") lines.push('<div class="sub">Waiting for the PC to pick it up (it expires if the PC does not within 2 h).</div>');
    if (j.state === "running") {
      if (p.planned != null) lines.push("<div>" + h(p.settled || 0) + " of " + h(p.planned) + " attempts settled" +
        (p.outcomes ? " · " + Object.keys(p.outcomes).map(function (k) { return h(k) + " " + h(p.outcomes[k]); }).join(", ") : "") + "</div>");
      else lines.push('<div class="sub">' + (p.phase === "doctor" || j.cmd === "doctor" ? "Running the doctor…" : "Starting (the doctor runs first)…") + "</div>");
      if (cur && cur.model) lines.push("<div>Now: <b>" + modelCell(cur.model) + "</b> · budget " + h(cur.budget) +
        " · " + h(cur.prompt) + " · seed " + h(cur.seed) + ' · <span data-since="' + h(cur.started) + '"></span></div>');
      if (p.last && p.last.key) lines.push('<div class="sub">Last: ' + h(p.last.outcome) + (p.last.seconds != null ? " in " + h(p.last.seconds) + " s" : "") + "</div>");
      if (j.beat) lines.push('<div class="sub">PC last reported <span data-ago="' + h(j.beat) + '"></span> ago.</div>');
    }
    if (j.result) {
      lines.push('<div class="sub">Ended: ' + h(j.result.why) + (j.result.error ? " (" + h(j.result.error) + ")" : "") + " · " + h(when(j.ended)) + "</div>");
      if (full) lines.push(summaryTable(j.result.summary));
    }
    if (full && j.log && j.log.length) {
      lines.push('<details style="margin-top:6px"><summary class="sub">The PC\'s log (last ' + Math.min(80, j.log.length) + " lines)</summary>" +
        '<pre style="white-space:pre-wrap;font-size:0.78rem;max-height:320px;overflow:auto">' + h(j.log.slice(-80).join("\n")) + "</pre></details>");
    }
    return '<div style="border:1px solid var(--border);border-radius:8px;padding:8px;margin:6px 0">' + lines.join("") + "</div>";
  }

  function draw() {
    if (!_data) return;
    $("arLane").innerHTML = laneLine(_data.lane);
    drawForm();
    var jobs = _data.jobs || [], act = jobs.filter(function (j) { return ACTIVE[j.state]; });
    $("arActive").innerHTML = act.length ? act.map(function (j) { return jobCard(j, true); }).join("") :
      '<p class="sub">No arena job is active. Authorize one above; nothing runs until you do.</p>';
    var past = jobs.filter(function (j) { return !ACTIVE[j.state]; }).slice(0, 8);
    $("arPast").innerHTML = past.length ? "<details><summary class=\"sub\">Recent jobs (" + past.length + ")</summary>" +
      past.map(function (j) { return jobCard(j, true); }).join("") + "</details>" : "";
    $("arAuth").disabled = act.length > 0;
    ticks();
  }

  function ticks() {
    var t = nowS();
    Array.prototype.forEach.call(document.querySelectorAll("#arCard [data-since]"), function (el) {
      var s = Number(el.getAttribute("data-since"));
      el.textContent = s ? dur(t - s) + " into this attempt" : "";
    });
    Array.prototype.forEach.call(document.querySelectorAll("#arCard [data-ago]"), function (el) {
      el.textContent = dur(t - Number(el.getAttribute("data-ago")));
    });
  }

  function load() {
    var first = !(_data && _data.suites);
    return fetch("/api/ai/arena/remote" + (first ? "?suites=1" : "")).then(function (r) { return r.json(); }).then(function (j) {
      if (j.error) throw new Error(j.error);
      if (!first) j.suites = _data.suites;
      if (j.now) _skew = j.now - Date.now() / 1000;
      _data = j;
      draw();
      schedule();
    }).catch(function (e) {
      $("arLane").innerHTML = '<span class="sub">The remote arena could not be read (' + h(e.message) + ").</span>";
      schedule();
    });
  }

  function schedule() {
    clearTimeout(_timer);
    var active = ((_data && _data.jobs) || []).some(function (j) { return ACTIVE[j.state]; });
    _timer = setTimeout(function () { if (visible()) load(); else schedule(); }, active ? 5000 : 30000);
  }

  window.initArenaRemote = function () {
    if (!$("arCard")) return;
    if (!$("arCard").getAttribute("data-wired")) {
      $("arCard").setAttribute("data-wired", "1");
      $("arSuite").addEventListener("change", formChanged);
      $("arCmd").addEventListener("change", formChanged);
      $("arPreview").addEventListener("click", function () { preview().catch(function () {}); });
      $("arAuth").addEventListener("click", authorize);
      $("arCard").addEventListener("click", function (ev) {
        var b = ev.target.closest("button[data-act]");
        if (b) act(b.getAttribute("data-id"), b.getAttribute("data-act"));
      });
      fetch("/api/ai/arena").then(function (r) { return r.json(); }).then(function (j) { _runs = j.runs || []; })
        .catch(function () {});
      clearInterval(_tick);
      _tick = setInterval(function () { if (visible()) ticks(); }, 1000);
      document.addEventListener("visibilitychange", function () { if (!document.hidden && visible()) load(); });
    }
    load();
  };
})();
