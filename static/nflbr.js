// The NFL Battle Royale draft board (2026-12-02; nfl_br.py, research/reports/dk_battle_royale_build.md).
// DraftKings' Battle Royale: a live snake draft in a pod, 30 seconds a pick, seven rounds (QB, RB, WR, WR, TE,
// FLEX + one bench), best ball -- the six starters are picked from the seven after the games -- players from at
// least two NFL teams, every pod ranked on one leaderboard.
//
// NOTHING HERE READS OR DRIVES DRAFTKINGS' DRAFT ROOM (its terms bar automated interaction): the owner TYPES every
// pick of his pod -- his and the others' -- and the page fetches only Vigil's own /api/nfl/br/ route. Every
// number is computed HERE, from the week's table of JOINT simulated worlds (a 30-second clock does not fit a server
// round trip). No inline handlers; every table string escaped.
const _br = { table: null, pool: [], byName: new Map(), n: 0, scale: 50, st: null, key: "", reco: null, grade: null, ms: 0,
  loading: false, err: "", posF: "", unlisted: null, msg: "" };
const BR_POS = ["QB", "RB", "WR", "TE"];
const BR_ROUNDS = 7;
const BR_K = 12;          // candidates rolled out past the immediate screen (plus the 3 best by mean a position)
const BR_SUB = 500;       // worlds the simulated later picks of yours are chosen on
const BR_MINE_TOP = 12;   // ... among the 12 best by mean left who fit
const BR_GRADE_TOP = 40;  // the grader's best choice left: of the 40 best by mean who fit (the best gain sits there)
const _BR_SPOTS = [["QB"], ["RB"], ["WR"], ["WR"], ["TE"], ["RB", "WR", "TE"], ["QB", "RB", "WR", "TE"]];

function brEsc(x) {
  return String(x == null ? "" : x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function _brF(x, d) { return x == null || !isFinite(x) ? "-" : Number(x).toFixed(d == null ? 1 : d); }

// ---- pure functions (the guards run these under node) ------------------------------------------------------
// One player's worlds: base64 of little-endian int16, DraftKings points x scale.
function brDecode(b64) {
  const s = atob(b64);
  const dv = new DataView(new ArrayBuffer(s.length));
  for (let i = 0; i < s.length; i++) dv.setUint8(i, s.charCodeAt(i));
  const out = new Int16Array(s.length >> 1);
  for (let i = 0; i < out.length; i++) out[i] = dv.getInt16(2 * i, true);
  return out;
}
// The seat (1..pod) on the clock at overall pick k (0-based): a snake, reversing every round.
function brSeat(k, pod) { const r = Math.floor(k / pod), i = k % pod; return r % 2 === 0 ? i + 1 : pod - i; }
// Can these positions sit in QB, RB, WR, WR, TE, FLEX (RB/WR/TE) and one bench (any)? Exact matching.
function brFits(positions) {
  if (positions.length > 7 || positions.some((p) => !BR_POS.includes(p))) return false;
  const used = new Array(7).fill(false);
  const place = (i) => {
    if (i === positions.length) return true;
    for (let j = 0; j < 7; j++) {
      if (!used[j] && _BR_SPOTS[j].includes(positions[i])) {
        used[j] = true;
        if (place(i + 1)) return true;
        used[j] = false;
      }
    }
    return false;
  };
  return place(0);
}
// DraftKings' rule: players from at least two NFL teams, or the lineup is void.
function brTwoTeams(teams) { return new Set(teams.filter(Boolean)).size >= 2; }
// May this roster draft p? His position must still fit, and a seventh man must bring a second team.
function brCanAdd(roster, p) {
  if (roster.length >= BR_ROUNDS || !BR_POS.includes(p.pos)) return false;
  if (!brFits(roster.map((x) => x.pos).concat([p.pos]))) return false;
  if (roster.length === BR_ROUNDS - 1 && !brTwoTeams(roster.map((x) => x.team).concat([p.team]))) return false;
  return true;
}
function _brV(p, i) { return p.w ? p.w[i] : 0; }
function brGroups(R) {
  const g = { QB: [], RB: [], WR: [], TE: [] };
  R.forEach((p, j) => { if (g[p.pos]) g[p.pos].push(j); });
  return g;
}
// The best six in world i (scale units): the best QB, RB and TE, the best two WRs, FLEX the best RB / WR / TE
// left; an empty slot 0 -- nfl_br.best_six, held against a brute force (guard BR1).
function brBestSixAt(R, g, i) {
  let tot = 0, flex = -Infinity, any = false;
  if (g.QB.length) { let m = -Infinity; for (const j of g.QB) { const v = _brV(R[j], i); if (v > m) m = v; } tot += m; }
  for (const pos of ["RB", "TE"]) {
    const ix = g[pos];
    if (!ix.length) continue;
    let a = -Infinity, b = -Infinity;
    for (const j of ix) { const v = _brV(R[j], i); if (v > a) { b = a; a = v; } else if (v > b) b = v; }
    tot += a;
    if (ix.length > 1) { any = true; if (b > flex) flex = b; }
  }
  const wx = g.WR;
  if (wx.length) {
    let a = -Infinity, b = -Infinity, c = -Infinity;
    for (const j of wx) {
      const v = _brV(R[j], i);
      if (v > a) { c = b; b = a; a = v; } else if (v > b) { c = b; b = v; } else if (v > c) c = v;
    }
    tot += a;
    if (wx.length > 1) tot += b;
    if (wx.length > 2) { any = true; if (c > flex) flex = c; }
  }
  return any ? tot + flex : tot;
}
function brBestSixVec(R, n) {
  const g = brGroups(R), out = new Int32Array(n);
  for (let i = 0; i < n; i++) out[i] = brBestSixAt(R, g, i);
  return out;
}
// Which roster indices start in world i (the same rule; ties to the first drafted).
function brChosenAt(R, i) {
  const g = brGroups(R), ch = [], left = [];
  const top = (ix, k) => {
    const s = ix.slice().sort((x, y) => _brV(R[y], i) - _brV(R[x], i) || x - y);
    s.slice(0, k).forEach((j) => ch.push(j));
    return s.slice(k);
  };
  top(g.QB, 1);
  left.push(...top(g.RB, 1), ...top(g.WR, 2), ...top(g.TE, 1));
  if (left.length) ch.push(left.sort((x, y) => _brV(R[y], i) - _brV(R[x], i) || x - y)[0]);
  return ch;
}
// mean / median / p90 / p95 of a vector of scale units, in points (numpy's linear quantile).
function brStats(vec, scale) {
  const n = vec.length;
  if (!n) return { mean: null, median: null, p90: null, p95: null };
  const s = Float64Array.from(vec).sort();
  let sum = 0;
  for (let i = 0; i < n; i++) sum += vec[i];
  const q = (p) => { const h = (n - 1) * p, lo = Math.floor(h), hi = Math.min(n - 1, lo + 1); return s[lo] + (h - lo) * (s[hi] - s[lo]); };
  return { mean: sum / n / scale, median: q(0.5) / scale, p90: q(0.9) / scale, p95: q(0.95) / scale };
}
// THE STATED RULE for every other seat: the best player left by mean who still fits his roster (and brings a
// second team on his seventh pick). Not a model of real drafters.
function brRulePick(avail, roster) {
  for (const p of avail) if (brCanAdd(roster, p)) return p;
  return null;
}
// Your own later picks in the simulation: of the BR_MINE_TOP best by mean left who fit, the one that adds most to
// your objective over the first `sub` worlds.
function _brMinePick(avail, roster, o) {
  const opts = [];
  for (const p of avail) { if (brCanAdd(roster, p)) opts.push(p); if (opts.length >= (o.mineTop || BR_MINE_TOP)) break; }
  let best = null, bv = -Infinity;
  for (const p of opts) {
    const v = brStats(brBestSixVec(roster.concat([p]), Math.min(o.sub || BR_SUB, o.n)), o.scale)[o.objective];
    if (v > bv) { bv = v; best = p; }
  }
  return best;
}
function _brDrop(avail, p) { const i = avail.indexOf(p); if (i >= 0) avail.splice(i, 1); }
// The recommendation. o: {pool: the contest's players sorted by mean (each {name,pos,team,game,mean,w}),
// picks: every pick so far in order ({name,pos,team,w}), pod, seat, n, scale, objective "p90" | "mean"}.
// Uses ONLY players not yet drafted (guard BR4).
function brRecommend(o) {
  const total = o.pod * BR_ROUNDS;
  const taken = new Set(o.picks.map((p) => p.name));
  const rosters = {};
  for (let s = 1; s <= o.pod; s++) rosters[s] = [];
  o.picks.forEach((p, k) => rosters[brSeat(k, o.pod)].push(p));
  const avail = o.pool.filter((p) => !taken.has(p.name));
  let k = o.picks.length;
  const ahead = [];
  while (k < total && brSeat(k, o.pod) !== o.seat) {
    const s = brSeat(k, o.pod), p = brRulePick(avail, rosters[s]);
    if (p) { _brDrop(avail, p); rosters[s].push(p); ahead.push({ k, seat: s, name: p.name, pos: p.pos }); }
    k++;
  }
  if (k >= total || rosters[o.seat].length >= BR_ROUNDS) return { done: true, ahead, cands: [] };
  const kMine = k, mine = rosters[o.seat], n = o.n;
  const base = brStats(brBestSixVec(mine, n), o.scale);
  const fit = avail.filter((p) => brCanAdd(mine, p));
  const screened = fit.map((c) => ({ p: c, now: brStats(brBestSixVec(mine.concat([c]), n), o.scale) }));
  screened.sort((a, b) => b.now[o.objective] - a.now[o.objective] || b.p.mean - a.p.mean);
  const pick = new Set(screened.slice(0, o.K || BR_K));
  for (const pos of BR_POS) screened.filter((x) => x.p.pos === pos).sort((a, b) => b.p.mean - a.p.mean).slice(0, 3).forEach((x) => pick.add(x));
  const rankMean = new Map(avail.map((p, i) => [p.name, i + 1]));
  const cands = [];
  for (const x of pick) {
    const c = x.p, av = avail.slice(), R = {};
    _brDrop(av, c);
    for (let s = 1; s <= o.pod; s++) R[s] = rosters[s].slice();
    R[o.seat].push(c);
    let next = null, nextBest = null, othersTook = 0;
    for (let j = kMine + 1; j < total; j++) {
      const s = brSeat(j, o.pod);
      if (s === o.seat) {
        if (next === null) { next = j; nextBest = av.find((p) => p.pos === c.pos) || null; }
        const p = _brMinePick(av, R[s], o);
        if (p) { _brDrop(av, p); R[s].push(p); }
      } else {
        const p = brRulePick(av, R[s]);
        if (p) { if (next === null && p.pos === c.pos) othersTook++; _brDrop(av, p); R[s].push(p); }
      }
    }
    const fin = brStats(brBestSixVec(R[o.seat], n), o.scale);
    cands.push({ name: c.name, pos: c.pos, team: c.team, game: c.game, mean: c.mean, p90: c.p90, now: x.now,
      gain: { mean: x.now.mean - base.mean, p90: x.now.p90 - base.p90 }, final: fin,
      finalRoster: R[o.seat].map((p) => p.name), next, nextBest: nextBest ? { name: nextBest.name, mean: nextBest.mean } : null,
      othersTook, rankMean: rankMean.get(c.name),
      stack: mine.filter((p) => p.team && p.team === c.team).map((p) => p.name),
      sameGame: mine.filter((p) => p.game && p.game === c.game && p.team !== c.team).map((p) => p.name) });
  }
  cands.sort((a, b) => b.final[o.objective] - a.final[o.objective] || b.final.mean - a.final.mean);
  return { done: false, kMine, ahead, base, cands, fit: fit.length, left: avail.length };
}
// The finished (or current) roster: its best six over every world, and each man's share of worlds in the six.
function brRosterSummary(R, n, scale) {
  const st = brStats(brBestSixVec(R, n), scale);
  const inSix = R.map(() => 0);
  if (R.length) for (let i = 0; i < n; i++) for (const j of brChosenAt(R, i)) inSix[j]++;
  return { stats: st, inSix: inSix.map((c) => (n ? c / n : 0)), valid: brTwoTeams(R.map((p) => p.team)),
    fits: brFits(R.map((p) => p.pos)) };
}

// The draft's grade (the owner, 2026-12-06: "a quick grader -- who picked best"). Every seat's best six is scored on
// the SAME joint worlds -- each world is one simulated week for every team at once -- so each team's finish in the
// pod is read world by world: the share of simulated weeks it scored most (a tie split evenly), its average finish
// and the share it scored least. Beside it each seat's COSTLIEST PICK: the one that added least to that team's own
// best six (its mean, over BR_SUB worlds) against the best choice still on the board in the ticked games -- of the
// BR_GRADE_TOP best by mean who fitted the roster -- at that moment. Judged at the moment, not over the rest of the
// draft. A first version ranked picks by the player's mean alone, and nearly every "reach" read "a quarterback was
// left" (quarterbacks score the most) even for a team that already had one, where a second adds only bench value.
// MODELED: the real ranking is the games'. o: {picks (objects: name, pos, team, mean, w), pod, n, scale, pool (the
// contest's players sorted by mean)}.
function brGrade(o) {
  const R = {}, vecs = {};
  for (let s = 1; s <= o.pod; s++) R[s] = [];
  o.picks.forEach((p, k) => R[brSeat(k, o.pod)].push(p));
  for (let s = 1; s <= o.pod; s++) vecs[s] = brBestSixVec(R[s], o.n);
  const first = new Array(o.pod + 1).fill(0), fin = new Array(o.pod + 1).fill(0), last = new Array(o.pod + 1).fill(0);
  for (let i = 0; i < o.n; i++) {
    for (let s = 1; s <= o.pod; s++) {
      const v = vecs[s][i];
      let above = 0, below = 0, tied = 0;
      for (let t = 1; t <= o.pod; t++) {
        if (t === s) continue;
        const u = vecs[t][i];
        if (u > v) above++; else if (u < v) below++; else tied++;
      }
      fin[s] += 1 + above + tied / 2;
      if (!above) first[s] += 1 / (tied + 1);
      if (!below) last[s] += 1 / (tied + 1);
    }
  }
  const reach = {}, built = {}, taken = new Set();
  const sub = Math.min(o.sub || BR_SUB, o.n);
  for (let s = 1; s <= o.pod; s++) built[s] = [];
  o.picks.forEach((p, k) => {
    const s = brSeat(k, o.pod), mine = built[s];
    const base = brStats(brBestSixVec(mine, sub), o.scale).mean || 0;
    const gainOf = (q) => brStats(brBestSixVec(mine.concat([q]), sub), o.scale).mean - base;
    let best = null, bg = -Infinity, seen = 0;
    for (const q of o.pool) {
      if (taken.has(q.name) || !brCanAdd(mine, q)) continue;
      const v = gainOf(q);
      if (v > bg) { bg = v; best = q; }
      if (++seen >= (o.top || BR_GRADE_TOP)) break;
    }
    if (best && p.w) {       // an unlisted man has no worlds (0 in every one): his "gain" says nothing about the pick
      const gap = bg - gainOf(p);
      if (gap > 0.05 && (!reach[s] || gap > reach[s].gap)) {
        reach[s] = { pick: k + 1, name: p.name, best: best.name, gap };
      }
    }
    taken.add(p.name);
    mine.push(p);
  });
  const seats = [];
  for (let s = 1; s <= o.pod; s++) {
    seats.push({ seat: s, n: R[s].length, names: R[s].map((p) => p.name), stats: brStats(vecs[s], o.scale),
      unlisted: R[s].filter((p) => !p.w).length,
      first: o.n ? first[s] / o.n : 0, finish: o.n ? fin[s] / o.n : 0, last: o.n ? last[s] / o.n : 0,
      valid: R[s].length < BR_ROUNDS || brTwoTeams(R[s].map((p) => p.team)), fits: brFits(R[s].map((p) => p.pos)),
      reach: reach[s] || null });
  }
  return { seats, n: o.n, picks: o.picks.length };
}

// ---- the page ------------------------------------------------------------------------------------------------
function _brNorm(s) { return String(s || "").toLowerCase().replace(/[.'’,]/g, "").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "").replace(/\s+/g, " ").trim(); }
function _brSave() {
  try { if (_br.key) localStorage.setItem(_br.key, JSON.stringify(_br.st)); } catch (e) { /* storage blocked: the board still works for this visit */ }
}
function _brLoadState() {
  const def = { pod: 6, seat: 1, obj: "p90", games: null, picks: [] };
  try {
    const raw = localStorage.getItem(_br.key);
    if (raw) { const s = JSON.parse(raw); return Object.assign(def, s || {}); }
  } catch (e) { /* storage blocked or unreadable: start fresh */ }
  return def;
}
function _brPickObj(rec) {
  const p = _br.byName.get(rec.name);
  return p ? p : { name: rec.name, pos: rec.pos, team: rec.team || null, game: null, mean: 0, w: null, unlisted: true };
}
function _brAllGames() { return [...new Set(_br.pool.map((p) => p.game || "?"))].sort(); }
// With no choice saved, a game already kicked off starts unticked: a contest still drafting cannot hold it. The
// list opens itself until the first pick (2026-12-06: the owner did not find it, and the board recommended a man
// from a night game his contest did not hold at his first two picks).
function brDefaultGames(pool, now) {
  const kick = new Map();
  for (const p of pool) if (p.game && p.kickoff) kick.set(p.game, Date.parse(p.kickoff));
  return [...new Set(pool.map((p) => p.game || "?"))].sort().filter((g) => !(kick.get(g) <= now));
}
function _brDefaultGames() { return brDefaultGames(_br.pool, Date.now()); }
function _brContestPool() {
  const games = _br.st.games || _brDefaultGames();
  return _br.pool.filter((p) => games.includes(p.game || "?"));
}
function nflBrMount() {
  const box = document.getElementById("nflBrBox");
  if (!box) return;
  const sp = ((document.getElementById("dfsSport") || {}).value || "");
  if (sp !== "nfl") { box.innerHTML = ""; delete box.dataset.ready; return; }
  if (!box.dataset.listen) {
    box.dataset.listen = "1";
    // toggle does not bubble: listened for in the capture phase. Nothing loads until the card is opened.
    box.addEventListener("toggle", (e) => {
      if (e.target.id !== "nflBrDet" || !e.target.open) return;
      if (!_br.table && !_br.loading) _brFetch(); else _brDraw();
    }, true);
    box.addEventListener("click", _brOnClick);
    box.addEventListener("change", _brOnChange);
    box.addEventListener("keydown", (e) => { if (e.target.id === "nflBrPick" && e.key === "Enter") { e.preventDefault(); _brRecord(); } });
  }
  if (box.dataset.ready) return;
  box.dataset.ready = "1";
  box.innerHTML = `<details class="matchup-card" id="nflBrDet" style="margin-top:10px"><summary class="small">🏟️ Battle Royale draft board (NFL) · type each pick as it happens</summary><div id="nflBrBody"></div></details>`;
}
async function _brFetch(week) {
  _br.loading = true; _br.err = "";
  _brDraw();
  let d = null;
  try {
    const r = await fetch("/api/nfl/br/table" + (week ? `?week=${encodeURIComponent(week)}` : ""));
    d = await r.json();
  } catch (e) { d = { status: "none", why: "the table could not be fetched" }; }
  _br.loading = false;
  if (!d || d.status !== "ok") { _br.table = null; _br.err = (d && d.why) || "no table"; _brDraw(); return; }
  _br.table = d; _br.n = d.n_worlds; _br.scale = d.scale || 50;
  _br.pool = (d.players || []).filter((p) => BR_POS.includes(p.pos)).map((p) => Object.assign({}, p, { w: brDecode(p.w) }));
  _br.pool.sort((a, b) => b.mean - a.mean || (a.name < b.name ? -1 : 1));
  _br.byName = new Map(_br.pool.map((p) => [p.name, p]));
  _br.key = `nflbr:${d.season}:w${d.week}`;
  _br.st = _brLoadState();
  _brRecompute();
}
function _brRecompute() {
  if (!_br.table) { _brDraw(); return; }
  const t0 = performance.now();
  const picks = _br.st.picks.map(_brPickObj);
  _br.reco = brRecommend({ pool: _brContestPool(), picks, pod: _br.st.pod, seat: _br.st.seat, n: _br.n,
    scale: _br.scale, objective: _br.st.obj });
  _br.grade = picks.length >= _br.st.pod
    ? brGrade({ picks, pod: _br.st.pod, n: _br.n, scale: _br.scale, pool: _brContestPool() }) : null;
  _br.ms = Math.round(performance.now() - t0);
  _brDraw();
}
function _brRecord() {
  const inp = document.getElementById("nflBrPick");
  if (!inp || !_br.table) return;
  const raw = inp.value.trim();
  if (!raw) return;
  const total = _br.st.pod * BR_ROUNDS;
  if (_br.st.picks.length >= total) { _br.msg = "The draft is complete."; _brDraw(); return; }
  const name = raw.replace(/\s*\([^)]*\)\s*$/, "");
  let hits = _br.pool.filter((p) => p.name === name);
  if (!hits.length) hits = _br.pool.filter((p) => _brNorm(p.name) === _brNorm(name));
  if (!hits.length) hits = _br.pool.filter((p) => _brNorm(p.name).includes(_brNorm(name)));
  if (hits.length > 1) { _br.msg = `"${name}" matches ${hits.length} players: ${hits.slice(0, 5).map((p) => p.name).join(", ")}. Pick one from the list.`; _brDraw(); return; }
  if (!hits.length) { _br.unlisted = name; _br.msg = ""; _brDraw(); return; }
  _brAdd({ name: hits[0].name, pos: hits[0].pos, team: hits[0].team });
}
function _brAdd(rec) {
  const k = _br.st.picks.length, seat = brSeat(k, _br.st.pod);
  const prior = _br.st.picks.findIndex((p) => p.name === rec.name);
  if (prior >= 0) { _br.msg = `${rec.name} was already drafted (pick ${prior + 1}).`; _brDraw(); return; }
  const roster = _br.st.picks.filter((_p, j) => brSeat(j, _br.st.pod) === seat).map(_brPickObj);
  const fits = brCanAdd(roster, _brPickObj(rec));
  _br.st.picks.push(rec);
  _br.unlisted = null;
  // plain text: _brDraw escapes the status line. A pick that breaks the seat's roster is recorded anyway (it is
  // what happened in the room) and flagged, since a mistyped name is the likelier cause.
  _br.msg = `Pick ${k + 1}: seat ${seat} took ${rec.name}.` + (fits ? "" : ` Check it: ${rec.name} does not fit seat ${seat}'s roster by the contest's rules.`);
  _brSave();
  _brRecompute();
  const inp = document.getElementById("nflBrPick");
  if (inp) { inp.value = ""; inp.focus(); }
}
function _brOnClick(e) {
  const t = e.target.closest("[data-br]");
  if (!t) return;
  if (t.tagName === "A") e.preventDefault();
  const a = t.dataset.br;
  if (a === "record") _brRecord();
  else if (a === "undo") { if (_br.st.picks.length) { const x = _br.st.picks.pop(); _br.msg = `Undid ${x.name}.`; _brSave(); _brRecompute(); } }
  else if (a === "reset") { if (window.confirm("Clear every pick of this draft?")) { _br.st.picks = []; _br.st.games = null; _br.msg = "Cleared."; _brSave(); _brRecompute(); } }
  else if (a === "fill") { const inp = document.getElementById("nflBrPick"); if (inp) { inp.value = t.dataset.name; inp.focus(); } }
  else if (a === "unlisted") {
    const pos = (document.getElementById("nflBrUlPos") || {}).value, team = ((document.getElementById("nflBrUlTeam") || {}).value || "").trim().toUpperCase();
    if (BR_POS.includes(pos)) _brAdd({ name: _br.unlisted, pos, team: team || null, unlisted: true });
  } else if (a === "pos") { _br.posF = t.dataset.pos || ""; _brDraw(); }
  else if (a === "reload") { _br.table = null; _brFetch((document.getElementById("nflBrWeek") || {}).value); }
}
function _brOnChange(e) {
  const id = e.target.id;
  if (!_br.st) return;
  if (id === "nflBrPod") { _br.st.pod = Math.max(2, Math.min(12, parseInt(e.target.value, 10) || 6)); _br.st.seat = Math.min(_br.st.seat, _br.st.pod); }
  else if (id === "nflBrSeat") _br.st.seat = Math.max(1, Math.min(_br.st.pod, parseInt(e.target.value, 10) || 1));
  else if (id === "nflBrObj") _br.st.obj = e.target.value === "mean" ? "mean" : "p90";
  else if (e.target.dataset.brgame != null) {
    const on = new Set(_br.st.games || _brDefaultGames());
    if (e.target.checked) on.add(e.target.dataset.brgame); else on.delete(e.target.dataset.brgame);
    _br.st.games = [...on];
  } else return;
  _brSave();
  _brRecompute();
}
function _brDraw() {
  const body = document.getElementById("nflBrBody");
  if (!body) return;
  const intro = `<p class="sub" style="margin:4px 0;font-size:0.78rem">Vigil never reads or touches DraftKings' draft room (its terms bar automated tools): <b>type each pick as it is made</b> -- yours and every other seat's. Every number below is computed in this browser from the week's simulated worlds and is <b>modeled</b>: no Battle Royale result has graded any of it yet.</p>`;
  if (_br.loading) { body.innerHTML = intro + `<div class="small">Loading the week's table…</div>`; return; }
  if (!_br.table) { body.innerHTML = intro + `<div class="small">${brEsc(_br.err || "Open to load the week's table.")}</div>`; return; }
  const t = _br.table, st = _br.st, total = st.pod * BR_ROUNDS, k = st.picks.length;
  const src = t.source === "engine"
    ? `Worlds: ${brEsc(t.source_note)} -- joint, so a quarterback and his receivers rise and fall together.`
    : `<b style="color:var(--warn,#b45309)">⚠ ${brEsc(t.source_note)}.</b> The PC replaces it with the tournament engine's worlds when it is on.`;
  const games = _brAllGames();
  const on = new Set(st.games || _brDefaultGames());
  const kicked = new Set(_br.pool.filter((p) => p.game && p.kickoff && Date.parse(p.kickoff) <= Date.now()).map((p) => p.game));
  const gameBox = games.map((g) => `<label class="small" style="margin-right:8px"><input type="checkbox" data-brgame="${brEsc(g)}" ${on.has(g) ? "checked" : ""}/> ${brEsc(g)}${kicked.has(g) ? " <i>(kicked off)</i>" : ""}</label>`).join("");
  const setup = `<div class="ctl-row small" style="margin:6px 0;display:flex;flex-wrap:wrap;gap:8px;align-items:center">
    <label>pod size <input id="nflBrPod" type="number" min="2" max="12" value="${st.pod}" style="width:64px"/></label>
    <label>your seat <input id="nflBrSeat" type="number" min="1" max="${st.pod}" value="${st.seat}" style="width:64px"/></label>
    <label>rank by <select id="nflBrObj"><option value="p90" ${st.obj === "p90" ? "selected" : ""}>upside (90th pct of your best six)</option><option value="mean" ${st.obj === "mean" ? "selected" : ""}>mean of your best six</option></select></label>
    <label>week <input id="nflBrWeek" type="number" min="1" max="22" value="${t.week}" style="width:64px"/></label> <button data-br="reload">load</button></div>
    <details class="small"${st.picks.length ? "" : " open"}><summary><b>contest games</b> (${on.size} of ${games.length} ticked) -- untick every game your contest does not include (night games, Thursday's): the board recommends only from the ticked ones</summary><div style="margin:4px 0">${gameBox}</div></details>`;
  const onClock = k < total ? brSeat(k, st.pod) : null;
  const status = k >= total ? `<b>Draft complete</b> (${total} picks).`
    : `Pick <b>${k + 1}</b> of ${total} · round ${Math.floor(k / st.pod) + 1} · seat <b>${onClock}</b> on the clock${onClock === st.seat ? " -- <b>your pick</b>" : ""}`;
  const remaining = _brContestPool().filter((p) => !st.picks.some((x) => x.name === p.name));
  const opts = remaining.slice(0, 400).map((p) => `<option value="${brEsc(p.name)} (${brEsc(p.pos)} ${brEsc(p.team || "")})"></option>`).join("");
  const ul = _br.unlisted != null ? `<div class="small" style="margin:4px 0">"${brEsc(_br.unlisted)}" is not in the table (a player outside it, or a spelling it does not use). Record it anyway as <select id="nflBrUlPos">${BR_POS.map((p) => `<option>${p}</option>`).join("")}</select> team <input id="nflBrUlTeam" style="width:64px" placeholder="KC"/> <button data-br="unlisted">record unlisted</button> -- it scores 0 in every world.</div>` : "";
  const entry = `<div class="small" style="margin:6px 0">${status}</div>
    <div class="small" style="display:flex;flex-wrap:wrap;gap:6px;align-items:center"><input id="nflBrPick" list="nflBrList" placeholder="type the player just drafted" style="min-width:220px"/><datalist id="nflBrList">${opts}</datalist>
    <button data-br="record">record pick</button> <button data-br="undo">undo</button> <button data-br="reset">clear draft</button></div>
    ${_br.msg ? `<div class="small" style="margin:4px 0">${brEsc(_br.msg)}</div>` : ""}${ul}`;
  body.innerHTML = intro + `<div class="small">${src} Week ${t.week} · ${_br.n.toLocaleString()} joint worlds in the browser (summaries over ${(t.n_worlds_summary || 0).toLocaleString()}) · built ${Math.round((t.age_s || 0) / 60)} min ago.</div>`
    + setup + entry + _brRecoHtml() + _brRosterHtml() + _brGradeHtml() + _brBoardHtml() + _brLeftHtml(remaining)
    + _brFootHtml();
}
function _brRecoHtml() {
  const r = _br.reco, st = _br.st;
  if (!r) return "";
  if (r.done) return `<div class="small" style="margin-top:8px">No picks left for your seat.</div>`;
  const obj = st.obj === "mean" ? "mean" : "90th percentile";
  const lead = r.kMine === st.picks.length ? "Your pick now" : `Your next pick is #${r.kMine + 1}; until then the others are assumed to take ${r.ahead.map((a) => brEsc(a.name)).join(", ") || "nobody"} (the rule below)`;
  const rows = r.cands.slice(0, 4).map((c, i) => {
    const why = [];
    why.push(`rest of the draft simulated: your best six ends at mean <b>${_brF(c.final.mean)}</b>, 90th pct <b>${_brF(c.final.p90)}</b>, 95th ${_brF(c.final.p95)}`);
    why.push(`now: +${_brF(c.gain.mean)} mean, +${_brF(c.gain.p90)} at the 90th pct of your best six`);
    if (c.next != null) why.push(c.nextBest ? `next ${brEsc(c.pos)} left for you at #${c.next + 1}: ${brEsc(c.nextBest.name)} (${_brF(c.nextBest.mean)}), ${_brF(c.mean - c.nextBest.mean)} below him; the others take ${c.othersTook} ${brEsc(c.pos)} before then` : `no ${brEsc(c.pos)} left for you at #${c.next + 1} under the rule`);
    if (c.stack.length) why.push(`same team as ${c.stack.map(brEsc).join(", ")} -- their worlds move together`);
    else if (c.sameGame.length) why.push(`same game as ${c.sameGame.map(brEsc).join(", ")}`);
    why.push(`#${c.rankMean} by mean of those left`);
    return `<tr><td style="vertical-align:top">${i === 0 ? "<b>pick</b>" : "alt " + i}</td><td style="vertical-align:top"><a href="#" data-br="fill" data-name="${brEsc(c.name)}"><b>${brEsc(c.name)}</b></a> ${brEsc(c.pos)} ${brEsc(c.team || "")}<br><span style="color:var(--muted)">mean ${_brF(c.mean)} · p90 ${_brF(c.p90)}</span></td><td class="small">${why.join(" · ")}</td></tr>`;
  }).join("");
  return `<div style="margin-top:8px"><div class="small"><b>${lead}</b> -- ranked by the ${obj} of your best six at the end of the draft (computed in ${_br.ms} ms; ${r.fit} players fit your roster).</div>
    <div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%">${rows || "<tr><td>No player left fits your roster.</td></tr>"}</table></div>
    <p class="sub" style="margin:4px 0;font-size:0.76rem"><b>How the rest of the draft is simulated -- a stated rule, not a model of your opponents:</b> every other seat takes the best player left by mean who fits his open spots (QB, RB, WR, WR, TE, FLEX, bench; a second team on his seventh pick); your own later picks take whichever of the ${BR_MINE_TOP} best by mean left adds most to your ${obj} over ${BR_SUB} of the worlds. Real drafters follow DraftKings' default rankings, their own reads or auto-draft, so who is left at your next turn is a guess under that rule. There is no ADP for these contests to fit one to.</p></div>`;
}
function _brRosterHtml() {
  const st = _br.st;
  const mine = st.picks.filter((_p, j) => brSeat(j, st.pod) === st.seat).map(_brPickObj);
  if (!mine.length) return "";
  const s = brRosterSummary(mine, _br.n, _br.scale);
  const rows = mine.map((p, j) => `<tr><td>${brEsc(p.name)}${p.unlisted ? " <i>(unlisted: 0)</i>" : ""}</td><td>${brEsc(p.pos)} ${brEsc(p.team || "")}</td><td style="text-align:right">${_brF(p.mean)}</td><td style="text-align:right">${Math.round(100 * s.inSix[j])}%</td></tr>`).join("");
  const warn = mine.length === BR_ROUNDS && !s.valid ? `<div class="small" style="color:var(--bad,#b91c1c)"><b>VOID by DraftKings' rule:</b> all seven from one NFL team.</div>` : "";
  const fitw = s.fits ? "" : `<div class="small" style="color:var(--bad,#b91c1c)">These positions do not fit QB, RB, WR, WR, TE, FLEX + bench -- check the picks.</div>`;
  return `<div style="margin-top:8px"><div class="small"><b>Your roster</b> (${mine.length} of ${BR_ROUNDS}) -- best six over ${_br.n.toLocaleString()} worlds: mean <b>${_brF(s.stats.mean)}</b> · median ${_brF(s.stats.median)} · 90th pct <b>${_brF(s.stats.p90)}</b> · 95th ${_brF(s.stats.p95)}</div>${warn}${fitw}
    <div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">player</th><th></th><th>mean</th><th title="the share of worlds in which he is one of the six who count">in the six</th></tr></thead><tbody>${rows}</tbody></table></div>
    <p class="sub" style="margin:4px 0;font-size:0.76rem">No win probability: every pod's lineups are ranked on one tournament leaderboard and Vigil has no model of that field or of the payouts -- the distribution above is your roster's, not your finish.</p></div>`;
}
function _brGradeHtml() {
  const g = _br.grade, st = _br.st;
  if (!g) return "";
  const key = st.obj === "mean" ? "mean" : "p90";
  const ranked = g.seats.slice().sort((a, b) => b.stats[key] - a.stats[key] || b.stats.mean - a.stats.mean);
  const who = (s) => (s === st.seat ? "<b>you</b>" : "seat " + s);
  const pct = (x) => `${Math.round(100 * x)}%`;
  const rows = ranked.map((x, i) => {
    const r = x.reach ? `${brEsc(x.reach.name)} (pick ${x.reach.pick}): ${brEsc(x.reach.best)} would have added ${_brF(x.reach.gap)} more` : "none";
    const flag = (!x.valid ? ` <b style="color:var(--bad,#b91c1c)">VOID: one team</b>` : "")
      + (x.fits ? "" : ` <span style="color:var(--bad,#b91c1c)">roster does not fit</span>`)
      + (x.n < BR_ROUNDS ? ` <i>(${x.n} of ${BR_ROUNDS})</i>` : "")
      + (x.unlisted ? ` <i>(${x.unlisted} unlisted, scored 0: understated)</i>` : "");
    return `<tr${x.seat === st.seat ? ' style="background:var(--accent-bg,#eef)"' : ""}><td>${i + 1}</td><td title="${brEsc(x.names.join(", "))}">${who(x.seat)}${flag}</td><td style="text-align:right">${_brF(x.stats.mean)}</td><td style="text-align:right">${_brF(x.stats.median)}</td><td style="text-align:right">${_brF(x.stats.p90)}</td><td style="text-align:right">${pct(x.first)}</td><td style="text-align:right">${_brF(x.finish, 2)}</td><td style="text-align:right">${pct(x.last)}</td><td class="small">${r}</td></tr>`;
  }).join("");
  const done = g.picks >= st.pod * BR_ROUNDS;
  const lead = `<b>Best:</b> ${who(ranked[0].seat)} · <b>worst:</b> ${who(ranked[ranked.length - 1].seat)} -- ranked by the ${key === "p90" ? "90th percentile (upside)" : "mean"} of each team's best six${done ? "" : ` after ${g.picks} of ${st.pod * BR_ROUNDS} picks`}`;
  return `<details class="small" style="margin-top:8px"${done ? " open" : ""}><summary><b>Grade the draft</b> (every team in your pod)</summary>
    <div class="small" style="margin:4px 0">${lead}</div>
    <div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th>#</th><th style="text-align:left">team</th><th>mean</th><th>median</th><th>p90</th><th title="the share of simulated weeks this team scored the most in the pod (a tie split)">1st in pod</th><th title="its average place in the pod over the simulated weeks (1 = first)">avg finish</th><th title="the share of simulated weeks it scored the least">last</th><th style="text-align:left" title="the pick that added least to this team's average best six against the best choice still left, judged at that moment">least value at the time</th></tr></thead><tbody>${rows}</tbody></table></div>
    <p class="sub" style="margin:4px 0;font-size:0.76rem"><b>Modeled</b>, from the same ${g.n.toLocaleString()} simulated weeks as the board: every team is scored on the same simulated week, so "1st in pod" is how often that team scored most. DraftKings pays on the whole tournament's leaderboard, not the pod, and the real ranking is the games'. "Least value at the time": the pick that added least to that team's average best six against the best choice still left, judged at that moment -- not the rest of the draft, and on the mean, so a pick the board recommended (it ranks by the end of the draft, by upside) can show here. Hover a team for its players.</p></details>`;
}
function _brBoardHtml() {
  const st = _br.st;
  if (!st.picks.length) return "";
  const head = Array.from({ length: st.pod }, (_x, s) => `<th${s + 1 === st.seat ? ' style="background:var(--accent-bg,#eef)"' : ""}>${s + 1 === st.seat ? "you" : "seat " + (s + 1)}</th>`).join("");
  const grid = [];
  for (let r = 0; r < BR_ROUNDS; r++) {
    const cells = Array.from({ length: st.pod }, () => "");
    for (let i = 0; i < st.pod; i++) {
      const k = r * st.pod + i;
      if (k < st.picks.length) { const p = st.picks[k]; cells[brSeat(k, st.pod) - 1] = `${brEsc(p.name)} <span style="color:var(--muted)">${brEsc(p.pos)}</span>`; }
    }
    if (r * st.pod < st.picks.length) grid.push(`<tr><td>R${r + 1}</td>${cells.map((c) => `<td>${c}</td>`).join("")}</tr>`);
  }
  return `<details class="small" style="margin-top:8px"><summary>the board (${st.picks.length} picks)</summary><div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th></th>${head}</tr></thead><tbody>${grid.join("")}</tbody></table></div></details>`;
}
function _brLeftHtml(remaining) {
  const f = _br.posF;
  const list = remaining.filter((p) => !f || p.pos === f).slice(0, 40);
  const tabs = ["", ...BR_POS].map((p) => `<button data-br="pos" data-pos="${p}" ${p === f ? 'style="font-weight:700"' : ""}>${p || "all"}</button>`).join(" ");
  const rows = list.map((p) => `<tr><td><a href="#" data-br="fill" data-name="${brEsc(p.name)}">${brEsc(p.name)}</a></td><td>${brEsc(p.pos)} ${brEsc(p.team || "")}</td><td>${brEsc(p.game || "")}</td><td style="text-align:right">${_brF(p.mean)}</td><td style="text-align:right">${_brF(p.median)}</td><td style="text-align:right">${_brF(p.p90)}</td><td style="text-align:right">${_brF(p.p95)}</td></tr>`).join("");
  return `<details class="small" style="margin-top:8px"><summary>players left (${remaining.length}) -- tap a name to fill the pick box</summary><div style="margin:4px 0">${tabs}</div>
    <div class="scroller" style="overflow-x:auto"><table class="small" style="border-collapse:collapse;min-width:100%"><thead><tr><th style="text-align:left">player</th><th></th><th style="text-align:left">game</th><th>mean</th><th>median</th><th>p90</th><th>p95</th></tr></thead><tbody>${rows}</tbody></table></div></details>`;
}
function _brFootHtml() {
  const t = _br.table;
  return `<details class="small" style="margin-top:8px"><summary>what is assumed, and what is not known</summary><p class="sub" style="margin:4px 0;font-size:0.76rem">${brEsc(t.scoring_note)}. No defense or kicker (not roster spots). Not known: ${(t.unknown || []).map(brEsc).join("; ")}. A man ruled out after the draft stays on your roster and scores 0 (no swaps); the bench covers him only where his position allows.</p></details>`;
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { brDecode, brSeat, brFits, brTwoTeams, brCanAdd, brBestSixAt, brBestSixVec, brChosenAt, brStats,
    brRulePick, brRecommend, brRosterSummary, brGrade, brDefaultGames, BR_ROUNDS, BR_SUB, BR_GRADE_TOP };
}
