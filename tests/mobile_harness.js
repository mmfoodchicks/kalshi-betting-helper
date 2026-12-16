// The phone-width check (2026-12-03; tests/guards_auto_mobile.py). Loads the REAL page -- the template as the Flask
// app renders it, every script and the stylesheet from static/ -- in Chromium at 412 px (deviceScaleFactor 1), with
// every /api/ call answered from the guard's fixtures and nothing else reachable (the Google font falls back). Each
// card runs its own snippet on a fresh page, every <details> inside it is opened, and the page is measured:
//   sw     document.scrollingElement.scrollWidth (the page must not scroll sideways)
//   wide   elements past the screen's edge that no sideways-scrolling box holds (clipped or pushing the page)
//   small  tap targets under 32 px in either direction (buttons, links, fields, summaries; not checkboxes)
//   tiny   text set under 11 px
//   errors uncaught page errors while the card drew
// Screenshots only when the spec names a folder (for the person checking; never committed).
//   NODE_PATH=<playwright's node_modules> node tests/mobile_harness.js spec.json
"use strict";
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const W = spec.width || 412;

function measure(rootSel, W) {
  const root = rootSel ? document.querySelector(rootSel) : document.body;
  const out = { sw: document.scrollingElement.scrollWidth, found: !!root, wide: [], small: [], tiny: [], overlay: null };
  if (!root) return out;
  // drawn and on screen: its height and how much text it holds (a hidden tab measures nothing)
  out.shown = [Math.round(root.getBoundingClientRect().height), (root.innerText || "").length];
  const scrolls = (el) => {
    for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
      const s = getComputedStyle(a);
      if ((s.overflowX === "auto" || s.overflowX === "scroll") && a.clientWidth < W + 1) return true;
    }
    return false;
  };
  const name = (el) => `${el.tagName.toLowerCase()}${el.id ? "#" + el.id : ""}${el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/).slice(0, 2).join(".") : ""}`;
  const txt = (el) => (el.getAttribute("aria-label") || el.textContent || el.value || el.placeholder || "").trim().replace(/\s+/g, " ").slice(0, 24);
  for (const el of root.querySelectorAll("*")) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const st = getComputedStyle(el);
    if (st.visibility === "hidden" || st.display === "none") continue;
    if ((r.right > W + 1 || r.left < -1) && !scrolls(el)) out.wide.push(`${name(el)} [${Math.round(r.left)},${Math.round(r.right)}] "${txt(el)}"`);
    const tag = el.tagName;
    const tap = tag === "BUTTON" || tag === "SELECT" || tag === "SUMMARY" || (tag === "A" && el.getAttribute("href") != null)
      || (tag === "INPUT" && !["checkbox", "radio", "hidden", "file"].includes(el.type));
    if (tap && (r.height < 32 || r.width < 32)) out.small.push(`${name(el)} "${txt(el)}" ${Math.round(r.width)}x${Math.round(r.height)}`);
    if (el.childNodes.length && [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) {
      const fs = parseFloat(st.fontSize);
      if (fs < 11) out.tiny.push(`${name(el)} ${fs}px "${txt(el)}"`);
    }
  }
  const ov = document.getElementById("nvOverlay");
  if (ov && !ov.classList.contains("hidden")) {
    const box = ov.querySelector(".nv-box") || ov;
    out.overlay = { sw: ov.scrollWidth, cw: ov.clientWidth, box_sw: box.scrollWidth, box_cw: box.clientWidth };
  }
  out.wide = out.wide.slice(0, 30); out.small = out.small.slice(0, 60); out.tiny = out.tiny.slice(0, 30);
  return out;
}

async function runCard(browser, card) {
  const ctx = await browser.newContext({ viewport: { width: W, height: 915 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.message).slice(0, 160)));
  await page.route("**/*", async (route) => {
    const u = new URL(route.request().url());
    if (u.hostname !== "vigil.test") return route.abort();
    if (u.pathname === "/") return route.fulfill({ status: 200, contentType: "text/html", body: spec.html });
    if (u.pathname.startsWith("/static/")) {
      const f = path.join(spec.static_dir, path.normalize(u.pathname.slice(8)).replace(/^(\.\.[/\\])+/, ""));
      if (!fs.existsSync(f) || !fs.statSync(f).isFile()) return route.fulfill({ status: 404, body: "" });
      const type = f.endsWith(".js") ? "application/javascript" : f.endsWith(".css") ? "text/css"
        : f.endsWith(".json") ? "application/json" : "application/octet-stream";
      return route.fulfill({ status: 200, contentType: type, body: fs.readFileSync(f) });
    }
    if (u.pathname.startsWith("/api/")) {
      const key = u.pathname + u.search;
      const hit = Object.prototype.hasOwnProperty.call(spec.api, key) ? spec.api[key]
        : Object.prototype.hasOwnProperty.call(spec.api, u.pathname) ? spec.api[u.pathname] : {};
      return route.fulfill({ status: 200, contentType: "application/json", body: typeof hit === "string" ? hit : JSON.stringify(hit) });
    }
    return route.fulfill({ status: 404, body: "" });
  });
  await page.addInitScript(() => {
    // no service worker in a measured page: the shell cache would answer from a previous run
    try {
      Object.defineProperty(navigator, "serviceWorker", { value: { register: () => Promise.resolve({}), getRegistrations: () => Promise.resolve([]),
        addEventListener: () => {}, controller: null } });
    } catch (e) { /* the page registers nothing then: fine */ }
    window.confirm = () => true;
  });
  await page.goto("http://vigil.test/", { waitUntil: "load" });
  await page.waitForTimeout(400);
  let snipErr = null;
  try {
    await page.evaluate(async ([code, F]) => {
      window.__F = F;
      window.__sleep = (ms) => new Promise((r) => setTimeout(r, ms));
      await (0, eval)(`(async () => { ${code}\n })()`);
    }, [card.js, card.fixture || null]);
  } catch (e) { snipErr = String(e.message).slice(0, 300); }
  await page.waitForTimeout(card.wait || 400);
  for (let i = 0; i < 3; i++) {      // nested folds draw on open: open, let them draw, open again
    await page.evaluate((sel) => {
      const root = sel ? document.querySelector(sel) : document.body;
      if (root) root.querySelectorAll("details").forEach((d) => { d.open = true; });
      if (root && root.tagName === "DETAILS") root.open = true;
    }, card.root || null);
    await page.waitForTimeout(250);
  }
  const m = await page.evaluate(([src, sel, w]) => (0, eval)("(" + src + ")")(sel, w), [MEASURE, card.root || null, W])
    .catch((e) => ({ error: String(e.message) }));
  if (spec.shots_dir) {             // the card itself, in screen-high pieces (a long card is one tall image otherwise)
    fs.mkdirSync(spec.shots_dir, { recursive: true });
    const box = await page.evaluate((sel) => {
      const el = sel ? document.querySelector(sel) : document.body;
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { top: r.top + window.scrollY, height: r.height };
    }, card.root || null);
    const H = 900;
    if (box && box.height > 0 && !card.root_fixed) {
      for (let i = 0; i * H < box.height && i < (spec.shot_pieces || 12); i++) {
        await page.screenshot({ path: path.join(spec.shots_dir, `${card.name}-${i}.png`), fullPage: true,
          clip: { x: 0, y: box.top + i * H, width: W, height: Math.min(H, box.height - i * H) } });
      }
    } else {                        // a fixed overlay scrolls inside itself: a screen at each scroll position
      for (let i = 0; i < 6; i++) {
        const more = await page.evaluate(([sel, y]) => {
          const el = document.querySelector(sel);
          if (!el) return false;
          el.scrollTop = y;
          return el.scrollTop >= y - 1;
        }, [card.root, i * 800]);
        if (!more && i) break;
        await page.screenshot({ path: path.join(spec.shots_dir, `${card.name}-${i}.png`) });
      }
    }
  }
  // whatever the card's snippet left in window.__probe (a guard's own readings of the drawn page), else null
  const probe = await page.evaluate(() => (window.__probe === undefined ? null : window.__probe)).catch(() => null);
  await ctx.close();
  return Object.assign({ name: card.name, errors, snippet_error: snipErr, probe }, m);
}
const MEASURE = measure.toString();

(async () => {
  const browser = await chromium.launch();
  const out = [];
  try {
    for (const card of spec.cards) out.push(await runCard(browser, card));
  } finally {
    await browser.close();
  }
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
