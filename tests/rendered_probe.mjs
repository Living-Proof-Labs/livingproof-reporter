// SPDX-License-Identifier: Apache-2.0
// Opens the assembled viewer in headless Chrome and reports what the rendered
// history and compare pages show. Uses Node's built-in WebSocket and the
// Chrome DevTools protocol, so it needs no npm packages.
// stdin: {"chrome": path, "base": "http://127.0.0.1:<port>/", "trial": name, "filter": text}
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

const profile = mkdtempSync(join(tmpdir(), "reporter-chrome-"));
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

function fail(message) {
  chrome.kill();
  rmSync(profile, { recursive: true, force: true });
  process.stderr.write(message + "\n");
  process.exit(1);
}

const timer = setTimeout(() => fail("timed out"), 45000);

const browserUrl = await new Promise((resolve) => {
  let text = "";
  chrome.stderr.on("data", (chunk) => {
    text += chunk;
    const match = /DevTools listening on (ws:\/\/\S+)/.exec(text);
    if (match) resolve(match[1]);
  });
  chrome.on("exit", () => fail("chrome exited: " + text));
});
const port = new URL(browserUrl).port;
const target = await (await fetch("http://127.0.0.1:" + port + "/json/new?about:blank", { method: "PUT" })).json();
const socket = new WebSocket(target.webSocketDebuggerUrl);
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
    fail("evaluate failed: " + JSON.stringify(reply.error || reply.result.exceptionDetails));
  }
  return reply.result.result.value;
}
async function waitFor(selector) {
  for (let i = 0; i < 200; i += 1) {
    if (await evaluate("document.querySelectorAll(" + JSON.stringify(selector) + ").length > 0")) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  fail("never rendered " + selector);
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

clearTimeout(timer);
process.stdout.write(JSON.stringify({ history, filtered, compare, sorted, back }));
socket.close();
chrome.kill();
rmSync(profile, { recursive: true, force: true });
process.exit(0);
