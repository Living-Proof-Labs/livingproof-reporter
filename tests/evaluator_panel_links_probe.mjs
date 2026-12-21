// SPDX-License-Identifier: Apache-2.0
// Opens assembled multi-run and single-run viewer pages in headless Chrome and
// verifies evaluator-ID hash routing, Back/Forward navigation, same-label
// reviews, stacked-review stability, shareable panel links, unchanged
// review-instructions link, no media playback, print hiding, reduced motion,
// and narrow-viewport layout.
// stdin: {"chrome": path, "profile": optional folder, "multiBase": url,
//         "singleBase": url, "runId": id, "stackedRunId": id, "otherRunId": id,
//         "firstId": id, "secondId": id, "stackedId": id, "sharedLabel": str,
//         "reviewHref": str}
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
    // Ignore close errors during shutdown.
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
  for (let i = 0; i < 300; i += 1) {
    if (await evaluate(guarded)) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  await fail("never true: " + expression);
}
async function waitFrames(count = 2) {
  await evaluate(`new Promise((resolve) => {
    let left = ${count};
    function tick() {
      left -= 1;
      if (left <= 0) resolve(true);
      else requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  })`);
}
async function navigate(url, readyExpr) {
  await send("Page.navigate", { url: "about:blank" });
  await send("Page.navigate", { url });
  await waitForExpression(readyExpr);
  await waitFrames(3);
}

const readState = `(() => {
  const disclosures = [...document.querySelectorAll("#run-detail .eval-disclosure")];
  const marks = [...document.querySelectorAll("#run-detail .eval-mark")];
  const panels = [...document.querySelectorAll("#run-detail .eval-tabpanel")];
  const openIds = disclosures.filter((d) => d.open).map((d) => d.dataset.evaluatorId || null);
  const landedIds = disclosures.filter((d) => d.hasAttribute("data-landed")).map((d) => d.dataset.evaluatorId || null);
  const focusedDisclosure = document.activeElement?.closest?.(".eval-disclosure") || null;
  const shareLinks = panels.map((p) => {
    const a = p.querySelector(".eval-share-link");
    const btn = p.querySelector(".eval-panel-actions .copy-btn");
    const actions = p.querySelector(".eval-panel-actions");
    return {
      href: a ? a.getAttribute("href") : null,
      text: a ? a.textContent : null,
      ariaLabel: a ? a.getAttribute("aria-label") : null,
      copyLabel: btn ? btn.getAttribute("aria-label") : null,
      actionsDisplay: actions ? getComputedStyle(actions).display : null,
    };
  });
  const reviewLink = document.querySelector("#run-detail .review-instructions-title a");
  const video = document.querySelector("#run-detail video");
  const landedMark = document.querySelector("#run-detail .eval-disclosure[data-landed] > .eval-mark");
  return {
    hash: location.hash,
    title: document.querySelector(".page-header h1")?.textContent || null,
    evaluatorIds: disclosures.map((d) => d.dataset.evaluatorId || null),
    openIds,
    shownPanels: panels.filter((p) => !p.hidden).length,
    landedIds,
    focusedId: focusedDisclosure ? focusedDisclosure.dataset.evaluatorId || null : null,
    focusedIsMark: Boolean(document.activeElement?.classList?.contains("eval-mark")),
    tabindexes: marks.map((m) => m.tabIndex),
    shareLinks,
    reviewHref: reviewLink ? reviewLink.getAttribute("href") : null,
    reviewText: reviewLink ? reviewLink.textContent : null,
    videoPaused: video ? video.paused : null,
    videoTime: video ? video.currentTime : null,
    videoPlays: window.__videoPlayCount || 0,
    runMarker: window.__runMarker || null,
    landedAnimation: landedMark ? getComputedStyle(landedMark).animationName : null,
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  };
})()`;

const attachVideoSpy = `(() => {
  window.__runMarker = document.querySelector("#run-detail .evaluators");
  return true;
})()`;

const sameMarker = `window.__runMarker === document.querySelector("#run-detail .evaluators")`;

await send("Page.enable");
await send("Runtime.enable");
await send("Page.addScriptToEvaluateOnNewDocument", {
  source: `(() => {
    window.__videoPlayCount = 0;
    const origPlay = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function (...args) {
      window.__videoPlayCount += 1;
      return origPlay.apply(this, args);
    };
    document.addEventListener("play", () => { window.__videoPlayCount += 1; }, true);
  })();`,
});
const out = {};

const runReady = (id) => `document.documentElement.dataset.runReady === ${JSON.stringify(id)} && document.querySelectorAll("#run-detail .eval-disclosure").length > 0`;
const secondUrl = `${input.multiBase}index.html#run=${encodeURIComponent(input.runId)}&evaluator=${encodeURIComponent(input.secondId)}`;
await navigate(secondUrl, runReady(input.runId));
await evaluate(attachVideoSpy);
out.freshSecond = await evaluate(readState);
out.freshSecond.sameNode = await evaluate(sameMarker);

// Switch hash across evaluators and run-only, then exercise Back/Forward without reloading.
await evaluate(`location.hash = ${JSON.stringify("#run=" + encodeURIComponent(input.runId) + "&evaluator=" + encodeURIComponent(input.firstId))}; true`);
await waitFrames(3);
out.hashToFirst = await evaluate(readState);
out.hashToFirst.sameNode = await evaluate(sameMarker);

await evaluate(`location.hash = ${JSON.stringify("#run=" + encodeURIComponent(input.runId))}; true`);
await waitFrames(3);
out.hashToRunOnly = await evaluate(readState);
out.hashToRunOnly.sameNode = await evaluate(sameMarker);

await evaluate(`history.back(); true`);
await waitFrames(4);
out.afterBackToFirst = await evaluate(readState);
out.afterBackToFirst.sameNode = await evaluate(sameMarker);

await evaluate(`history.back(); true`);
await waitFrames(4);
out.afterBackToSecond = await evaluate(readState);
out.afterBackToSecond.sameNode = await evaluate(sameMarker);

await evaluate(`history.forward(); true`);
await waitFrames(4);
out.afterForwardToFirst = await evaluate(readState);
out.afterForwardToFirst.sameNode = await evaluate(sameMarker);

// Open the first panel manually from a plain #run= URL, click its share link, and confirm hash updates and Back closes it.
await navigate(`${input.multiBase}index.html#run=${encodeURIComponent(input.runId)}`, runReady(input.runId));
await evaluate(`document.querySelector(${JSON.stringify('#run-detail .eval-disclosure[data-evaluator-id="' + input.firstId + '"] > .eval-mark')}).click(); true`);
await waitFrames(2);
await evaluate(`document.querySelector("#run-detail .eval-tabpanel:not([hidden]) .eval-share-link").click(); true`);
await waitFrames(3);
out.afterShareClick = await evaluate(readState);
await evaluate(`history.back(); true`);
await waitFrames(4);
out.afterShareBack = await evaluate(readState);

// Stacked run: earlier IDs stay valid even though a new same-label review sits at index 0.
const stackedFirstUrl = `${input.multiBase}index.html#run=${encodeURIComponent(input.stackedRunId)}&evaluator=${encodeURIComponent(input.firstId)}`;
await navigate(stackedFirstUrl, runReady(input.stackedRunId));
out.stackedFirst = await evaluate(readState);

const stackedNewUrl = `${input.multiBase}index.html#run=${encodeURIComponent(input.stackedRunId)}&evaluator=${encodeURIComponent(input.stackedId)}`;
await navigate(stackedNewUrl, runReady(input.stackedRunId));
out.stackedNew = await evaluate(readState);

// Unknown evaluator ID, display-name-instead-of-ID, malformed encoding, and duplicate evaluator params open the run with no panel selected.
const unknownUrl = `${input.multiBase}index.html#run=${encodeURIComponent(input.runId)}&evaluator=does-not-exist`;
await navigate(unknownUrl, runReady(input.runId));
out.unknown = await evaluate(readState);

const labelUrl = `${input.multiBase}index.html#run=${encodeURIComponent(input.runId)}&evaluator=${encodeURIComponent(input.sharedLabel)}`;
await navigate(labelUrl, runReady(input.runId));
out.byDisplayLabel = await evaluate(readState);

const malformedUrl = `${input.multiBase}index.html#run=${encodeURIComponent(input.runId)}&evaluator=%E0%A4%A`;
await navigate(malformedUrl, runReady(input.runId));
out.malformedEval = await evaluate(readState);

const dupUrl = `${input.multiBase}index.html#run=${encodeURIComponent(input.runId)}&evaluator=${encodeURIComponent(input.firstId)}&evaluator=${encodeURIComponent(input.secondId)}`;
await navigate(dupUrl, runReady(input.runId));
out.duplicateEval = await evaluate(readState);

// Existing compare link still works.
await navigate(`${input.multiBase}index.html#compare=${encodeURIComponent(input.trial)}`, `Boolean(document.documentElement.dataset.compareReady)`);
out.compareTitle = await evaluate(`document.querySelector(".page-header h1")?.textContent || null`);

// Narrow mobile viewport with open panel and share link bar.
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: false });
await navigate(secondUrl, runReady(input.runId));
out.narrow = await evaluate(readState);
await send("Emulation.clearDeviceMetricsOverride");

// Reduced motion disables the landing animation.
await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
await navigate(secondUrl, runReady(input.runId));
await evaluate(`document.activeElement?.blur?.(); true`);
await waitFrames(2);
out.reducedMotion = await evaluate(readState);

// Print media hides .eval-panel-actions and keeps every evaluator panel expanded.
await send("Emulation.setEmulatedMedia", { media: "print" });
await navigate(secondUrl, runReady(input.runId));
out.print = await evaluate(readState);
await send("Emulation.setEmulatedMedia", { media: "screen" });

// Single-run report: #run=<id>&evaluator=<id2>, bare #evaluator=<id1>, wrong run id.
const singleReady = runReady(input.runId);
await navigate(`${input.singleBase}index.html#run=${encodeURIComponent(input.runId)}&evaluator=${encodeURIComponent(input.secondId)}`, singleReady);
out.singleByRunAndEval = await evaluate(readState);

await evaluate(`location.hash = ${JSON.stringify("#evaluator=" + encodeURIComponent(input.firstId))}; true`);
await waitFrames(3);
out.singleBareEval = await evaluate(readState);

await evaluate(`history.back(); true`);
await waitFrames(4);
out.singleBack = await evaluate(readState);

await navigate(`${input.singleBase}index.html#run=${encodeURIComponent(input.otherRunId)}&evaluator=${encodeURIComponent(input.secondId)}`, singleReady);
out.singleWrongRun = await evaluate(readState);


// A run whose schema check is still pending when a panel share link is followed:
// hold run.schema.json until the panels are drawn and the link has been clicked.
await send("Page.addScriptToEvaluateOnNewDocument", {
  source: `(() => {
    const origFetch = window.fetch;
    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    window.__releaseSchema = () => release();
    window.__schemaHeld = false;
    window.fetch = function (input, init) {
      const url = typeof input === "string" ? input : (input && input.url) || "";
      if (url.endsWith("run.schema.json")) {
        window.__schemaHeld = true;
        return gate.then(() => origFetch.call(this, input, init));
      }
      return origFetch.call(this, input, init);
    };
  })();`,
});

async function heldSchemaPanelClick(base, id, evaluatorId) {
  await send("Page.navigate", { url: "about:blank" });
  await send("Page.navigate", { url: `${base}index.html#run=${encodeURIComponent(id)}` });
  await waitForExpression(
    `window.__schemaHeld === true && document.querySelectorAll("#run-detail .eval-disclosure").length > 0 && !document.documentElement.dataset.runReady && !document.documentElement.dataset.runFailed`,
  );
  const before = await evaluate(`(() => ({
    ready: document.documentElement.dataset.runReady || null,
    failed: document.documentElement.dataset.runFailed || null,
  }))()`);
  await evaluate(`document.querySelector("#run-detail .eval-share-link").closest(".eval-panel").querySelector(".eval-share-link") && true`);
  await evaluate(`location.hash = ${JSON.stringify("#run=" + encodeURIComponent(id) + "&evaluator=" + encodeURIComponent(evaluatorId))}; true`);
  await waitFrames(3);
  const during = await evaluate(readState);
  await evaluate(`window.__releaseSchema(); true`);
  await waitForExpression(
    `document.documentElement.dataset.runReady === ${JSON.stringify(id)} || document.documentElement.dataset.runFailed === ${JSON.stringify(id)}`,
  );
  await waitFrames(3);
  const after = await evaluate(`(() => ({
    ready: document.documentElement.dataset.runReady || null,
    failed: document.documentElement.dataset.runFailed || null,
    detailText: document.querySelector("#run-detail")?.textContent?.slice(0, 200) || null,
    panels: document.querySelectorAll("#run-detail .eval-disclosure").length,
    hash: location.hash,
  }))()`);
  return { before, duringOpenIds: during.openIds, duringHash: during.hash, after };
}

out.heldSchemaValid = await heldSchemaPanelClick(input.multiBase, input.runId, input.firstId);
out.heldSchemaInvalid = await heldSchemaPanelClick(input.invalidBase, input.runId, input.firstId);

process.stdout.write(JSON.stringify(out));
await shutdown(0);
