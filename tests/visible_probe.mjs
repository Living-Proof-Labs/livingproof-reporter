// SPDX-License-Identifier: Apache-2.0
// Opens one assembled single-run report in headless Chrome and reports what a
// reader can see on its run page. Uses Node's built-in WebSocket and the
// Chrome DevTools protocol, so it needs no npm packages.
// stdin: {"chrome": path, "profile": optional folder, "base": "http://127.0.0.1:<port>/"}
// stdout: the page text at rest, with each evaluator open and with Provenance
// open, and the file and copy-button labels.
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
    // Placeholders mark a page still filling in with aria-busy; wait them out.
    if (await evaluate("document.querySelectorAll(" + JSON.stringify(selector) + ").length > 0 && !document.querySelector('[aria-busy=\"true\"]')")) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  await fail("never rendered " + selector);
}

await send("Page.enable");
await send("Runtime.enable");
await send("Page.navigate", { url: input.base + "index.html" });
await waitFor("#run-detail .summary-head");
await waitFor("#run-detail #evidence");
await new Promise((resolve) => setTimeout(resolve, 400));
const visible = await evaluate(`(async () => {
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const detail = () => document.getElementById("run-detail");
  const marks = () => [...document.querySelectorAll("#run-detail .eval-mark")];
  const out = { rest: document.body.innerText, evaluators: [], evidence: [] };
  for (let i = 0; i < marks().length; i += 1) {
    marks()[i].click();
    await sleep(150);
    out.evaluators.push(document.body.innerText);
    out.evidence.push([...document.querySelectorAll("#run-detail .eval-tabpanel:not([hidden]) .evaluator-evidence li")].map((li) => li.firstChild.textContent));
    marks()[i].click();
    await sleep(100);
  }
  const prov = detail().querySelector("details.provenance");
  prov.open = true;
  await sleep(100);
  out.withProvenance = document.body.innerText;
  out.provenanceRows = [...prov.querySelectorAll("tr")].map((tr) => tr.querySelector("th").textContent.trim());
  prov.open = false;
  out.files = [...detail().querySelectorAll("#evidence .file-item > a")].map((a) => ({ text: a.textContent, title: a.title }));
  out.copy = [...detail().querySelectorAll(".copy-btn")].map((button) => ({
    label: button.getAttribute("aria-label"),
    siblings: button.parentElement.querySelectorAll(".copy-btn").length,
  }));
  out.cards = [...detail().querySelectorAll(":scope > .card")].map((c) => (c.querySelector(":scope > h2") || c.querySelector(":scope > summary"))?.textContent.trim());
  out.titleTip = detail().querySelector(".summary-head .run-title").title;
  return out;
})()`);
process.stdout.write(JSON.stringify(visible));
await shutdown(0);
