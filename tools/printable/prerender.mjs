// SPDX-License-Identifier: Apache-2.0
// Writes print/<run-id>/index.html for every run of an assembled report by
// prerendering the live viewer in headless Chrome with print media emulated,
// then saving the drawn DOM without scripts. One layout source: the viewer's
// own code and style.css draw the page. Then print/index.json lists the runs
// that have a page (the viewer shows its Printable links only for those), and
// print/index.html lists them for readers without JavaScript. Last, the
// report's own index.html gets a plain link to print/ and a rel=alternate,
// so a no-JavaScript fetch of the report finds the printable version; they
// are written only after the pages they point at exist.
//
// A CI step, not part of `livingproof-reporter assemble`. It needs Node 22+
// (or Node 20 with --experimental-websocket) and Chrome or Chromium; no npm
// packages. See docs/printable-pages.md.
//
//   node tools/printable/prerender.mjs --report <assembled report dir>
//        [--chrome <path>] [--base <url the report is already served at>]
//        [--site-url <published url of the report>] [--run <id> ...]
//
// Without --base it serves the report itself on 127.0.0.1 for the duration.
// Prints one JSON line of timings to stdout.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { extname, normalize, resolve, sep } from "node:path";
import { join } from "node:path";
import { parseArgs } from "node:util";
import { openChrome } from "./cdp.mjs";
import { FORMAT_HINTS } from "./formats.mjs";
import { buildIndex } from "./index-page.mjs";
import { alternateLink, pageDir as readerDir, readerLinks, relativeTo } from "./readers.mjs";
import { snapshot } from "./snapshot.mjs";

const { values } = parseArgs({
  options: {
    chrome: { type: "string" },
    report: { type: "string" },
    base: { type: "string" },
    "site-url": { type: "string", default: "" },
    run: { type: "string", multiple: true, default: [] },
    profile: { type: "string" },
  },
});
if (!values.report) {
  process.stderr.write("prerender: --report <assembled report dir> is required\n");
  process.exit(2);
}
if (typeof WebSocket === "undefined") {
  process.stderr.write("prerender: needs Node 22+, or Node 20 run with --experimental-websocket\n");
  process.exit(2);
}
const chromePath = values.chrome || findChrome();
if (!chromePath) {
  process.stderr.write("prerender: Chrome or Chromium not found; pass --chrome <path>\n");
  process.exit(2);
}

function findChrome() {
  const names = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"];
  for (const dir of (process.env.PATH || "").split(":")) {
    for (const name of names) {
      const candidate = join(dir, name);
      if (dir && existsSync(candidate)) return candidate;
    }
  }
  return null;
}

// A plain static server for the report folder, bound to loopback only.
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png", ".mp4": "video/mp4", ".webm": "video/webm" };
let server = null;
let servedBase = values.base;
if (!servedBase) {
  const root = resolve(values.report);
  server = createServer((req, res) => {
    let path;
    try { path = decodeURIComponent(new URL(req.url, "http://x").pathname); } catch { res.writeHead(400).end(); return; }
    let file = normalize(join(root, path));
    if (file !== root && !file.startsWith(root + sep)) { res.writeHead(403).end(); return; }
    if (path.endsWith("/")) file = join(file, "index.html");
    try {
      const body = readFileSync(file);
      res.writeHead(200, { "content-type": TYPES[extname(file)] || "application/octet-stream" }).end(body);
    } catch {
      res.writeHead(404).end();
    }
  });
  // Chrome reuses idle connections; Node's 5 s keep-alive timeout can close
  // one just as a request goes out ("Failed to fetch"). Keep them open.
  server.keepAliveTimeout = 120000;
  server.headersTimeout = 125000;
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  servedBase = "http://127.0.0.1:" + server.address().port + "/";
}
const base = servedBase.replace(/\/?$/, "/");
const siteUrl = values["site-url"] ? values["site-url"].replace(/\/?$/, "/") : "";
const index = JSON.parse(readFileSync(join(values.report, "index.json"), "utf8"));
const entries = values.run.length ? index.runs.filter((r) => values.run.includes(r.id)) : index.runs;

// Every run id becomes a folder name under print/. Accept only what a run
// may store: a lowercase UUIDv7, the run schema's own pattern, which assemble
// enforces. A hand-edited index.json with "../" in an id is refused before
// anything is written, and every page path is checked to stay in print/.
const RUN_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const badIds = entries.filter((r) => typeof r.id !== "string" || !RUN_ID.test(r.id)).map((r) => JSON.stringify(r.id));
if (badIds.length) {
  process.stderr.write("prerender: refusing index.json ids that are not lowercase UUIDv7: " + badIds.join(", ") + "\n");
  process.exit(1);
}
const printRoot = resolve(values.report, "print");
function pageDir(id) {
  const dir = resolve(printRoot, id);
  if (!dir.startsWith(printRoot + sep)) throw new Error("page path leaves print/: " + id);
  return dir;
}

const t0 = performance.now();
const chrome = await openChrome(chromePath, { profile: values.profile });
const times = [];
const skipped = [];
let loads = 0;
try {
  await chrome.page("Emulation.setEmulatedMedia", {
    media: "print",
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  // A build output should not depend on the builder's zone.
  await chrome.page("Emulation.setTimezoneOverride", { timezoneId: "UTC" });
  await chrome.page("Emulation.setLocaleOverride", { locale: "en-GB" });
  // Requests in flight. The run is drawn before Similar runs has read every
  // sibling's findings; saving then would cut those counts off.
  await chrome.page("Network.enable");
  const mainFrame = (await chrome.page("Page.getFrameTree")).frameTree.frame.id;
  const inflight = new Map();
  let lastChange = performance.now();
  chrome.onEvent((msg) => {
    if (msg.method === "Network.requestWillBeSent") {
      // Evaluator views load in their own frames and never reach the saved
      // page, so only the report's own frame counts. Fonts and images do not
      // change the text.
      // Only the viewer's own data reads (fetch) change the page's text.
      if (msg.params.type !== "Fetch" && msg.params.type !== "XHR") return;
      if (msg.params.frameId !== mainFrame) return;
      inflight.set(msg.params.requestId, msg.params.request.url);
    } else if (msg.method === "Network.loadingFinished" || msg.method === "Network.loadingFailed") {
      if (msg.method === "Network.loadingFailed" && !msg.params.canceled && inflight.has(msg.params.requestId)) {
        process.stderr.write(`prerender: request failed: ${inflight.get(msg.params.requestId)} ${msg.params.errorText}\n`);
      }
      if (!inflight.delete(msg.params.requestId)) return;
    } else return;
    lastChange = performance.now();
  });
  const settle = async (quietMs = 150, maxMs = 10000) => {
    const end = performance.now() + maxMs;
    while (performance.now() < end) {
      if (inflight.size === 0 && performance.now() - lastChange >= quietMs) return;
      await new Promise((r) => setTimeout(r, 20));
    }
    process.stderr.write(`prerender: still loading after ${maxMs} ms: ${[...inflight.values()].join(", ")}\n`);
  };
  const launched = performance.now();
  for (const entry of entries) {
    const t = performance.now();
    // A fresh document per run: the viewer reads the hash once at load. A load
    // that stalls is retried, twice at most, before the step fails.
    const id = JSON.stringify(entry.id);
    const ready = `document.documentElement.dataset.runReady === ${id} || document.documentElement.dataset.runFailed === ${id}`;
    for (let attempt = 1; ; attempt += 1) {
      try {
        inflight.clear();
        // A query that changes each time makes every load a new document;
        // the viewer ignores it.
        await chrome.goto(base + "index.html?print=" + (++loads) + "#run=" + encodeURIComponent(entry.id));
        await chrome.waitFor(ready, 10000);
        await settle();
        // A failed fetch is retried like a stall; a run the viewer still
        // cannot show after three tries is skipped below.
        if (attempt < 3 && (await chrome.evaluate(`document.documentElement.dataset.runFailed === ${id}`))) {
          throw new Error("the viewer could not show the run");
        }
        break;
      } catch (error) {
        const state = await chrome.evaluate(`document.readyState + " | " + location.href + " | " + (document.getElementById("runs-status")?.innerText || "") + " | " + performance.getEntriesByType("resource").map((e) => e.name.split("/").pop() + ":" + Math.round(e.duration)).join(",") + " | " + (document.getElementById("run-detail")?.innerText || "").slice(0, 80)`).catch(() => "unknown");
        process.stderr.write(`prerender: ${entry.id} attempt ${attempt}: ${error.message} (${state})\n`);
        if (attempt >= 3) throw error;
      }
    }
    if (await chrome.evaluate(`document.documentElement.dataset.runFailed === ${id}`)) {
      // The viewer cannot show this run (for example a dropped format). It
      // gets no page and is not listed, so the viewer shows no link to one.
      const why = await chrome.evaluate(`document.getElementById("run-detail")?.innerText || ""`);
      process.stderr.write(`prerender: ${entry.id} skipped: ${why.trim().slice(0, 200)}\n`);
      skipped.push(entry.id);
      continue;
    }
    const options = {
      dir: readerDir("run", entry.id),
      runId: entry.id,
      manifest: entry.manifest,
      siteBase: siteUrl,
      nav: readerLinks("run", entry.id),
      hints: FORMAT_HINTS,
      title: "",
    };
    const html = await chrome.evaluate(`(${snapshot.toString()})(${JSON.stringify(options)})`);
    const dir = pageDir(entry.id);
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, "index.html"), html.replaceAll(base, relativeTo(options.dir, "")));
    times.push(performance.now() - t);
  }
  // The list goes last, so a report never lists a page that was not written.
  const listed = new Set(values.run.length ? readListed() : []);
  for (const entry of entries) if (!skipped.includes(entry.id)) listed.add(entry.id);
  for (const id of skipped) listed.delete(id);
  mkdirSync(printRoot, { recursive: true });
  writeFileSync(join(values.report, "print", "index.json"), JSON.stringify({ format: "livingproof-printable-index/1", runs: [...listed].sort() }, null, 2) + "\n");

  // print/index.html, drawn in the viewer page so it uses the viewer's labels.
  const reportIndex = join(values.report, "index.html");
  const listedRuns = index.runs.filter((run) => listed.has(run.id));
  if (listedRuns.length) {
    for (let attempt = 1; ; attempt += 1) {
      try {
        inflight.clear();
        await chrome.goto(base + "index.html?print=" + (++loads));
        await chrome.waitFor("document.readyState === 'complete' && window.livingproofLabels !== undefined", 10000);
        await settle();
        break;
      } catch (error) {
        process.stderr.write(`prerender: print/index.html attempt ${attempt}: ${error.message}\n`);
        if (attempt >= 3) throw error;
      }
    }
    await chrome.evaluate(`(${buildIndex.toString()})(${JSON.stringify(listedRuns)})`);
    const reportTitle = await chrome.evaluate(`document.title`);
    const options = {
      dir: readerDir("index"),
      runId: "",
      manifest: "",
      siteBase: siteUrl,
      nav: readerLinks("index"),
      hints: FORMAT_HINTS,
      title: "Printable run pages \u00b7 " + reportTitle.replace(/ \u00b7 Living Proof Labs$/, ""),
    };
    const html = await chrome.evaluate(`(${snapshot.toString()})(${JSON.stringify(options)})`);
    writeFileSync(join(printRoot, "index.html"), html.replaceAll(base, relativeTo(options.dir, "")));
    // Only now, with print/ in place, does the report link to it.
    writeFileSync(reportIndex, withReaderLinks(readFileSync(reportIndex, "utf8")));
  } else {
    writeFileSync(reportIndex, withoutReaderLinks(readFileSync(reportIndex, "utf8")));
  }
  const sorted = [...times].sort((a, b) => a - b);
  process.stdout.write(JSON.stringify({
    runs: entries.length - skipped.length,
    skipped: skipped.length,
    chromeStartMs: Math.round(launched - t0),
    perRunMedianMs: Math.round(sorted[Math.floor(sorted.length / 2)] || 0),
    perRunMaxMs: Math.round(sorted[sorted.length - 1] || 0),
    totalMs: Math.round(performance.now() - t0),
  }) + "\n");
} finally {
  await chrome.close();
  server?.close();
}

function readListed() {
  try {
    return JSON.parse(readFileSync(join(values.report, "print", "index.json"), "utf8")).runs || [];
  } catch {
    return [];
  }
}

// What the step wrote into the report's index.html before, if anything.
function withoutReaderLinks(html) {
  return html
    .replace(/\s*<link\b[^>]*\bdata-printable-step\b[^>]*>/g, "")
    .replace(/\s*<nav\b[^>]*\bdata-printable-step\b[^>]*>[\s\S]*?<\/nav>/g, "");
}

// The report's index.html with a rel=alternate in its head and the reader
// links after the header subtitle: plain HTML, seen without JavaScript.
function withReaderLinks(html) {
  let out = withoutReaderLinks(html);
  if (!out.includes("</head>")) throw new Error("index.html has no </head>");
  out = out.replace("</head>", "  " + alternateLink() + "\n</head>");
  const subtitle = /<p class="subtitle">[\s\S]*?<\/p>/.exec(out);
  if (!subtitle) throw new Error("index.html has no header subtitle to put the reader links after");
  const at = subtitle.index + subtitle[0].length;
  return out.slice(0, at) + "\n      " + readerLinks("report") + out.slice(at);
}
