// SPDX-License-Identifier: Apache-2.0
// Opens the assembled viewer in headless Chrome and reports how the Files card
// starts collapsed, opens from the Run details note and from a #evidence link,
// and opens for print. Uses Node's built-in WebSocket and the Chrome DevTools protocol.
// stdin: {"chrome": path, "profile": optional folder, "base": "http://127.0.0.1:<port>/", "run": run id}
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
async function open() {
  await send("Page.navigate", { url: "about:blank" });
  await send("Page.navigate", { url: input.base + "index.html#run=" + input.run });
  await waitForExpression("document.documentElement.dataset.runReady === " + JSON.stringify(input.run));
}
const state = `(() => {
  const card = document.getElementById("evidence");
  return {
    tag: card.tagName,
    open: card.open,
    summary: card.querySelector("summary").textContent,
    label: card.querySelector("summary").getAttribute("aria-label"),
    items: card.querySelectorAll(".file-item").length,
    shown: card.querySelector(".file-list").checkVisibility(),
    hash: location.hash,
    focusOnSummary: document.activeElement === card.querySelector("summary"),
    title: document.querySelector(".page-header h1").textContent,
  };
})()`;

await send("Page.enable");
await send("Runtime.enable");
const facts = { artifacts: 0 };
await open();
facts.artifacts = await evaluate("fetch('runs/" + input.run + "/run.json').then((r) => r.json()).then((run) => run.artifacts.length)");
facts.atRest = await evaluate(state);
await evaluate("document.querySelector('#run-detail a[href=\"#evidence\"]').click(), true");
await new Promise((resolve) => setTimeout(resolve, 200));
facts.afterNote = await evaluate(state);
await open();
await evaluate("location.hash = '#evidence', true");
await waitForExpression("document.getElementById('evidence')?.open === true");
await new Promise((resolve) => setTimeout(resolve, 200));
facts.afterHash = await evaluate(state);
await send("Emulation.setEmulatedMedia", { media: "print" });
await open();
facts.print = await evaluate(state);
process.stdout.write(JSON.stringify(facts));
await shutdown(0);
