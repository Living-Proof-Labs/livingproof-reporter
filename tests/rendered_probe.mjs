// SPDX-License-Identifier: Apache-2.0
// Opens the assembled viewer in headless Chrome and reports what the rendered
// history and compare pages show. Uses Node's built-in WebSocket and the
// Chrome DevTools protocol, so it needs no npm packages.
// stdin: {"chrome": path, "profile": optional folder, "base": "http://127.0.0.1:<port>/",
//         "trial": name, "filter": text, "run": optional run id to open,
//         "lone": optional run id whose trial name no other run shares,
//         "quiet": optional run id whose stored files are unchanged}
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
    if (await evaluate("document.querySelectorAll(" + JSON.stringify(selector) + ").length > 0")) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  await fail("never rendered " + selector);
}

async function waitExpr(expression) {
  for (let i = 0; i < 100; i += 1) {
    if (await evaluate(expression)) return true;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  return false;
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

// A card's title: its heading, or the summary line of a collapsed card.
const cardTitle = "((c) => (c.querySelector(':scope > h2') || c.querySelector(':scope > summary'))?.textContent.trim())";

// One run page, with its Run details card, and the in-page Evidence link.
let run = null;
if (input.run) {
  await evaluate(`location.hash = ${JSON.stringify("#run=" + encodeURIComponent(input.run))}; true`);
  await waitFor("#run-detail #evidence");
  const card = await evaluate(`(() => {
    const cards = [...document.querySelectorAll("#run-detail > .card")];
    const details = cards.find((c) => ${cardTitle}(c) === "Run details");
    if (!details) return { order: cards.map(${cardTitle}), found: false };
    const rows = {};
    for (const tr of details.querySelectorAll("table.meta-table tr")) {
      const th = tr.querySelector("th");
      const td = tr.querySelector("td");
      rows[th.textContent.trim()] = {
        scope: th.getAttribute("scope"),
        text: td.textContent,
        links: td.querySelectorAll("a").length,
        missing: td.querySelector(".is-missing") !== null || td.classList.contains("is-missing"),
      };
    }
    const chip = details.querySelector(".trial-outcome");
    const pill = details.querySelector(".trial-suffix");
    return {
      found: true,
      order: cards.map(${cardTitle}),
      rows,
      pill: pill === null ? null : pill.textContent,
      pillInName: pill !== null && pill.closest("td") === details.querySelector("tr td"),
      chip: chip === null ? null : {
        text: chip.textContent,
        classes: [...chip.classList],
        color: getComputedStyle(chip).color,
        background: getComputedStyle(chip).backgroundColor,
      },
      cellColor: getComputedStyle(details.querySelector("td")).color,
      noteText: details.querySelector(".trial-note a")?.textContent ?? null,
      noteHref: details.querySelector(".trial-note a")?.getAttribute("href") ?? null,
    };
  })()`);
  const before = await evaluate(`(() => {
    window.__hashChanges = 0;
    window.addEventListener("hashchange", () => { window.__hashChanges += 1; });
    window.scrollTo(0, 0);
    return { hash: location.hash, title: document.querySelector(".page-header h1").textContent, scrollY: window.scrollY };
  })()`);
  await evaluate(`document.querySelector("#run-detail .trial-note a").click(); true`);
  await new Promise((resolve) => setTimeout(resolve, 400));
  const after = await evaluate(`(() => {
    const evidence = document.getElementById("evidence");
    const heading = evidence === null ? null : evidence.querySelector("h2");
    const cards = [...document.querySelectorAll("#run-detail > .card")];
    return {
      hash: location.hash,
      hashChanges: window.__hashChanges,
      title: document.querySelector(".page-header h1").textContent,
      historyRows: document.querySelectorAll(".history-row").length,
      runDetails: cards.some((c) => ${cardTitle}(c) === "Run details"),
      scrollY: window.scrollY,
      evidenceTop: evidence === null ? null : Math.round(evidence.getBoundingClientRect().top),
      focusIsEvidenceHeading: heading !== null && document.activeElement === heading,
    };
  })()`);
  // The evaluator row and the Similar runs card, as the page draws them.
  // Reads the page the way a person would: first at rest, then by pointer,
  // then by keyboard.
  const keys = {
    ArrowRight: { code: "ArrowRight", vk: 39 },
    ArrowLeft: { code: "ArrowLeft", vk: 37 },
    Home: { code: "Home", vk: 36 },
    End: { code: "End", vk: 35 },
    Enter: { code: "Enter", vk: 13, text: "\r" },
    " ": { code: "Space", vk: 32, text: " " },
  };
  async function press(name) {
    const k = keys[name];
    const base = { key: name, code: k.code, windowsVirtualKeyCode: k.vk, nativeVirtualKeyCode: k.vk };
    await send("Input.dispatchKeyEvent", { type: "keyDown", ...base, ...(k.text ? { text: k.text } : {}) });
    await send("Input.dispatchKeyEvent", { type: "keyUp", ...base });
    await new Promise((resolve) => setTimeout(resolve, 120));
  }
  const evaluatorState = `(() => {
    const marks = [...document.querySelectorAll("#run-detail .eval-mark")];
    const panels = [...document.querySelectorAll("#run-detail .eval-tabpanel")];
    const disclosures = [...document.querySelectorAll("#run-detail .eval-disclosure")];
    const box = (el) => { const r = el.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width }; };
    const card = document.querySelector("#run-detail .evaluators").closest(".card");
    const openAt = disclosures.findIndex((d) => d.open);
    return {
      count: marks.length,
      selected: marks.map((m) => m.getAttribute("aria-selected")),
      tabindex: marks.map((m) => m.tabIndex),
      roles: marks.map((m) => m.getAttribute("role")),
      names: marks.map((m) => m.getAttribute("aria-label")),
      controls: marks.map((m) => m.getAttribute("aria-controls")),
      markIds: marks.map((m) => m.id),
      panelIds: panels.map((p) => p.id),
      labelledby: panels.map((p) => p.getAttribute("aria-labelledby")),
      panelRoles: panels.map((p) => p.getAttribute("role")),
      open: disclosures.map((d) => d.open),
      groups: [...new Set(disclosures.map((d) => d.getAttribute("name")))],
      hidden: panels.map((p) => p.hidden),
      shown: panels.map((p) => p.getBoundingClientRect().height > 0),
      panelTextLengths: panels.map((p) => p.textContent.trim().length),
      focus: marks.indexOf(document.activeElement),
      listRole: document.querySelector("#run-detail .eval-row").getAttribute("role"),
      inSummary: document.querySelector("#run-detail .evaluators").closest(".card").querySelector(":scope > h2").textContent.trim(),
      markLines: marks.map((m) => m.querySelector(".eval-line")?.textContent ?? null),
      panelBox: openAt < 0 ? null : box(panels[openAt]),
      rowBox: box(document.querySelector("#run-detail .eval-row")),
      cardBox: box(card),
      markBoxes: marks.map(box),
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    };
  })()`;
  const texts = await evaluate(`(() => {
    const text = document.getElementById("run-detail").textContent;
    return {
      satisfied: /evaluators? (is|are) satisfied/i.test(text),
      noProblems: text.includes("No problems reported by this evaluator"),
      callouts: document.querySelectorAll("#run-detail .callout-ok, #run-detail .callout-headline, #run-detail .verdict-banner").length,
      summaryVerdict: document.querySelector("#run-detail .summary-verdict .badge")?.textContent ?? null,
      runTitle: document.querySelector("#run-detail .summary-head .run-title")?.textContent ?? null,
      provenanceOpen: [...document.querySelectorAll("#run-detail > details.card")].map((d) => ({ title: d.querySelector(":scope > summary").textContent.trim(), open: d.open, textLength: d.textContent.trim().length })),
      provenanceRows: [...document.querySelectorAll("#run-detail > details.provenance th")].map((th) => th.textContent.trim()).slice(0, 3),
    };
  })()`);
  const atRest = await evaluate(evaluatorState);
  await evaluate(`document.querySelectorAll("#run-detail .eval-mark")[0].click(); true`);
  await new Promise((resolve) => setTimeout(resolve, 150));
  const openedFirst = await evaluate(evaluatorState);
  await evaluate(`document.querySelectorAll("#run-detail .eval-mark")[1].click(); true`);
  await new Promise((resolve) => setTimeout(resolve, 150));
  const openedSecond = await evaluate(evaluatorState);
  await evaluate(`document.querySelectorAll("#run-detail .eval-mark")[1].click(); true`);
  await new Promise((resolve) => setTimeout(resolve, 150));
  const closedAgain = await evaluate(evaluatorState);
  // Keyboard: arrows move focus without opening; Enter and Space open.
  await evaluate(`document.querySelectorAll("#run-detail .eval-mark")[0].focus(); true`);
  const keyboard = { start: await evaluate(evaluatorState) };
  await press("ArrowRight");
  keyboard.right = await evaluate(evaluatorState);
  await press("End");
  keyboard.end = await evaluate(evaluatorState);
  await press("ArrowRight");
  keyboard.wrap = await evaluate(evaluatorState);
  await press("ArrowLeft");
  keyboard.leftWrap = await evaluate(evaluatorState);
  await press("Home");
  keyboard.home = await evaluate(evaluatorState);
  await press("Enter");
  keyboard.enter = await evaluate(evaluatorState);
  await press("ArrowRight");
  keyboard.afterEnter = await evaluate(evaluatorState);
  await press(" ");
  keyboard.space = await evaluate(evaluatorState);
  await press("Enter");
  keyboard.closeByKey = await evaluate(evaluatorState);

  // Open one panel, then read the Similar runs card.
  await evaluate(`document.querySelectorAll("#run-detail .eval-mark")[0].click(); true`);
  const similar = await evaluate(`(() => {
    const cards = [...document.querySelectorAll("#run-detail > .card")];
    const card = cards.find((c) => ${cardTitle}(c) === "Similar runs");
    if (!card) return { found: false, order: cards.map(${cardTitle}) };
    return {
      found: true,
      line: card.querySelector(".sim-line").textContent,
      labels: [...card.querySelectorAll("th")].map((th) => th.textContent.trim()),
      rows: Object.fromEntries([...card.querySelectorAll("tr")].map((tr) => [tr.querySelector("th").textContent.trim(), tr.querySelector("td").textContent])),
      links: [...card.querySelectorAll("a")].map((a) => ({ text: a.textContent, href: a.getAttribute("href"), label: a.getAttribute("aria-label") })),
      tiles: [...card.querySelectorAll(".sim-strip li > *")].map((t) => ({
        tag: t.tagName, href: t.getAttribute("href"), label: t.getAttribute("aria-label"),
        current: t.getAttribute("aria-current"), fail: t.classList.contains("is-fail"), tag_text: t.querySelector(".sim-tag").textContent,
      })),
      stripLabel: card.querySelector(".sim-label").textContent,
      lineLinks: [...card.querySelectorAll(".sim-line a")].map((a) => ({ text: a.textContent, href: a.getAttribute("href") })),
      rowLinks: Object.fromEntries([...card.querySelectorAll("tr")].map((tr) => [
        tr.querySelector("th").textContent.trim(),
        [...tr.querySelectorAll("td a")].map((a) => ({ text: a.textContent, href: a.getAttribute("href") })),
      ])),
      cardWidth: card.getBoundingClientRect().width,
      scrollWidth: document.documentElement.scrollWidth,
    };
  })()`);
  // The narrow screen: nothing scrolls sideways, and the marks share the width.
  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: false });
  await new Promise((resolve) => setTimeout(resolve, 250));
  const narrowOpen = await evaluate(evaluatorState);
  const narrowSimilar = await evaluate(`(() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth, stripRight: Math.max(...[...document.querySelectorAll("#run-detail .sim-tile")].map((t) => t.getBoundingClientRect().right)) }))()`);
  await evaluate(`document.querySelectorAll("#run-detail .eval-mark")[0].click(); true`);
  await new Promise((resolve) => setTimeout(resolve, 150));
  const narrowClosed = await evaluate(evaluatorState);
  await send("Emulation.clearDeviceMetricsOverride");
  await new Promise((resolve) => setTimeout(resolve, 250));

  // The links in the card go to the other runs and to the compare view.
  const hrefs = similar.found ? similar.tiles.filter((t) => t.href).map((t) => t.href) : [];
  const followed = {};
  if (hrefs.length > 0) {
    await evaluate(`document.querySelector("#run-detail .sim-strip a.sim-tile").click(); true`);
    await new Promise((resolve) => setTimeout(resolve, 600));
    followed.run = await evaluate(`({ hash: location.hash, title: document.querySelector("#run-detail .summary-head .run-title")?.textContent ?? null, header: document.querySelector(".page-header h1").textContent })`);
    await evaluate(`[...document.querySelectorAll("#run-detail .similar-runs a")].find((a) => a.getAttribute("href").startsWith("#compare=") && a.textContent.startsWith("Compare all")).click(); true`);
    await waitFor(".compare-table tbody tr");
    followed.compare = await evaluate(`({ hash: location.hash, header: document.querySelector(".page-header h1").textContent, name: document.querySelector(".compare-name").textContent })`);
  }

  // A run whose trial name no other run shares gets no Similar runs card.
  let lone = null;
  if (input.lone) {
    await evaluate(`location.hash = ${JSON.stringify("#run=" + encodeURIComponent(input.lone))}; true`);
    await waitFor("#run-detail .summary-head");
    lone = await evaluate(`(() => {
      const cards = [...document.querySelectorAll("#run-detail > .card")];
      return { order: cards.map(${cardTitle}), similar: cards.some((c) => ${cardTitle}(c) === "Similar runs") };
    })()`);
  }
  // What each evaluator panel lists under Evidence, and the run's own file links.
  const panelEvidence = `(() => ({
    notes: [...document.querySelectorAll("#run-detail .evaluators > p")].map((p) => p.textContent),
    items: [...document.querySelectorAll("#run-detail .eval-tabpanel .evaluator-evidence li")].map((li) => ({
      text: li.textContent,
      links: [...li.querySelectorAll("a")].map((a) => ({ text: a.textContent, href: a.getAttribute("href") })),
    })),
    files: Object.fromEntries([...document.querySelectorAll("#run-detail a")]
      .filter((a) => !a.closest(".eval-tabpanel"))
      .map((a) => [a.textContent, a.getAttribute("href")])),
  }))()`;
  await evaluate(`location.hash = ${JSON.stringify("#run=" + encodeURIComponent(input.run))}; true`);
  await waitFor("#run-detail .eval-mark");
  await new Promise((resolve) => setTimeout(resolve, 300));
  const evidence = await evaluate(panelEvidence);
  let quietEvidence = null;
  if (input.quiet) {
    await evaluate(`location.hash = ${JSON.stringify("#run=" + encodeURIComponent(input.quiet))}; true`);
    await waitFor("#run-detail .eval-mark");
    await new Promise((resolve) => setTimeout(resolve, 300));
    quietEvidence = await evaluate(panelEvidence);
  }
  run = {
    card, before, after, texts, atRest, openedFirst, openedSecond, closedAgain, keyboard,
    similar, narrowOpen, narrowSimilar, narrowClosed, followed, lone, evidence, quietEvidence,
  };
}

// A run's trial screencast: where the player sits and what it says, read from
// the page, plus how many players the page holds.
async function videoPage(id) {
  await evaluate(`location.hash = ${JSON.stringify("#run=" + encodeURIComponent(id))}; true`);
  await waitFor("#run-detail .eval-mark");
  await new Promise((resolve) => setTimeout(resolve, 400));
  const loaded = await waitExpr(`(() => { const v = document.querySelector("#run-detail video"); return v === null || v.readyState >= 1; })()`);
  await new Promise((resolve) => setTimeout(resolve, 300));
  return evaluate(`(() => {
    const loaded = ${JSON.stringify(loaded)};
    const cards = [...document.querySelectorAll("#run-detail > .card")];
    const details = cards.find((c) => ${cardTitle}(c) === "Run details") ?? null;
    const player = document.querySelector("#run-detail video");
    const figure = document.querySelector("#run-detail .trial-video");
    const box = (el) => { const r = el.getBoundingClientRect(); return { left: r.left, right: r.right, width: r.width, height: r.height }; };
    return {
      loaded,
      players: document.querySelectorAll("#run-detail video").length,
      figures: document.querySelectorAll("#run-detail .trial-video").length,
      order: cards.map(${cardTitle}),
      cardRows: details === null ? null : details.querySelectorAll("table.meta-table tr").length,
      firstAfterHeading: details === null ? null : details.querySelector(":scope > h2").nextElementSibling?.className ?? null,
      inRunDetails: details !== null && figure !== null && details.contains(figure),
      attrs: player === null ? null : {
        controls: player.controls, preload: player.getAttribute("preload"), playsinline: player.hasAttribute("playsinline"),
        label: player.getAttribute("aria-label"), src: player.getAttribute("src"), tabbable: player.tabIndex >= 0,
        autoplay: player.autoplay, readyState: player.readyState, width: player.videoWidth, height: player.videoHeight,
        duration: player.duration, paused: player.paused, box: box(player),
        fallback: player.querySelector("a")?.textContent ?? null,
      },
      caption: figure === null ? null : figure.querySelector("figcaption").textContent,
      captionLinks: figure === null ? [] : [...figure.querySelectorAll("figcaption a")].map((a) => a.getAttribute("href")),
      files: [...document.querySelectorAll("#run-detail .card")]
        .filter((c) => ${cardTitle}(c) === "Files")
        .flatMap((c) => [...c.querySelectorAll("tr")].map((tr) => [tr.querySelector("th").textContent.trim(), tr.querySelector("a")?.getAttribute("href")])),
      cardTop: figure === null ? null : Math.round(figure.getBoundingClientRect().top),
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    };
  })()`);
}
const video = {};
if (input.video) {
  video.page = await videoPage(input.video);
  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: false });
  await new Promise((resolve) => setTimeout(resolve, 300));
  video.narrow = await videoPage(input.video);
  await send("Emulation.clearDeviceMetricsOverride");
  // Keyboard: the player takes focus from Tab and Space toggles play.
  await evaluate(`document.querySelector("#run-detail video")?.focus(); true`);
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: " ", code: "Space", windowsVirtualKeyCode: 32, text: " " });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: " ", code: "Space", windowsVirtualKeyCode: 32 });
  await new Promise((resolve) => setTimeout(resolve, 400));
  video.afterSpace = await evaluate(`({ focused: document.activeElement === document.querySelector("#run-detail video"), paused: document.querySelector("#run-detail video").paused })`);
  await evaluate(`document.querySelector("#run-detail video").pause(); true`);
}
if (input.videoOnly) {
  video.only = await videoPage(input.videoOnly);
}
if (input.run) {
  // A run with no video: nothing of it on the page.
  video.none = await videoPage(input.run);
}

process.stdout.write(JSON.stringify({ history, filtered, compare, sorted, back, run, video }));
await shutdown(0);
