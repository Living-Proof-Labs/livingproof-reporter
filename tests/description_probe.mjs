// SPDX-License-Identifier: Apache-2.0
// Opens the assembled viewer (and optional static printable pages) in headless
// Chrome and extracts "What this run does" card facts. Also supports checking an
// in-flight loading placeholder before releasing the HTTP gate.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const input = JSON.parse(await new Promise((resolve) => {
  let text = "";
  process.stdin.on("data", (chunk) => (text += chunk));
  process.stdin.on("end", () => resolve(text));
}));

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

async function shutdown(code, message) {
  if (shuttingDown) return new Promise(() => {});
  shuttingDown = true;
  clearTimeout(timer);
  try {
    socket?.close();
  } catch {
    // Ignore close errors if never opened.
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

function fail(message) {
  shutdown(1, message);
  return new Promise(() => {});
}

process.on("exit", () => {
  if (chromeRunning) chrome.kill("SIGKILL");
  removeProfile();
});
for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) {
  process.on(signal, () => shutdown(1, "stopped by " + signal));
}
process.on("uncaughtException", (error) => shutdown(1, "probe error: " + (error?.stack || error)));
process.on("unhandledRejection", (error) => shutdown(1, "probe error: " + (error?.stack || error)));

timer = setTimeout(() => fail("timed out"), 60000);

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

async function waitForExpression(expression) {
  const guarded = "(() => { try { return Boolean(" + expression + "); } catch { return false; } })()";
  for (let i = 0; i < 400; i += 1) {
    if (await evaluate(guarded)) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  await fail("never true: " + expression);
}

const READ_DOM = `(() => {
  const detail = document.getElementById("run-detail") || document.querySelector("main");
  const card = document.querySelector(".card.what-this-run-does");
  const headings = Array.from(detail.querySelectorAll(":scope > .card > h2, :scope > details.card > summary")).map((el) => el.textContent);
  const h2Headings = Array.from(detail.querySelectorAll(":scope > .card > h2")).map((el) => el.textContent);
  let cardInfo = null;
  if (card) {
    const world = card.querySelector(".description-world");
    cardInfo = {
      heading: card.querySelector("h2")?.textContent ?? null,
      headingLevels: Array.from(card.querySelectorAll("h2, h3, h4, h5, h6")).map((h) => Number(h.tagName.slice(1))),
      title: card.querySelector(".description-title")?.textContent ?? null,
      meta: Array.from(card.querySelectorAll("#review-scenario > .description-meta .stored-id")).map((el) => el.textContent),
      metaTable: Array.from(card.querySelectorAll("#review-scenario > .meta-table tr")).map((tr) => [
        tr.querySelector("th")?.textContent ?? null,
        tr.querySelector("td")?.textContent ?? null,
      ]),
      description: card.querySelector("#review-scenario > .description-text")?.textContent ?? null,
      criteriaLabel: card.querySelector("#review-scenario > .description-label")?.textContent ?? null,
      criteria: Array.from(card.querySelectorAll(".criteria-list li")).map((li) => li.textContent),
      world: world && !world.querySelector(".review-guide-missing") ? {
        label: world.querySelector(".review-guide-label")?.textContent ?? null,
        title: world.querySelector(".description-world-title")?.textContent ?? null,
        meta: Array.from(world.querySelectorAll(".description-meta .stored-id")).map((el) => el.textContent),
        description: world.querySelector(".description-text")?.textContent ?? null,
      } : null,
      errors: Array.from(card.querySelectorAll(".evaluator-error")).map((el) => el.textContent),
      visible: card.checkVisibility(),
      text: card.innerText,
    };
  }
  const files = Array.from(document.querySelectorAll("#evidence .file-item a")).map((a) => a.textContent);
  return {
    headings,
    h2Headings,
    hasCard: card !== null,
    card: cardInfo,
    files,
    horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth,
  };
})()`;

await send("Page.enable");
await send("Runtime.enable");

const out = { cases: [], staticCases: [] };

for (const item of input.cases || []) {
  const width = item.width || 1280;
  const height = item.height || 900;
  await send("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: 1,
    mobile: width < 600,
  });
  await send("Emulation.setEmulatedMedia", { media: item.media || "screen" });
  await send("Page.navigate", { url: "about:blank" });
  await send("Page.navigate", { url: item.url });

  let loadingSeen = null;
  if (item.holdFile) {
    await waitForExpression("Boolean(document.querySelector('.card.description-loading'))");
    loadingSeen = await evaluate(`(() => {
      const slot = document.querySelector(".card.description-loading");
      return {
        exists: slot !== null,
        note: slot?.querySelector(".loading-note")?.textContent ?? null,
        busy: slot?.getAttribute("aria-busy") ?? null,
      };
    })()`);
    await fetch(item.releaseUrl, { method: "POST" });
  }

  await waitForExpression("document.documentElement.dataset.runReady === " + JSON.stringify(item.runId));

  if (item.theme) {
    await evaluate("(() => { const el = document.getElementById('theme-' + " + JSON.stringify(item.theme) + "); if (el) { el.checked = true; el.dispatchEvent(new Event('change', { bubbles: true })); } })()");
    await new Promise((resolve) => setTimeout(resolve, 100));
  }

  const dom = await evaluate(READ_DOM);
  if (item.screenshot) {
    const shot = await send("Page.captureScreenshot", {
      format: "png",
      captureBeyondViewport: Boolean(item.fullPage),
    });
    writeFileSync(item.screenshot, Buffer.from(shot.result.data, "base64"));
  }
  out.cases.push({ name: item.name || item.runId, loadingSeen, ...dom });
}

for (const item of input.staticCases || []) {
  await send("Emulation.setDeviceMetricsOverride", {
    width: item.width || 1280,
    height: item.height || 900,
    deviceScaleFactor: 1,
    mobile: false,
  });
  await send("Emulation.setEmulatedMedia", { media: "screen" });
  await send("Page.navigate", { url: "about:blank" });
  await send("Page.navigate", { url: item.url });
  await waitForExpression("document.readyState === 'complete'");
  const dom = await evaluate(READ_DOM);
  if (item.screenshot) {
    const shot = await send("Page.captureScreenshot", {
      format: "png",
      captureBeyondViewport: Boolean(item.fullPage),
    });
    writeFileSync(item.screenshot, Buffer.from(shot.result.data, "base64"));
  }
  out.staticCases.push({ name: item.name, ...dom });
}

process.stdout.write(JSON.stringify(out));
await shutdown(0);
