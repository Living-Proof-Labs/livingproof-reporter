// SPDX-License-Identifier: Apache-2.0
// Opens the assembled viewer in headless Chrome behind a server that can hold
// back files, and reports what the run and history pages show while they wait
// and once they have filled in. Uses Node's built-in WebSocket and the Chrome
// DevTools protocol, so it needs no npm packages.
// stdin: {"chrome": path, "profile": optional folder, "base": "http://127.0.0.1:<port>/",
//         "run": run id to open, "filter": text typed into Find a run}
// stdout: JSON facts read from the rendered pages.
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

// The step the probe is on, so a timeout says where it stopped.
let step = "start";
timer = setTimeout(() => fail("timed out at step: " + step), 80000);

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
// While a navigation is in flight the page can briefly have no documentElement,
// so a throw from the expression counts as "not yet", not as a probe failure.
async function waitForExpression(expression) {
  const guarded = "(() => { try { return Boolean(" + expression + "); } catch { return false; } })()";
  for (let i = 0; i < 300; i += 1) {
    if (await evaluate(guarded)) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  await fail("never true: " + expression);
}
// Asked from Node, not the page: held requests can use up the browser's
// connections to the server, and a release must still get through.
const hold = () => fetch(input.base + "__hold");
const release = () => fetch(input.base + "__release");
const holdApp = () => fetch(input.base + "__hold_app");
const releaseApp = () => fetch(input.base + "__release_app");
const failSub = () => fetch(input.base + "__fail");
const failAll = () => fetch(input.base + "__fail_all");
const okAll = () => fetch(input.base + "__ok");
async function open(hash) {
  await send("Page.navigate", { url: "about:blank" });
  await send("Page.navigate", { url: input.base + "index.html" + hash });
}

await send("Page.enable");
await send("Runtime.enable");
await send("Network.enable");
await send("Network.setCacheDisabled", { cacheDisabled: true });
const facts = {};

// Run page, with every file under runs/ but the run's own run.json held back.
await send("Page.navigate", { url: input.base + "index.html" });
// Let the first page's own history reads finish before anything is held, so
// no read from a page we leave is still waiting at the server.
step = "first history";
await waitForExpression("document.documentElement.dataset.historyReady === 'true'");
step = "run page held";
await hold();
// Force the stage-1 boot cards to appear first: they already contain loading
// slots but do not yet include all the run.json cards. Keep the slow evidence
// gate closed while the full app consumes the boot result.
await holdApp();
await open("#run=" + input.run);
await waitForExpression("document.querySelector('#run-detail .loading-slot') !== null");
await releaseApp();
await waitForExpression("window.__lpAppStarted === true && window.__lpBootResult === undefined && document.querySelector('#run-detail .loading-slot') !== null");
facts.runHeld = await evaluate(`({
  summary: document.querySelector("#run-detail .summary-head") !== null,
  files: document.querySelector("#run-detail #evidence") !== null,
  provenance: document.querySelector("#run-detail .provenance") !== null,
  storedReport: document.querySelector("#run-detail .lossless") !== null,
  similarCard: document.querySelector("#run-detail .similar-runs") !== null,
  slots: [...document.querySelectorAll("#run-detail .loading-slot")].map((slot) => ({
    className: slot.className,
    busy: slot.getAttribute("aria-busy"),
    status: slot.querySelector("[role=status]")?.textContent ?? null,
    spinnerHidden: slot.querySelector(".spinner")?.getAttribute("aria-hidden") ?? null,
    height: slot.getBoundingClientRect().height,
  })),
  ready: document.documentElement.dataset.runReady ?? null,
  order: [...document.querySelectorAll("#run-detail > *")].map((node) => node.className),
})`);
await release();
step = "run page released";
await waitForExpression("document.documentElement.dataset.runReady === " + JSON.stringify(input.run));
facts.runDone = await evaluate(`({
  busy: document.querySelectorAll('[aria-busy="true"]').length,
  slots: document.querySelectorAll("#run-detail .loading-slot").length,
  similarCard: document.querySelector("#run-detail .similar-runs") !== null,
  marks: document.querySelectorAll("#run-detail .eval-mark").length,
  host: document.querySelector("#run-detail .evaluators-host .evaluators") !== null,
})`);

// History: the rows come from index.json; the marks wait on held run files.
step = "history held";
await hold();
await open("");
await waitForExpression("document.querySelectorAll('.history-row').length > 0");
await evaluate("(() => { const i = document.querySelector('#history-filter'); i.value = " + JSON.stringify(input.filter) + "; i.dispatchEvent(new Event('input')); return true; })()");
facts.historyHeld = await evaluate(`({
  rows: document.querySelectorAll(".history-row").length,
  loadingMarks: document.querySelectorAll(".history-marks.is-loading").length,
  readMissing: document.querySelectorAll(".history-marks:not(.is-loading).is-missing").length,
  busy: document.querySelectorAll('[aria-busy="true"]').length,
  status: document.querySelector(".history-loading [role=status]")?.textContent ?? null,
  ready: document.documentElement.dataset.historyReady ?? null,
})`);
await release();
step = "history released";
await waitForExpression("document.documentElement.dataset.historyReady === 'true'");
facts.historyDone = await evaluate(`({
  rows: document.querySelectorAll(".history-row").length,
  loadingMarks: document.querySelectorAll(".history-marks.is-loading").length,
  marks: document.querySelectorAll(".history-row .history-mark").length,
  busy: document.querySelectorAll('[aria-busy="true"]').length,
  filter: document.querySelector("#history-filter").value,
})`);

// Compare: both card frames and rows show from index.json; times, marks, findings, and trend fill in later.
step = "compare held";
await hold();
await open("#compare=" + encodeURIComponent(input.trial));
await waitForExpression("document.querySelectorAll('.compare-table tbody tr').length > 0");
await evaluate("(() => { const b = document.querySelector('.sort-button[data-sort-key=\"started\"]'); b.focus(); b.click(); b.click(); return true; })()");
facts.compareHeld = await evaluate(`({
  summary: document.querySelector(".compare-summary") !== null,
  table: document.querySelector(".compare-results") !== null,
  rows: document.querySelectorAll(".compare-table tbody tr").length,
  firstHref: document.querySelector(".compare-table tbody td.col-run a")?.getAttribute("href") ?? null,
  startedSort: document.querySelector('.compare-table th:has(.sort-button[data-sort-key="started"])')?.getAttribute("aria-sort") ?? null,
  busy: document.querySelectorAll('[aria-busy="true"]').length,
  status: document.querySelector(".compare-loading [role=status]")?.textContent ?? null,
  trendLoading: document.querySelector(".trend-loading") !== null,
  ready: document.documentElement.dataset.compareReady ?? null,
})`);
await release();
step = "compare released";
await waitForExpression("document.documentElement.dataset.compareReady === " + JSON.stringify(input.trial));
facts.compareDone = await evaluate(`({
  rows: document.querySelectorAll(".compare-table tbody tr").length,
  firstHref: document.querySelector(".compare-table tbody td.col-run a")?.getAttribute("href") ?? null,
  busy: document.querySelectorAll('[aria-busy="true"]').length,
  slots: document.querySelectorAll(".loading-slot").length,
  marks: document.querySelectorAll(".compare-table .history-mark").length,
  trendSvg: document.querySelector(".trend-svg") !== null,
  startedSort: document.querySelector('.compare-table th:has(.sort-button[data-sort-key="started"])')?.getAttribute("aria-sort") ?? null,
  focusedSort: document.activeElement?.getAttribute?.("data-sort-key") ?? null,
  ready: document.documentElement.dataset.compareReady ?? null,
})`);

// Failed loads replace placeholders with short error messages instead of spinning forever.
step = "run failed";
await failSub();
await open("#run=" + input.run);
await waitForExpression("document.documentElement.dataset.runReady === " + JSON.stringify(input.run));
facts.runFailed = await evaluate(`({
  busy: document.querySelectorAll('[aria-busy="true"]').length,
  slots: document.querySelectorAll(".loading-slot").length,
  errors: [...document.querySelectorAll("#run-detail .evaluator-error")].map((el) => el.textContent),
})`);

step = "history failed";
await failAll();
await open("");
await waitForExpression("document.documentElement.dataset.historyFailed === 'true'");
facts.historyFailed = await evaluate(`(() => {
  const before = {
    busy: document.querySelectorAll('[aria-busy="true"]').length,
    slots: document.querySelectorAll(".loading-slot").length,
    loadingMarks: document.querySelectorAll(".history-marks.is-loading").length,
    errors: [...document.querySelectorAll("#run-detail .evaluator-error")].map((el) => el.textContent),
  };
  const i = document.querySelector("#history-filter");
  if (i) {
    i.value = ${JSON.stringify(input.filter)};
    i.dispatchEvent(new Event("input"));
  }
  return {
    ...before,
    loadingMarksAfterFilter: document.querySelectorAll(".history-marks.is-loading").length,
  };
})()`);

step = "compare failed";
await open("#compare=" + encodeURIComponent(input.trial));
await waitForExpression("document.documentElement.dataset.compareFailed === " + JSON.stringify(input.trial));
facts.compareFailed = await evaluate(`(() => {
  const before = {
    busy: document.querySelectorAll('[aria-busy="true"]').length,
    slots: document.querySelectorAll(".loading-slot").length,
    loadingSubs: document.querySelectorAll(".compare-stat-sub.is-loading, .compare-findings-status.is-loading").length,
    loadingCells: document.querySelectorAll("td.is-loading").length,
    loadingTextLeft: document.body.innerText.includes("Loading findings"),
    errors: [...document.querySelectorAll("#run-detail .evaluator-error")].map((el) => el.textContent),
  };
  document.querySelector('.sort-button[data-sort-key="started"]')?.click();
  return {
    ...before,
    loadingCellsAfterSort: document.querySelectorAll("td.is-loading").length,
  };
})()`);
await okAll();

// Reduced motion: the spinner holds still and shows at once.
await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
step = "reduced motion";
await hold();
await open("#run=" + input.run);
await waitForExpression("document.querySelector('#run-detail .loading-slot .spinner') !== null");
facts.reduced = await evaluate(`(() => {
  const spinner = document.querySelector("#run-detail .loading-slot .spinner");
  const inner = document.querySelector("#run-detail .loading-slot .loading-inner");
  return { spinner: getComputedStyle(spinner).animationName, inner: getComputedStyle(inner).animationName, opacity: getComputedStyle(inner).opacity };
})()`);
await send("Emulation.setEmulatedMedia", { features: [] });
facts.motion = await evaluate("getComputedStyle(document.querySelector('#run-detail .loading-slot .spinner')).animationName");
await release();

// Stage-1 boot renders first cards and preserves interactions before app.js finishes downloading.
step = "boot run held";
await holdApp();
await open("#run=" + input.run);
await waitForExpression("document.querySelector('#run-detail .summary-head') !== null");
facts.bootRunHeld = await evaluate(`({
  appStarted: Boolean(window.__lpAppStarted),
  summary: document.querySelector("#run-detail .summary-head") !== null,
  detailsLoading: document.querySelector("#run-detail .run-details-loading") !== null,
  verdictClass: document.querySelector("#run-detail .summary-verdict .badge")?.className ?? null,
  timeTitle: document.querySelector("#run-detail .run-time time")?.getAttribute("title") ?? null,
})`);
await releaseApp();
await waitForExpression("document.documentElement.dataset.runReady === " + JSON.stringify(input.run));
facts.bootRunDone = await evaluate(`({
  ready: document.documentElement.dataset.runReady ?? null,
  verdictClass: document.querySelector("#run-detail .summary-verdict .badge")?.className ?? null,
  lpFont: document.documentElement.classList.contains("lp-font"),
  busy: document.querySelectorAll('[aria-busy="true"]').length,
})`);

step = "boot history held";
await holdApp();
await open("");
await waitForExpression("document.querySelectorAll('.history-row').length > 0");
facts.bootHistoryHeld = await evaluate(`(() => {
  const total = document.querySelectorAll(".history-row").length;
  const i = document.querySelector("#history-filter");
  i.value = ${JSON.stringify(input.filter)};
  i.dispatchEvent(new Event("input"));
  return {
    appStarted: Boolean(window.__lpAppStarted),
    rows: total,
    filteredRows: document.querySelectorAll(".history-row").length,
  };
})()`);
await releaseApp();
await waitForExpression("document.documentElement.dataset.historyReady === 'true'");
facts.bootHistoryDone = await evaluate(`({
  filter: document.querySelector("#history-filter").value,
  busy: document.querySelectorAll('[aria-busy="true"]').length,
})`);

step = "boot compare held";
await holdApp();
await open("#compare=" + encodeURIComponent(input.trial));
await waitForExpression("document.querySelectorAll('.compare-table tbody tr').length > 0");
await evaluate("(() => { document.querySelector('.trend-option[data-measure=\"findings\"]')?.click(); const b = document.querySelector('.sort-button[data-sort-key=\"started\"]'); b.focus(); b.click(); return true; })()");
facts.bootCompareHeld = await evaluate(`({
  appStarted: Boolean(window.__lpAppStarted),
  summary: document.querySelector(".compare-summary") !== null,
  rows: document.querySelectorAll(".compare-table tbody tr").length,
})`);
await releaseApp();
await waitForExpression("document.documentElement.dataset.compareReady === " + JSON.stringify(input.trial));
facts.bootCompareDone = await evaluate(`({
  startedSort: document.querySelector('.compare-table th:has(.sort-button[data-sort-key="started"])')?.getAttribute("aria-sort") ?? null,
  findingsPressed: document.querySelector('.trend-option[data-measure="findings"]')?.getAttribute("aria-pressed") ?? null,
  focusedSort: document.activeElement?.getAttribute?.("data-sort-key") ?? null,
  busy: document.querySelectorAll('[aria-busy="true"]').length,
})`);

process.stdout.write(JSON.stringify(facts));
await shutdown(0);
