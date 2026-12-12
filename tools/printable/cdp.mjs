// SPDX-License-Identifier: Apache-2.0
// A small Chrome DevTools protocol client with no npm packages: Node's own
// WebSocket, one headless Chrome, one page. Used by the printable-page
// prerender and its test probe.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

export async function openChrome(chromePath, { profile, javascript = true, timeoutMs = 120000 } = {}) {
  const dir = profile || mkdtempSync(join(tmpdir(), "reporter-print-"));
  const chrome = spawn(chromePath, [
    "--headless=new",
    "--no-sandbox",
    "--disable-gpu",
    "--no-first-run",
    "--no-default-browser-check",
    "--remote-debugging-port=0",
    "--window-size=1280,900",
    "--user-data-dir=" + dir,
    "about:blank",
  ], { stdio: ["ignore", "ignore", "pipe"] });
  let running = true;
  const exited = new Promise((resolve) => chrome.once("exit", () => { running = false; resolve(); }));
  const wait = (ms) => Promise.race([exited, new Promise((r) => setTimeout(r, ms))]);
  let socket = null;
  let closing = false;

  async function close() {
    if (closing) return;
    closing = true;
    clearTimeout(timer);
    try { socket?.close(); } catch { /* never opened */ }
    if (running) { chrome.kill("SIGTERM"); await wait(5000); }
    if (running) { chrome.kill("SIGKILL"); await wait(2000); }
    // Chrome writes to its profile for a moment after it stops.
    try { rmSync(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 }); } catch { /* best effort */ }
  }
  process.on("exit", () => { if (running) chrome.kill("SIGKILL"); });
  const timer = setTimeout(async () => { await close(); process.stderr.write("timed out\n"); process.exit(1); }, timeoutMs);

  const browserUrl = await new Promise((resolve, reject) => {
    let text = "";
    chrome.stderr.on("data", (chunk) => {
      text += chunk;
      const match = /DevTools listening on (ws:\/\/\S+)/.exec(text);
      if (match) resolve(match[1]);
    });
    chrome.on("exit", () => { if (!closing) reject(new Error("chrome exited: " + text)); });
  });
  socket = new WebSocket(browserUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener("open", resolve, { once: true });
    socket.addEventListener("error", reject, { once: true });
  });
  let nextId = 0;
  const pending = new Map();
  const listeners = new Set();
  socket.addEventListener("message", (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id !== undefined && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message)); else resolve(msg.result);
    } else if (msg.method) {
      for (const fn of listeners) fn(msg);
    }
  });
  const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
    const id = ++nextId;
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify(sessionId ? { id, method, params, sessionId } : { id, method, params }));
  });

  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  const page = (method, params) => send(method, params, sessionId);
  await page("Page.enable");
  await page("Runtime.enable");
  if (!javascript) await page("Emulation.setScriptExecutionDisabled", { value: true });

  async function evaluate(expression) {
    const result = await page("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw new Error("page error: " + JSON.stringify(result.exceptionDetails).slice(0, 400));
    return result.result.value;
  }

  // Navigate and wait for the load event of that navigation's own document,
  // matched by loader id, so a late event from an earlier page cannot end
  // the wait early.
  await page("Page.setLifecycleEventsEnabled", { enabled: true });
  async function goto(url) {
    let loaderId = null;
    const seen = new Set();
    let done = null;
    const loaded = new Promise((resolve) => { done = resolve; });
    const fn = (msg) => {
      if (msg.sessionId !== sessionId || msg.method !== "Page.lifecycleEvent" || msg.params.name !== "load") return;
      seen.add(msg.params.loaderId);
      if (loaderId !== null && seen.has(loaderId)) done();
    };
    listeners.add(fn);
    try {
      const result = await page("Page.navigate", { url });
      if (result.errorText) throw new Error("navigation failed: " + result.errorText);
      loaderId = result.loaderId;
      if (seen.has(loaderId)) done();
      await loaded;
    } finally {
      listeners.delete(fn);
    }
  }

  async function waitFor(expression, ms = 15000) {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (await evaluate(expression)) return true;
      await new Promise((r) => setTimeout(r, 25));
    }
    throw new Error("waited " + ms + " ms for " + expression);
  }

  function onEvent(fn) {
    listeners.add(fn);
  }

  return { page, evaluate, goto, waitFor, close, onEvent };
}
