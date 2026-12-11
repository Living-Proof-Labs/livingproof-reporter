// SPDX-License-Identifier: Apache-2.0
// Opens the assembled viewer in headless Chrome and reports what the rendered
// history and compare pages show. Uses Node's built-in WebSocket and the
// Chrome DevTools protocol, so it needs no npm packages.
// stdin: {"chrome": path, "profile": optional folder, "base": "http://127.0.0.1:<port>/",
//         "trial": name, "filter": text, "run": optional run id to open}
// stdout: JSON facts read from the rendered page.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const input = JSON.parse(await new Promise((resolve) => {
  let text = "";
  process.stdin.on("data", (chunk) => (text += chunk));
  process.stdin.on("end", () => resolve(text));
}));

// The test passes its own profile folder so it can remove it even if this
// process is killed. Run by hand, the probe makes its own.
const profile = input.profile || mkdtempSync(join(tmpdir(), "reporter-chrome-"));
const chrome = spawn(input.chrome, [
  "--headless=new",
  "--no-sandbox",
  "--disable-gpu",
  "--no-first-run",
  "--no-default-browser-check",
  "--remote-debugging-port=0",
  "--window-size=1280,900",
  "--user-data-dir=" + profile,
  "about:blank",
], { stdio: ["ignore", "ignore", "pipe"] });
let chromeRunning = true;
const chromeExited = new Promise((resolve) => chrome.once("exit", () => {
  chromeRunning = false;
  resolve();
}));
let socket = null;
let shuttingDown = false;
let timer = null;

// Chrome keeps writing to its profile for a moment after it is told to stop,
// so remove the folder only after Chrome has exited, and retry while it empties.
function removeProfile() {
  try {
    rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  } catch (error) {
    process.stderr.write("could not remove " + profile + ": " + error.message + "\n");
  }
}

function waitForChrome(ms) {
  return Promise.race([chromeExited, new Promise((resolve) => setTimeout(resolve, ms))]);
}

// Every way out goes through here: close the socket, stop Chrome, wait for it
// to exit, then remove the profile folder.
async function shutdown(code, message) {
  if (shuttingDown) return new Promise(() => {});
  shuttingDown = true;
  clearTimeout(timer);
  try {
    socket?.close();
  } catch {
    // The socket may never have opened.
  }
  if (chromeRunning) {
    chrome.kill("SIGTERM");
    await waitForChrome(5000);
  }
  if (chromeRunning) {
    chrome.kill("SIGKILL");
    await waitForChrome(2000);
  }
  removeProfile();
  if (message) process.stderr.write(message + "\n");
  process.exit(code);
}

// Stops the probe with a message. Await it: it never resolves.
function fail(message) {
  shutdown(1, message);
  return new Promise(() => {});
}

// Last-chance cleanup if the process ends some other way.
process.on("exit", () => {
  if (chromeRunning) chrome.kill("SIGKILL");
  removeProfile();
});
for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) {
  process.on(signal, () => shutdown(1, "stopped by " + signal));
}
process.on("uncaughtException", (error) => shutdown(1, "probe error: " + (error?.stack || error)));
process.on("unhandledRejection", (error) => shutdown(1, "probe error: " + (error?.stack || error)));

timer = setTimeout(() => fail("timed out"), 45000);

const browserUrl = await new Promise((resolve) => {
  let text = "";
  chrome.stderr.on("data", (chunk) => {
    text += chunk;
    const match = /DevTools listening on (ws:\/\/\S+)/.exec(text);
    if (match) resolve(match[1]);
  });
  chrome.on("exit", () => {
    if (!shuttingDown) fail("chrome exited: " + text);
  });
});
const port = new URL(browserUrl).port;
const target = await (await fetch("http://127.0.0.1:" + port + "/json/new?about:blank", { method: "PUT" })).json();
socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.onopen = resolve;
  socket.onerror = reject;
});
let nextId = 0;
const pending = new Map();
socket.onmessage = (event) => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    pending.get(message.id)(message);
    pending.delete(message.id);
  }
};
function send(method, params = {}) {
  const id = ++nextId;
  socket.send(JSON.stringify({ id, method, params }));
  return new Promise((resolve) => pending.set(id, resolve));
}
async function evaluate(expression) {
  const reply = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (reply.error || reply.result.exceptionDetails) {
    return await fail("evaluate failed: " + JSON.stringify(reply.error || reply.result.exceptionDetails));
  }
  return reply.result.result.value;
}
async function waitFor(selector) {
  for (let i = 0; i < 200; i += 1) {
    if (await evaluate("document.querySelectorAll(" + JSON.stringify(selector) + ").length > 0")) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  await fail("never rendered " + selector);
}

const crumbs = `[...document.querySelectorAll(".site-nav > *")].filter((n) => !n.classList.contains("site-nav-sep"))
  .map((n) => ({ text: n.textContent, href: n.getAttribute("href"), current: n.getAttribute("aria-current") }))`;

await send("Page.enable");
await send("Runtime.enable");
await send("Page.navigate", { url: input.base + "index.html" });
await waitFor(".history-row");
const history = await evaluate(`({
  title: document.querySelector(".page-header h1").textContent,
  crumbs: ${crumbs},
  rows: document.querySelectorAll(".history-row").length,
  names: [...document.querySelectorAll(".trial-name-row .compare-link")].map((a) => a.getAttribute("href")),
  count: document.querySelector(".history-count").textContent,
})`);
const filtered = await evaluate(`(() => {
  const input = document.querySelector("#history-filter");
  input.value = ${JSON.stringify(input.filter)};
  input.dispatchEvent(new Event("input"));
  return {
    rows: document.querySelectorAll(".history-row").length,
    count: document.querySelector(".history-count").textContent,
    trials: [...new Set([...document.querySelectorAll(".history-row .trial-name")].map((n) => n.textContent))],
  };
})()`);
await evaluate(`location.hash = ${JSON.stringify("#compare=" + encodeURIComponent(input.trial))}; true`);
await waitFor(".compare-table tbody tr");
const compare = await evaluate(`(() => {
  const region = document.querySelector(".table-scroll");
  const runHead = document.querySelector(".compare-table thead th.col-run");
  const mark = document.querySelector(".compare-table tbody tr td.col-mark .history-mark").getBoundingClientRect();
  const head = document.querySelector(".compare-table thead th.col-mark").getBoundingClientRect();
  return {
    title: document.querySelector(".page-header h1").textContent,
    crumbs: ${crumbs},
    name: document.querySelector(".compare-name").textContent,
    rows: document.querySelectorAll(".compare-table tbody tr").length,
    failedRows: document.querySelectorAll(".compare-table tbody tr.is-failed").length,
    passRate: document.querySelector(".compare-stat-value").textContent,
    regionRole: region.getAttribute("role"),
    regionLabel: region.getAttribute("aria-label"),
    regionFocusable: region.tabIndex === 0,
    runSort: runHead.getAttribute("aria-sort"),
    markOffset: Math.abs((mark.left + mark.width / 2) - (head.left + head.width / 2)),
    viewport: window.innerWidth,
  };
})()`);
const sorted = await evaluate(`(() => {
  const button = [...document.querySelectorAll(".compare-table thead .sort-button")].find((b) => b.textContent.startsWith("Findings"));
  button.click();
  button.click();
  const cells = [...document.querySelectorAll(".compare-table tbody tr")].map((tr) => tr.querySelectorAll("td")[tr.children.length - 2].textContent);
  return {
    findingsSort: button.closest("th").getAttribute("aria-sort"),
    runSort: document.querySelector(".compare-table thead th.col-run").getAttribute("aria-sort"),
    findings: cells,
  };
})()`);
await evaluate(`location.hash = "#history"; true`);
await waitFor(".history-row");
const back = await evaluate(`({ title: document.querySelector(".page-header h1").textContent, rows: document.querySelectorAll(".history-row").length })`);

// One run page, with its Run details card, and the in-page Evidence link.
let run = null;
if (input.run) {
  await evaluate(`location.hash = ${JSON.stringify("#run=" + encodeURIComponent(input.run))}; true`);
  await waitFor("#run-detail #evidence");
  const card = await evaluate(`(() => {
    const cards = [...document.querySelectorAll("#run-detail > section.card")];
    const details = cards.find((c) => c.querySelector("h2")?.textContent.trim() === "Run details");
    if (!details) return { order: cards.map((c) => c.querySelector("h2")?.textContent.trim()), found: false };
    const rows = {};
    for (const tr of details.querySelectorAll("table.meta-table tr")) {
      const th = tr.querySelector("th");
      const td = tr.querySelector("td");
      rows[th.textContent.trim()] = {
        scope: th.getAttribute("scope"),
        text: td.textContent,
        links: td.querySelectorAll("a").length,
        missing: td.querySelector(".is-missing") !== null || td.classList.contains("is-missing"),
      };
    }
    const chip = details.querySelector(".trial-outcome");
    const pill = details.querySelector(".trial-suffix");
    return {
      found: true,
      order: cards.map((c) => c.querySelector("h2")?.textContent.trim()),
      rows,
      pill: pill === null ? null : pill.textContent,
      pillInName: pill !== null && pill.closest("td") === details.querySelector("tr td"),
      chip: chip === null ? null : {
        text: chip.textContent,
        classes: [...chip.classList],
        color: getComputedStyle(chip).color,
        background: getComputedStyle(chip).backgroundColor,
      },
      cellColor: getComputedStyle(details.querySelector("td")).color,
      noteText: details.querySelector(".trial-note a")?.textContent ?? null,
      noteHref: details.querySelector(".trial-note a")?.getAttribute("href") ?? null,
    };
  })()`);
  const before = await evaluate(`(() => {
    window.__hashChanges = 0;
    window.addEventListener("hashchange", () => { window.__hashChanges += 1; });
    window.scrollTo(0, 0);
    return { hash: location.hash, title: document.querySelector(".page-header h1").textContent, scrollY: window.scrollY };
  })()`);
  await evaluate(`document.querySelector("#run-detail .trial-note a").click(); true`);
  await new Promise((resolve) => setTimeout(resolve, 400));
  const after = await evaluate(`(() => {
    const evidence = document.getElementById("evidence");
    const heading = evidence === null ? null : evidence.querySelector("h2");
    const cards = [...document.querySelectorAll("#run-detail > section.card")];
    return {
      hash: location.hash,
      hashChanges: window.__hashChanges,
      title: document.querySelector(".page-header h1").textContent,
      historyRows: document.querySelectorAll(".history-row").length,
      runDetails: cards.some((c) => c.querySelector("h2")?.textContent.trim() === "Run details"),
      scrollY: window.scrollY,
      evidenceTop: evidence === null ? null : Math.round(evidence.getBoundingClientRect().top),
      focusIsEvidenceHeading: heading !== null && document.activeElement === heading,
    };
  })()`);
  run = { card, before, after, evaluators: await evaluatorsBlock() };
}

// What the Evaluators block of the open run page says besides its marks.
async function evaluatorsBlock() {
  return evaluate(`(() => {
    const block = document.querySelector("#run-detail .evaluators");
    if (block === null) return null;
    return {
      notes: [...block.children].filter((el) => el.tagName === "P").map((el) => el.textContent),
      text: block.innerText,
    };
  })()`);
}

// A run whose only evaluator stored INCONCLUSIVE and no findings.
let quiet = null;
if (input.quiet) {
  await evaluate(`location.hash = ${JSON.stringify("#run=" + encodeURIComponent(input.quiet))}; true`);
  await waitFor("#run-detail .eval-mark");
  await new Promise((resolve) => setTimeout(resolve, 300));
  quiet = {
    marks: await evaluate(`[...document.querySelectorAll("#run-detail .eval-mark")].map((el) => el.getAttribute("aria-label"))`),
    evaluators: await evaluatorsBlock(),
  };
}

process.stdout.write(JSON.stringify({ history, filtered, compare, sorted, back, run, quiet }));
await shutdown(0);
