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

timer = setTimeout(() => fail("timed out"), 70000);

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
    genericOutputs: [...body.querySelectorAll(".eval-generic .evaluator-output-image")].map((img) => ({
      alt: img.getAttribute("alt"),
      description: img.parentElement?.querySelector(".evaluator-output-description")?.textContent ?? null,
    })),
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
async function inFrame(expression, gestureOrEntry = true) {
  const entry = typeof gestureOrEntry === "string" ? gestureOrEntry : "/view/index.html";
  const gesture = typeof gestureOrEntry === "boolean" ? gestureOrEntry : true;
  const tree = await send("Page.getFrameTree");
  const children = tree.result.frameTree.childFrames || [];
  const child = children.find((c) => c.frame.url.includes(entry));
  if (!child) return { missing: true };
  const world = await send("Page.createIsolatedWorld", { frameId: child.frame.id, worldName: "probe" });
  const reply = await send("Runtime.evaluate", {
    expression, contextId: world.result.executionContextId, awaitPromise: true, returnByValue: true, userGesture: gesture,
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
// New tabs. A view cannot open one itself (no allow-popups): that was the way
// out of the sandbox, because a tab the frame opens can run at the report's
// origin with the report as its opener. The view asks the reporter instead.
const reportUrl = await evaluate("location.href.split('#')[0]");
const listPages = async () =>
  (await (await fetch("http://127.0.0.1:" + port + "/json/list")).json()).filter((t) => t.type === "page");
const baseline = new Set((await listPages()).map((t) => t.id));
const newPages = async () => (await listPages()).filter((t) => !baseline.has(t.id));
const closeNewPages = async () => {
  for (const t of await newPages()) await fetch("http://127.0.0.1:" + port + "/json/close/" + t.id);
  await sleep(200);
};
const reportText = () => evaluate(`document.querySelector("#run-detail").textContent`);
const askToOpen = (url, gesture = true) =>
  inFrame(`parent.postMessage({ protocol: "livingproof-view/1", type: "open", url: ${JSON.stringify(url)} }, "*")`, gesture);
const fallbackLink = () =>
  evaluate(`(() => { const a = document.querySelector("#run-detail .eval-view-link a"); return a ? { href: a.href, target: a.target, rel: a.rel } : null; })()`);
const textBefore = await reportText();
const urlBefore = await evaluate("location.href");

// 1. The escape from the review: the view opens its own page, then reaches for
// the report through the popup's opener. Nothing may open, and the report must
// not change. Navigating the top page is refused as well.
const escape = await inFrame(`(() => {
  let opened = "threw";
  try { const w = window.open(location.href.split("#")[0] + "#esc", "_blank"); opened = w !== null; } catch (error) { opened = "threw " + error.name; }
  let top = "no error";
  try { window.top.location.href = "about:blank#navigated-by-view"; } catch (error) { top = error.name; }
  let parentDocument = "readable";
  try { void window.parent.document.title; } catch (error) { parentDocument = error.name; }
  return { opened, top, parentDocument };
})()`);
await sleep(1000);
const afterEscape = {
  ...escape,
  newPages: (await newPages()).length,
  textChanged: (await reportText()) !== textBefore,
  urlChanged: (await evaluate("location.href")) !== urlBefore,
};
await closeNewPages();

// 2. Asking when the reader's click is no longer fresh: no tab opens, and the
// panel offers the link as a button of its own. Activation lasts about five seconds.
await sleep(5600);
await askToOpen("https://example.com/review?x=1", false);
await sleep(500);
const withoutClick = { newPages: (await newPages()).length, button: await fallbackLink() };
await closeNewPages();

// 3. Addresses the reporter refuses, even with a fresh click.
const own = reportUrl.replace(/[^/]*$/, "");
const refused = [];
for (const url of [
  "javascript:alert(1)",
  "data:text/html,x",
  "http://example.com/",
  "https://user:pw@example.com/",
  "//example.com/",
  "example.com",
  own + "evaluators/example-lantern-check/view/index.html",
  own + "index.json",
  { href: "https://example.com/" },
]) {
  await askToOpen(url);
  await sleep(200);
  refused.push({ url: typeof url === "string" ? url : "object", newPages: (await newPages()).length });
  await closeNewPages();
}
const buttonAfterRefused = await fallbackLink();

// 4. An allowed address with a fresh click opens a tab.
await askToOpen("https://example.com/ok");
await sleep(800);
const external = { newPages: (await newPages()).length };
await closeNewPages();

// 5. A real click on the view's link, which is the reader's own action: the
// frame's click gives the report page the user activation it needs, so the
// reporter opens the run in a new tab with no opener. No button is needed.
await evaluate(`document.querySelector("#run-detail .eval-view-link")?.remove()`);
const linkPoint = async () => {
  const inside = await inFrame(`(() => { const r = document.querySelector(".runlink a").getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })()`);
  const at = await evaluate(`(() => { const f = document.querySelector("#run-detail iframe"); const r = f.getBoundingClientRect(); return { x: r.x + f.clientLeft, y: r.y + f.clientTop }; })()`);
  return { x: at.x + inside.x, y: at.y + inside.y };
};
let point = await linkPoint();
const viewport = await evaluate("innerHeight");
await evaluate(`window.scrollBy(0, ${point.y} - ${viewport} / 2)`);
await sleep(200);
point = await linkPoint();
await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: point.x, y: point.y });
await send("Input.dispatchMouseEvent", { type: "mousePressed", x: point.x, y: point.y, button: "left", clickCount: 1 });
await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: point.x, y: point.y, button: "left", clickCount: 1 });
await sleep(1200);
const clicked = await newPages();
let clickedFacts = null;
if (clicked.length === 1) {
  const ws = new WebSocket(clicked[0].webSocketDebuggerUrl);
  await new Promise((resolve) => ws.addEventListener("open", resolve));
  clickedFacts = await new Promise((resolve) => {
    ws.addEventListener("message", (event) => {
      const reply = JSON.parse(event.data);
      if (reply.id === 1) resolve(reply.result.result.value);
    });
    ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { returnByValue: true, expression: "({ origin: self.origin, noOpener: window.opener === null })" } }));
  });
  ws.close();
}
replay.popup = {
  escape: afterEscape,
  withoutClick,
  refused,
  buttonAfterRefused,
  external,
  click: {
    pages: clicked.map((t) => t.url),
    facts: clickedFacts,
    button: await fallbackLink(),
    expected: await evaluate("location.href"),
  },
};
await closeNewPages();
// The view is told the page's own address, and hears when the run changes.
const runLinkText = `(() => { const p = document.querySelector(".runlink"); const a = p && p.querySelector("a"); return { text: p ? p.textContent : null, href: a ? a.href : null }; })()`;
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

// Open the MCP evaluator example from the gallery index, not a known deep link.
await send("Page.navigate", { url: input.views + "index.html" });
const mcpLink = '.history-row .view-report[href="#run=' + input.advisory + '"]';
await waitFor(mcpLink);
const indexLabel = await evaluate(`(() => {
  const link = document.querySelector(${JSON.stringify(mcpLink)});
  const label = link.getAttribute("aria-label");
  link.click();
  return label;
})()`);
await waitFor(RUN_SELECTOR);
// The AI Agent panel reads the parent-provided address without reaching into the parent.
const aiMark = '.eval-mark[aria-label^="AI Agent"]';
await waitFor(aiMark);
await evaluate(`document.querySelector(${JSON.stringify(aiMark)}).click(); true`);
const aiFrame = '.eval-tabpanel:not([hidden]) .eval-panel[data-view="ready"] iframe';
const aiAgent = {
  indexLabel,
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
    return { links, copyPrompt: document.querySelector("#review-prompt").value };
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
      copyVisible: !document.querySelector("#antigravity-copy").hidden,
      choices: [...panel.querySelectorAll("a")].map((a) => [a.textContent, a.getAttribute("aria-disabled"), a.hasAttribute("href")]),
    };
  })()`, "/evaluators/ai-agent/view/index.html");
  aiAgent.localLink = await readLaunch();
  aiAgent.localPage = await evaluate("location.href");
  aiAgent.localNote = await inFrame(`document.querySelector("#local-note:not([hidden])").textContent`, "/evaluators/ai-agent/view/index.html");
  aiAgent.guide = await evaluate(`(async () => {
    const link = document.querySelector("#run-detail .file-list a[href$='review-instructions-v3.md']");
    if (!link) return null;
    const response = await fetch(link.href);
    return { path: new URL(link.href).pathname, status: response.status, text: await response.text() };
  })()`);
  await sendPage(publicPage);
  aiAgent.publicLink = await readLaunch();
  const printable = new URL("print/" + input.advisory + "/", publicPage).href;
  await evaluate(`document.querySelector(${JSON.stringify(aiFrame)}).contentWindow.postMessage(
    ${JSON.stringify({ protocol: "livingproof-view/1", type: "init", page_url: publicPage, printable_url: printable })}, "*"); true`);
  await sleep(100);
  aiAgent.printableLink = await readLaunch();
  // Read back by pasting with a real browser shortcut, not by granting
  // clipboard permission to the sandbox or trusting the status label.
  await evaluate(`document.querySelector(${JSON.stringify(aiFrame)}).scrollIntoView({block:"center"}); true`);
  await inFrame(`document.querySelector("#copy-prompt").scrollIntoView({block:"nearest"}); true`, "/evaluators/ai-agent/view/index.html");
  const frameBox = await evaluate(`(() => {
    const r = document.querySelector(${JSON.stringify(aiFrame)}).getBoundingClientRect();
    return { x: r.left, y: r.top };
  })()`);
  const buttonBox = await inFrame(`(() => {
    const r = document.querySelector("#copy-prompt").getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  })()`, "/evaluators/ai-agent/view/index.html");
  const x = frameBox.x + buttonBox.x;
  const y = frameBox.y + buttonBox.y;
  await send("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 });
  await send("Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: 1 });
  aiAgent.copyStatus = await inFrame(`document.querySelector("#copy-status").textContent`, "/evaluators/ai-agent/view/index.html");
  await evaluate(`(() => {
    const field = document.createElement("textarea");
    field.id = "clipboard-probe";
    document.body.prepend(field);
    field.focus();
    return true;
  })()`);
  await send("Input.dispatchKeyEvent", { type: "rawKeyDown", key: "v", code: "KeyV", windowsVirtualKeyCode: 86, modifiers: 2, commands: ["Paste"] });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: "v", code: "KeyV", windowsVirtualKeyCode: 86, modifiers: 2 });
  await sleep(100);
  aiAgent.clipboard = await evaluate(`(() => {
    const field = document.querySelector("#clipboard-probe");
    const value = field.value;
    field.remove();
    return value;
  })()`);
  await sendPage(publicPage.replace(input.advisory, "01a26a00-0000-7000-8000-000000000004"));
  aiAgent.otherRunLink = await readLaunch();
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
