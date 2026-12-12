// SPDX-License-Identifier: Apache-2.0
// Opens assembled reports in headless Chrome and reports what evaluator views
// do in their sandboxed frames: that the frame loads, gets its data, follows
// the theme, and that the generic display takes over when there is no view or
// the view fails. The browser start-up and clean-up are the same as in
// rendered_probe.mjs. Needs no npm packages.
// stdin: {"chrome": path, "profile": folder, "views": base URL of a report with
//         views, "plain": base URL of the same results without views,
//         "broken": base URL of a report whose view never starts,
//         "advisory": run id, "replay": run id, "media": run id}
// stdout: JSON facts read from the pages.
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
  // Keep the sandboxed view frame in the page's process, so the probe can read
  // it from the page's frame tree. The sandbox itself is unchanged.
  "--disable-features=IsolateSandboxedIframes",
  "--disable-site-isolation-trials",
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


const RUN_SELECTOR = "#run-detail .summary-head";
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function openRun(base, id) {
  await send("Page.navigate", { url: base + "index.html#run=" + encodeURIComponent(id) });
  await sleep(300);
  await waitFor(RUN_SELECTOR);
}

async function waitForExpression(expression, tries = 160) {
  for (let i = 0; i < tries; i += 1) {
    if (await evaluate(expression)) return true;
    await sleep(50);
  }
  return false;
}

// The lantern panel and what the page shows in it.
const lanternState = `(() => {
  const panels = [...document.querySelectorAll("#run-detail .eval-tabpanel")];
  const marks = [...document.querySelectorAll("#run-detail .eval-mark")];
  const at = marks.findIndex((m) => m.getAttribute("aria-label").startsWith("Example Lantern Check"));
  const other = marks.findIndex((m) => m.getAttribute("aria-label").startsWith("Example Path Check"));
  const body = panels[at].querySelector(".eval-panel");
  const frame = body.querySelector("iframe");
  const fields = body.querySelector(":scope > .eval-fields");
  const otherBody = panels[other].querySelector(".eval-panel");
  return {
    at, other,
    state: body.dataset.view ?? null,
    frame: frame === null ? null : {
      sandbox: frame.getAttribute("sandbox"),
      src: frame.getAttribute("src"),
      title: frame.title,
      height: frame.getBoundingClientRect().height,
      width: frame.getBoundingClientRect().width,
      panelWidth: body.getBoundingClientRect().width,
    },
    fieldsOpen: fields === null ? null : fields.open,
    fieldsCard: fields === null ? false : fields.querySelector(".evaluator-card") !== null,
    genericCard: body.querySelector(".evaluator-card") !== null,
    genericText: (body.querySelector(".evaluator-card")?.textContent ?? "").length,
    note: body.querySelector(".eval-view-note")?.textContent ?? null,
    otherFrame: otherBody.querySelector("iframe") !== null,
    otherCard: otherBody.querySelector(".evaluator-card") !== null,
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  };
})()`;

async function openLantern() {
  await evaluate(`(() => { const m = [...document.querySelectorAll("#run-detail .eval-mark")].find((m) => m.getAttribute("aria-label").startsWith("Example Lantern Check")); m.click(); return true; })()`);
  await sleep(300);
}

// Code that runs inside the view's frame, in an isolated world, so the test
// reads the frame's own document without the view's help.
async function inFrame(expression, entry = "/view/index.html") {
  const tree = await send("Page.getFrameTree");
  const children = tree.result.frameTree.childFrames || [];
  const child = children.find((c) => c.frame.url.includes(entry));
  if (!child) return { missing: true };
  const world = await send("Page.createIsolatedWorld", { frameId: child.frame.id, worldName: "probe" });
  const reply = await send("Runtime.evaluate", {
    expression, contextId: world.result.executionContextId, awaitPromise: true, returnByValue: true, userGesture: true,
  });
  if (reply.error || reply.result.exceptionDetails) {
    return await fail("frame evaluate failed: " + JSON.stringify(reply.error || reply.result.exceptionDetails));
  }
  return reply.result.result.value;
}

// The frame's height on the page beside the height of the view's content,
// read inside the frame without the view's help.
async function sizing() {
  await sleep(300);
  const frame = await evaluate(`(() => {
    const f = document.querySelector("#run-detail .eval-panel[data-view] iframe");
    return f === null ? null : Math.round(f.getBoundingClientRect().height);
  })()`);
  const inner = await inFrame(`(() => {
    const main = document.querySelector("main");
    return {
      content: Math.ceil(main.getBoundingClientRect().bottom),
      viewport: window.innerHeight,
      scrolls: document.documentElement.scrollHeight > window.innerHeight + 1,
    };
  })()`);
  return { frame, ...inner };
}

// Adds or removes a block of the given height at the end of the view, as a
// view whose content grows or shrinks after it drew.
async function padView(px) {
  await inFrame(`(() => {
    document.getElementById("probe-pad")?.remove();
    if (${px} > 0) {
      const pad = document.createElement("div");
      pad.id = "probe-pad";
      pad.style.height = "${px}px";
      document.querySelector("main").appendChild(pad);
    }
    return true;
  })()`);
}

await send("Page.enable");
await send("Runtime.enable");

// 1. A report with views: the replay run.
await openRun(input.views, input.replay);
const readyInTime = await waitForExpression(`document.querySelector('#run-detail .eval-panel[data-view="ready"]') !== null`);
const closed = await evaluate(lanternState);
await openLantern();
const replay = { readyInTime, closed, opened: await evaluate(lanternState) };
replay.frame = await inFrame(`(async () => {
  const slider = document.querySelector('input[type="range"]');
  const now = () => document.querySelector(".now")?.textContent ?? null;
  const first = now();
  slider.value = "3";
  slider.dispatchEvent(new Event("input"));
  const moved = now();
  const style = document.documentElement.style;
  // The frame is a sandbox without same origin: its origin is opaque and the
  // page around it is out of reach.
  let parentReachable = true;
  try { void window.parent.document.title; } catch { parentReachable = false; }
  // A file the reporter did not list for this view is refused; a listed one is passed.
  const ask = (path, id) => new Promise((resolve) => {
    const onReply = (event) => {
      const m = event.data;
      if (m && m.protocol === "livingproof-view/1" && m.type === "file" && m.id === id) {
        window.removeEventListener("message", onReply);
        resolve({ ok: m.ok, length: typeof m.text === "string" ? m.text.length : 0 });
      }
    };
    window.addEventListener("message", onReply);
    window.parent.postMessage({ protocol: "livingproof-view/1", type: "read", id, path }, "*");
  });
  return {
    origin: self.origin,
    parentReachable,
    csp: document.querySelector('meta[http-equiv="Content-Security-Policy"]')?.getAttribute("content") ?? null,
    sliderMax: slider.max,
    events: document.querySelectorAll(".events li").length,
    first, moved,
    current: document.querySelector(".events li.is-now")?.textContent ?? null,
    surface: style.getPropertyValue("--surface"),
    scheme: document.documentElement.dataset.scheme ?? null,
    title: document.querySelector("h2")?.textContent ?? null,
    refused: await ask("../../index.json", 9001),
    otherRun: await ask("runs/01a26a00-0000-7000-8000-000000000005/run.json", 9002),
    allowed: await ask("evaluators/example-lantern-check/output/events.json", 9003),
  };
})()`);
// The frame fits the content, and follows it when the content grows and shrinks.
replay.sizes = { opened: await sizing() };
await padView(600);
replay.sizes.grown = await sizing();
await padView(0);
replay.sizes.shrunk = await sizing();
// A link the view opens in a new tab works and escapes the sandbox, but the
// view cannot send the report itself somewhere else.
const reportUrl = await evaluate("location.href.split('#')[0]");
const popupUrl = reportUrl + "#popup-from-view";
const opened = await inFrame(`(() => {
  const w = window.open(${JSON.stringify(popupUrl)}, "_blank");
  let top = "no error";
  try { window.top.location.href = "about:blank#navigated-by-view"; } catch (error) { top = error.name; }
  return { popup: w !== null, top };
})()`);
await sleep(1200);
const targets = await (await fetch("http://127.0.0.1:" + port + "/json/list")).json();
const popupTarget = targets.find((t) => t.type === "page" && t.url.endsWith("#popup-from-view"));
let popupFacts = null;
if (popupTarget) {
  const ws = new WebSocket(popupTarget.webSocketDebuggerUrl);
  await new Promise((resolve) => ws.addEventListener("open", resolve));
  popupFacts = await new Promise((resolve) => {
    ws.addEventListener("message", (event) => {
      const reply = JSON.parse(event.data);
      if (reply.id === 1) resolve(reply.result.result.value);
    });
    ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { returnByValue: true, expression: "({ origin: self.origin, title: document.title })" } }));
  });
  ws.close();
  await fetch("http://127.0.0.1:" + port + "/json/close/" + popupTarget.id);
}
replay.popup = {
  ...opened,
  opened: popupTarget !== undefined,
  popupOrigin: popupFacts?.origin ?? null,
  reportUrlAfter: await evaluate("location.href"),
  reportUrl: reportUrl + (await evaluate("location.hash")),
};
// The view is told the page's own address, and hears when the run changes.
const runLinkText = `(() => { const p = document.querySelector(".runlink"); const a = p && p.querySelector("a"); return { text: p ? p.textContent : null, href: a ? a.href : null, target: a ? a.target : null, rel: a ? a.rel : null }; })()`;
replay.pageUrl = {
  expected: await evaluate("location.href"),
  seen: await inFrame(runLinkText),
};
await openRun(input.views, input.replay);
replay.parentSurface = await evaluate(`getComputedStyle(document.documentElement).getPropertyValue("--surface").trim()`);
// The theme follows the page.
await evaluate(`document.getElementById("theme-dark").click(); true`);
await sleep(300);
replay.dark = await inFrame(`({ surface: document.documentElement.style.getPropertyValue("--surface"), scheme: document.documentElement.dataset.scheme })`);
replay.darkFrameScheme = await evaluate(`getComputedStyle(document.querySelector("#run-detail iframe.eval-view")).colorScheme`);
replay.darkParentSurface = await evaluate(`getComputedStyle(document.documentElement).getPropertyValue("--surface").trim()`);
await evaluate(`document.getElementById("theme-light").click(); true`);
// The narrow screen with the view open.
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: false });
await sleep(400);
replay.narrow = await evaluate(lanternState);
replay.sizes.narrow = await sizing();
await send("Emulation.clearDeviceMetricsOverride");
replay.sizes.wideAgain = await sizing();

// 2. The media run: images and a clip from the evaluator's output files.
await openRun(input.views, input.media);
await waitForExpression(`document.querySelector('#run-detail .eval-panel[data-view="ready"]') !== null`);
await openLantern();
await sleep(500);
const media = { opened: await evaluate(lanternState) };
media.frame = await inFrame(`(async () => {
  const video = document.querySelector("video");
  for (let i = 0; i < 60 && video && video.readyState < 1; i += 1) await new Promise((r) => setTimeout(r, 50));
  const images = [...document.querySelectorAll("figure img")];
  for (let i = 0; i < 60 && !images.every((img) => img.complete); i += 1) await new Promise((r) => setTimeout(r, 50));
  return {
    images: images.length,
    loaded: images.filter((img) => img.naturalWidth > 0).length,
    captions: [...document.querySelectorAll("figcaption")].map((c) => c.textContent),
    video: video === null ? null : { readyState: video.readyState, duration: video.duration, src: video.getAttribute("src") },
  };
})()`);
media.sizes = await sizing();

// 3. The same results with no views: the generic display, no frame.
await openRun(input.plain, input.replay);
await sleep(500);
await openLantern();
const plain = await evaluate(lanternState);

// 4. A view that never starts: after the time limit the generic display returns.
await openRun(input.broken, input.replay);
await openLantern();
const brokenEarly = await evaluate(lanternState);
const fellBack = await waitForExpression(`document.querySelector('#run-detail .eval-panel[data-view="fallback"]') !== null`, 200);
const broken = { early: brokenEarly, fellBack, after: await evaluate(lanternState) };

// The AI Agent panel reads the parent-provided address without reaching into the parent.
await openRun(input.views, input.advisory);
const aiMark = '.eval-mark[aria-label^="AI Agent"]';
await waitFor(aiMark);
await evaluate(`document.querySelector(${JSON.stringify(aiMark)}).click(); true`);
const aiFrame = '.eval-tabpanel:not([hidden]) .eval-panel[data-view="ready"] iframe';
const aiAgent = {
  ready: await waitForExpression(`document.querySelector(${JSON.stringify(aiFrame)}) !== null`),
};
if (aiAgent.ready) {
  Object.assign(aiAgent, await evaluate(`(() => {
    const frame = document.querySelector(${JSON.stringify(aiFrame)});
    return { sandbox: frame.getAttribute("sandbox"), entry: frame.getAttribute("src") };
  })()`));
  aiAgent.content = await inFrame(`({
    title: document.querySelector("h2").textContent,
    text: document.querySelector("main").textContent,
  })`, "/evaluators/ai-agent/view/index.html");
  const readLaunch = () => inFrame(`(() => {
    const panel = document.querySelector("#launch:not([hidden])");
    if (!panel) return null;
    const links = Object.fromEntries([...panel.querySelectorAll("a")].map((link) => {
      const url = new URL(link.href);
      return [link.id, { origin: url.origin, path: url.pathname, prompt: url.searchParams.get("q"),
        search: url.search, target: link.target, rel: link.rel }];
    }));
    return { links, copyText: panel.querySelector("#prompt").value };
  })()`, "/evaluators/ai-agent/view/index.html");
  const publicPage = "https://docs.livingprooflabs.com/livingproof-reporter/gallery/evaluator-views/?tracking=discard#run=" + input.advisory;
  async function sendPage(page_url) {
    await evaluate(`document.querySelector(${JSON.stringify(aiFrame)}).contentWindow.postMessage(
      ${JSON.stringify({ protocol: "livingproof-view/1", type: "page", page_url })}, "*"); true`);
    await sleep(100);
  }
  const readDisabled = () => inFrame(`(() => {
    const panel = document.querySelector("#launch");
    return {
      visible: panel.getBoundingClientRect().height > 0,
      choices: [...panel.querySelectorAll("a")].map((a) => [a.textContent, a.getAttribute("aria-disabled"), a.hasAttribute("href")]),
      copyHidden: panel.querySelector("#copy-panel").hidden,
    };
  })()`, "/evaluators/ai-agent/view/index.html");
  aiAgent.localLink = await readLaunch();
  aiAgent.localPage = await evaluate("location.href");
  aiAgent.localNote = await inFrame(`document.querySelector("#local-note:not([hidden])").textContent`, "/evaluators/ai-agent/view/index.html");
  aiAgent.guide = await evaluate(`(async () => {
    const link = document.querySelector("#run-detail .meta-table a[href$='review-instructions-v1.md']");
    if (!link) return null;
    const response = await fetch(link.href);
    return { path: new URL(link.href).pathname, status: response.status, text: await response.text() };
  })()`);
  await sendPage(publicPage);
  aiAgent.publicLink = await readLaunch();
  aiAgent.copyFallback = await inFrame(`(async () => {
    document.querySelector("#copy-panel").open = true;
    document.querySelector("#copy").click();
    await new Promise((resolve) => setTimeout(resolve, 100));
    const field = document.querySelector("#prompt");
    return {
      selected: field.value.slice(field.selectionStart, field.selectionEnd),
      status: document.querySelector("#copy-status").textContent,
    };
  })()`, "/evaluators/ai-agent/view/index.html");
  await sendPage("http://private.example/internal/#run=" + input.advisory);
  aiAgent.privateChoices = await readDisabled();
  await sendPage(null);
  aiAgent.unsetChoices = await readDisabled();
}

// 5. A report with one run does not redraw when the address anchor changes, so
// the open view is told the new address instead.
await openRun(input.single, input.replay);
await waitForExpression(`document.querySelector('#run-detail .eval-panel[data-view="ready"]') !== null`);
await openLantern();
const singleBefore = { expected: await evaluate("location.href"), seen: await inFrame(runLinkText) };
await evaluate(`location.hash = "run=" + encodeURIComponent(${JSON.stringify(input.replay)}) + "&moved=1"`);
await sleep(600);
const single = {
  before: singleBefore,
  after: { expected: await evaluate("location.href"), seen: await inFrame(runLinkText) },
  sameFrame: await evaluate(`document.querySelectorAll("#run-detail iframe").length`),
};

process.stdout.write(JSON.stringify({ replay, media, plain, broken, single, aiAgent }));
await shutdown(0);
