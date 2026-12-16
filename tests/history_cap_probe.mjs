// SPDX-License-Identifier: Apache-2.0
// Opens assembled viewers in headless Chrome and reports how each one counts
// its run history: the History page, a Compare page and a run's Similar runs.
// Uses Node's built-in WebSocket and the Chrome DevTools protocol.
// stdin: {"chrome": path, "profile": optional folder,
//         "sites": {name: "http://127.0.0.1:<port>/"}, "run": run id, "trial": trial name}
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

timer = setTimeout(() => fail("timed out"), 80000);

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
let nextId = 0;
const pending = new Map();
let target = null;
const failures = [];
const requests = new Map();
// Each site gets a fresh tab, and the last one is closed, so no read a page
// left behind is still holding a connection.
async function freshTab() {
  if (target !== null) {
    socket.close();
    await fetch("http://127.0.0.1:" + port + "/json/close/" + target.id);
  }
  target = await (await fetch("http://127.0.0.1:" + port + "/json/new?about:blank", { method: "PUT" })).json();
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = reject;
  });
  socket.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.id && pending.has(message.id)) {
      pending.get(message.id)(message);
      pending.delete(message.id);
    } else if (message.method === "Network.loadingFailed") {
      failures.push(message.params.errorText + " " + (requests.get(message.params.requestId) || ""));
    } else if (message.method === "Network.requestWillBeSent") {
      requests.set(message.params.requestId, message.params.request.url);
    }
  };
  await send("Network.enable");
  await send("Page.enable");
  await send("Runtime.enable");
}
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
async function waitForExpression(expression) {
  for (let i = 0; i < 300; i += 1) {
    if (await evaluate(expression)) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  const seen = await evaluate("location.href + ' | ' + (document.querySelector('main')?.innerText ?? document.body.innerText).slice(0, 300)");
  const again = await evaluate("fetch('index.json', {cache: 'no-store'}).then((r) => r.status + ' ' + r.headers.get('content-length')).catch((e) => String(e))");
  const fromNode = await fetch(new URL("index.json", await evaluate("location.href"))).then((r) => r.status).catch((e) => String(e?.cause || e));
  await fail("never true: " + expression + "\nat " + seen + "\nagain: " + again + " node: " + fromNode + "\nfailed: " + failures.join("; "));
}
// Headless Chrome now and then aborts a fresh tab's first index.json read
// (net::ERR_ABORTED, nothing to do with the page). Open the page again once
// when that happens; the facts below come from the page that loaded.
let reopened = 0;
async function go(url, ready) {
  for (let attempt = 0; attempt < 2; attempt += 1) {
    await send("Page.navigate", { url });
    for (let i = 0; i < 300; i += 1) {
      if (await evaluate(ready)) return;
      if (attempt === 0 && (await evaluate("/Cannot load index.json/.test(document.body?.innerText ?? '')"))) break;
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    reopened += 1;
  }
  await waitForExpression(ready);
}
const text = (selector) => `document.querySelector(${JSON.stringify(selector)})?.textContent ?? null`;
const notes = (selector) => `[...document.querySelectorAll(${JSON.stringify(selector + " .history-cap-note")})].map((n) => n.textContent)`;

const facts = {};
for (const [name, base] of Object.entries(input.sites)) {
  await freshTab();
  const site = {};
  await go(base + "index.html", "document.documentElement?.dataset.historyReady === 'true'");
  site.span = await evaluate(text(".history-span"));
  site.count = await evaluate(text(".history-count"));
  site.historyNotes = await evaluate(notes("main"));
  // Follow the page's own links from here: the routes are hash changes.
  await evaluate("location.hash = " + JSON.stringify("#compare=" + encodeURIComponent(input.trial)) + ", true");
  await waitForExpression("document.querySelector('.compare-summary') !== null");
  site.compareNotes = await evaluate(notes(".compare-summary"));
  await evaluate("location.hash = " + JSON.stringify("#run=" + input.run) + ", true");
  await waitForExpression(
    "document.documentElement.dataset.runReady === " + JSON.stringify(input.run) + " && document.querySelector('.similar-runs') !== null",
  );
  site.similarNotes = await evaluate(notes(".similar-runs"));
  site.similarLine = await evaluate(text(".similar-runs .sim-line"));
  facts[name] = site;
}
facts.reopened = reopened;
process.stdout.write(JSON.stringify(facts));
await shutdown(0);
