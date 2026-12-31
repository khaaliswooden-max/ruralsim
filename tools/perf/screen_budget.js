#!/usr/bin/env node
// Screen budget (D-128; county evidence and hospital views added by D-214). Serves the built site (public/) the way vercel.json does
// (cleanUrls, gzip), loads each view cold in headless Chromium on a rural link,
// and fails on any miss:
//   LCP < 2.0 s, INP < 200 ms, CLS = 0 (layout shift total under 0.001),
//   no horizontal scroll at 390 px or 1366 px, and no axe-core WCAG 2.2 A/AA violation.
// Every line, pass or miss, goes to the job summary (misses first).
//
//   node tools/perf/screen_budget.js [--root public] [--runs 3]
//
// Needs the playwright and axe-core npm packages (the workflow installs both).
"use strict";
const http = require("http"), fs = require("fs"), path = require("path"), zlib = require("zlib");
const { chromium } = require("playwright");

const BUDGET = { lcp_s: 2.0, inp_ms: 200, cls: 0.001 };
// 10 Mbps down / 2 up / 150 ms: the rural10 profile of specs/perf_budget.yaml (D-500).
const NET = { down_mbps: 10, up_mbps: 2, rtt_ms: 150 };
const VIEWS = [
  { id: "list", url: "/screen", act: async (p) => { await p.click("button[data-k='pop']"); await p.fill("#q", "hill"); } },
  { id: "county", url: "/screen?c=48217", act: async (p) => { await p.fill("#mw", ""); await p.type("#mw", "250"); await p.fill("#ab", "50"); } },
  { id: "compare", url: "/screen?cmp=48217,48001,48023", act: async (p) => { await p.fill("#mw", ""); await p.type("#mw", "40"); } },
  { id: "evidence", url: "/evidence?c=54047", act: async (p) => { await p.click("[data-c='20019']"); await p.waitForTimeout(700); await p.click("[data-v='hospital']"); } },
  { id: "hospital", url: "/evidence?c=16081&v=hospital", act: async (p) => { await p.click("[data-l='obstetrics']"); await p.click("[data-l='surgery']"); await p.click("details.tbl summary"); } },
];
const DEVICES = [
  { id: "desktop-1440", viewport: { width: 1440, height: 900 }, cpu: 1 },
  { id: "laptop-1366", viewport: { width: 1366, height: 768 }, cpu: 1 },
  { id: "phone-390", viewport: { width: 390, height: 844 }, cpu: 4, mobile: true },
];

function arg(name, dflt) { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : dflt; }
const ROOT = path.resolve(arg("--root", "public"));
const RUNS = +arg("--runs", 3);
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".ico": "image/x-icon" };

function serve() {
  const srv = http.createServer((req, res) => {
    let p = decodeURIComponent(new URL(req.url, "http://x").pathname);
    if (p === "/") p = "/index.html";
    // Vercel Web Analytics is served by the platform, not from public/: stand in with an empty script.
    if (p.startsWith("/_vercel/")) { res.writeHead(200, { "content-type": "text/javascript" }); return res.end(""); }
    let f = path.join(ROOT, p);
    if (!f.startsWith(ROOT)) { res.writeHead(403); return res.end(); }
    if (!path.extname(f) && fs.existsSync(f + ".html")) f += ".html";   // cleanUrls
    if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
    const type = TYPES[path.extname(f)] || "application/octet-stream";
    const body = fs.readFileSync(f);
    if (/text|json|javascript|svg/.test(type)) {
      res.writeHead(200, { "content-type": type, "content-encoding": "gzip" });
      return res.end(zlib.gzipSync(body));
    }
    res.writeHead(200, { "content-type": type }); res.end(body);
  });
  return new Promise((ok) => srv.listen(0, "127.0.0.1", () => ok(srv)));
}

// Collected in the page from first byte: LCP (final candidate before input), CLS (all shifts
// without recent input), and Event Timing durations for INP.
const OBSERVE = `
  window.__m = { lcp: 0, cls: 0, ev: [], src: [] };
  new PerformanceObserver(l => { for (const e of l.getEntries()) window.__m.lcp = e.startTime; })
    .observe({ type: "largest-contentful-paint", buffered: true });
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) { window.__m.cls += e.value;
    for (const x of e.sources || []) { const n = x.node; window.__m.src.push(n ? (n.id ? "#" + n.id : n.nodeName.toLowerCase() + (n.className ? "." + String(n.className).split(" ")[0] : "")) : "?"); } } })
    .observe({ type: "layout-shift", buffered: true });
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (e.interactionId) window.__m.ev.push(e.duration); })
    .observe({ type: "event", durationThreshold: 16, buffered: true });
`;

async function once(browser, base, view, dev) {
  const ctx = await browser.newContext({ viewport: dev.viewport, isMobile: !!dev.mobile, hasTouch: !!dev.mobile });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/^Failed to load resource/.test(m.text())) errors.push(m.text()); });
  page.on("response", (r) => { if (r.status() >= 400) errors.push(`${r.status()} ${new URL(r.url()).pathname}`); });
  const cdp = await ctx.newCDPSession(page);
  await cdp.send("Network.enable");
  await cdp.send("Network.setCacheDisabled", { cacheDisabled: true });
  await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: NET.rtt_ms,
    downloadThroughput: NET.down_mbps * 125000, uploadThroughput: NET.up_mbps * 125000 });
  if (dev.cpu > 1) await cdp.send("Emulation.setCPUThrottlingRate", { rate: dev.cpu });
  await page.addInitScript(OBSERVE);
  await page.goto(base + view.url, { waitUntil: "load" });
  await page.waitForFunction(READY, null, { timeout: 20000 });
  await page.waitForTimeout(600);
  const before = await page.evaluate(() => ({ lcp: window.__m.lcp, cls: window.__m.cls,
    overflow: document.documentElement.scrollWidth - window.innerWidth }));
  await view.act(page);
  await page.waitForTimeout(400);
  const after = await page.evaluate(() => ({ cls: window.__m.cls, ev: window.__m.ev, src: [...new Set(window.__m.src)] }));
  await ctx.close();
  return { lcp_s: before.lcp / 1000, cls: after.cls, inp_ms: after.ev.length ? Math.max(...after.ev) : 0,
    overflow_px: before.overflow, shifted: after.src, errors };
}

async function axe(browser, base, view) {
  const src = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
  const out = [];
  for (const scheme of ["light", "dark"]) {
    const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, colorScheme: scheme, reducedMotion: "reduce" });
    const page = await ctx.newPage();
    await page.goto(base + view.url, { waitUntil: "load" });
    await page.waitForFunction(READY, null, { timeout: 20000 });
    await page.evaluate(src);   // not a <script> tag: the page only runs the scripts it names (D-231)
    const r = await page.evaluate(() => window.axe.run(document, { runOnly: { type: "tag",
      values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } }));
    for (const v of r.violations) out.push(`${scheme}: ${v.id} (${v.impact}) x${v.nodes.length}: ${v.nodes[0].target.join(" ")}`);
    await ctx.close();
  }
  return out;
}

// The view has rendered: something is in #view and no skeleton (aria-busy) remains.
const READY = () => { const v = document.getElementById("view"); return v && v.children.length && !v.querySelector("[aria-busy]"); };
const median = (a) => { const s = [...a].sort((x, y) => x - y); return s[Math.floor(s.length / 2)]; };

(async () => {
  const srv = await serve();
  const base = `http://127.0.0.1:${srv.address().port}`;
  const browser = await chromium.launch();
  const rows = [];
  for (const view of VIEWS) {
    for (const dev of DEVICES) {
      const runs = [];
      for (let i = 0; i < RUNS; i++) runs.push(await once(browser, base, view, dev));
      const m = { lcp_s: median(runs.map((r) => r.lcp_s)), inp_ms: median(runs.map((r) => r.inp_ms)),
        cls: Math.max(...runs.map((r) => r.cls)), overflow_px: Math.max(...runs.map((r) => r.overflow_px)) };
      const errs = [...new Set(runs.flatMap((r) => r.errors))];
      const shifted = [...new Set(runs.flatMap((r) => r.shifted))].slice(0, 6).join(", ");
      const at = `${view.id} @ ${dev.id}`;
      rows.push({ at, line: "LCP", v: `${m.lcp_s.toFixed(2)} s`, ok: m.lcp_s > 0 && m.lcp_s < BUDGET.lcp_s, bar: `< ${BUDGET.lcp_s} s` });
      rows.push({ at, line: "INP", v: `${Math.round(m.inp_ms)} ms`, ok: m.inp_ms < BUDGET.inp_ms, bar: `< ${BUDGET.inp_ms} ms` });
      rows.push({ at, line: "CLS", v: m.cls.toFixed(4) + (shifted && m.cls >= BUDGET.cls ? ` (moved: ${shifted})` : ""), ok: m.cls < BUDGET.cls, bar: "0" });
      if (dev.id !== "desktop-1440") rows.push({ at, line: "No sideways scroll", v: `${m.overflow_px} px`, ok: m.overflow_px <= 0, bar: "0 px" });
      rows.push({ at, line: "No script errors", v: errs.length ? errs.join("; ").slice(0, 200) : "none", ok: !errs.length, bar: "none" });
    }
    const v = await axe(browser, base, view);
    rows.push({ at: `${view.id} (light and dark)`, line: "axe WCAG 2.2 A/AA", v: v.length ? v.join("; ") : "0 violations", ok: !v.length, bar: "0" });
  }
  await browser.close(); srv.close();
  rows.sort((a, b) => a.ok - b.ok);
  const md = ["## Screen budget (D-128, D-214)", "",
    `Cold cache, ${NET.down_mbps} Mbps down, ${NET.rtt_ms} ms RTT; phone adds 4x CPU throttle; median of ${RUNS} loads.`, "",
    "| | View | Line | Measured | Bar |", "|---|---|---|---|---|",
    ...rows.map((r) => `| ${r.ok ? "pass" : "**MISS**"} | ${r.at} | ${r.line} | ${String(r.v).replace(/\|/g, "/")} | ${r.bar} |`)].join("\n");
  console.log(md);
  if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, md + "\n");
  process.exit(rows.some((r) => !r.ok) ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
