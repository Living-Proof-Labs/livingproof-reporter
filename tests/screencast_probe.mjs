// SPDX-License-Identifier: Apache-2.0
// Opens the assembled viewer in headless Chrome and reports how the run page
// shows a stored screencast, and that a run without one shows nothing new.
// Uses Node's built-in WebSocket and the Chrome DevTools protocol.
// stdin: {"chrome": path, "profile": optional folder, "base": "http://127.0.0.1:<port>/",
//         "run": run id with a video, "plain": run id without one}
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
async function open(id) {
  await send("Page.navigate", { url: "about:blank" });
  await send("Page.navigate", { url: input.base + "index.html#run=" + id });
  await waitForExpression("document.documentElement.dataset.runReady === " + JSON.stringify(id));
}

await send("Page.enable");
await send("Runtime.enable");
const facts = {};
await open(input.run);
await waitForExpression("(document.querySelector('#run-detail video.screencast-video')?.readyState ?? 0) >= 1");
facts.video = await evaluate(`(() => {
  const card = document.querySelector("#run-detail .screencast").closest("section");
  const video = card.querySelector("video");
  const source = video.querySelector("source");
  const byId = (id) => (id ? document.getElementById(id)?.textContent ?? null : null);
  const fileLinks = [...document.querySelectorAll("#evidence a")].map((a) => a.getAttribute("href"));
  return {
    cardHeading: card.querySelector("h2").textContent,
    afterHeading: card.querySelector("h2").nextElementSibling.className,
    cardIndex: [...document.querySelectorAll("#run-detail > *")].indexOf(card),
    controls: video.controls,
    preload: video.getAttribute("preload"),
    playsinline: video.hasAttribute("playsinline"),
    label: byId(video.getAttribute("aria-labelledby")),
    describedBy: byId(video.getAttribute("aria-describedby")),
    src: source.getAttribute("src"),
    type: source.getAttribute("type"),
    fallback: video.querySelector("a")?.getAttribute("href") ?? null,
    duration: video.duration,
    inFiles: fileLinks.filter((href) => href === source.getAttribute("src")).length,
    count: document.querySelectorAll("#run-detail video").length,
  };
})()`);
await open(input.plain);
facts.plain = await evaluate("({ figures: document.querySelectorAll('#run-detail .screencast, #run-detail video').length, details: document.querySelector('#run-detail .run-details, #run-detail section h2') !== null })");
process.stdout.write(JSON.stringify(facts));
await shutdown(0);
