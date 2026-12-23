// SPDX-License-Identifier: Apache-2.0
// Opens assembled Health PASS/FAIL runs in headless Chrome on desktop (light + dark),
// phone (390x844), and prerendered printable pages, verifying rendered DOM facts and
// optionally saving 2x PNG screenshots.
// stdin: {"chrome": path, "base": url, "passRun": id, "failRun": id, "screenshotDir"?: path}
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { openChrome } from "../tools/printable/cdp.mjs";

const input = JSON.parse(await new Promise((resolve) => {
  let text = "";
  process.stdin.on("data", (chunk) => (text += chunk));
  process.stdin.on("end", () => resolve(text));
}));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const extractFacts = `(() => {
  const healthCard = [...document.querySelectorAll(".evaluator-card")].find(
    (c) => (c.querySelector("h3")?.textContent || "").includes("Health"),
  );
  const healthPanel = healthCard?.querySelector(".health-panel") || null;
  const healthMarks = [...document.querySelectorAll(".eval-mark")].map((m) => ({
    label: m.getAttribute("aria-label"),
    pip: m.querySelector(".eval-pip") !== null,
    advisory: m.querySelector(".advisory-tag") !== null,
    line: m.querySelector(".eval-line")?.textContent ?? null,
  }));
  return {
    headline: document.querySelector(".summary-verdict > .badge")?.textContent ?? null,
    marks: healthMarks,
    healthCardFound: healthCard !== null,
    healthCardBadge: healthCard?.querySelector(".evaluator-card-head .badge")?.textContent ?? null,
    healthCardAdvisory: healthCard?.querySelector(".evaluator-card-head .advisory-tag") !== null,
    summary: healthCard?.querySelector(".es-summary")?.textContent ?? null,
    details: healthCard?.querySelector(".advisory-details")?.textContent ?? null,
    sources: [...(healthPanel?.querySelectorAll(".health-source-chip") || [])].map((el) => el.textContent.trim()),
    contextChips: [...(healthPanel?.querySelectorAll(".health-context-chip") || [])].map((el) => el.textContent.trim()),
    coverageBadges: [...(healthPanel?.querySelectorAll(".health-coverage-badge") || [])].map((el) => el.textContent.trim()),
    statusCounts: [...(healthPanel?.querySelectorAll(".health-status-counts .health-status") || [])].map((el) => el.textContent.trim()),
    callouts: [...(healthPanel?.querySelectorAll(".health-callout") || [])].map((el) => el.textContent.trim()),
    groups: [...(healthPanel?.querySelectorAll(".health-group-heading") || [])].map((el) => el.textContent.trim()),
    scopeNotes: [...(healthPanel?.querySelectorAll(".health-scope-note") || [])].map((el) => el.textContent.trim()),
    rows: [...(healthPanel?.querySelectorAll(".health-row") || [])].map((tr) => ({
      metric: tr.querySelector(".health-col-metric")?.textContent?.trim() ?? "",
      value: tr.querySelector(".health-col-value")?.textContent?.trim() ?? "",
      at: tr.querySelector(".health-col-at")?.textContent?.trim() ?? "",
      ref: tr.querySelector(".health-col-ref")?.textContent?.trim() ?? "",
      status: tr.querySelector(".health-status")?.textContent?.trim() ?? "",
      classes: tr.className,
    })),
    hasMarkdown: document.querySelector(".evaluator-markdown") !== null,
    svgImages: [...document.querySelectorAll(".evaluator-output-image-svg")].map((img) => ({
      src: img.getAttribute("src"),
      complete: img.complete,
      naturalWidth: img.naturalWidth,
    })),
    hasInconclusiveBadge: [...document.querySelectorAll(".badge")].some(
      (b) => (b.textContent || "").trim() === "INCONCLUSIVE",
    ),
    overflowX: document.documentElement.scrollWidth > window.innerWidth,
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
    scripts: document.querySelectorAll("script").length,
  };
})()`;

async function waitReady(chrome, expression, ms = 20000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try {
      const v = await chrome.evaluate(expression);
      if (v) return;
    } catch {
      // Navigating
    }
    await sleep(120);
  }
  throw new Error("not ready: " + expression);
}

async function setViewport(chrome, width, height, deviceScaleFactor = 2, mobile = false) {
  await chrome.page("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor,
    mobile,
  });
}

async function capturePng(chrome, path, fullPage = true) {
  const metrics = await chrome.page("Page.getLayoutMetrics");
  const contentHeight = Math.min(
    Math.ceil(metrics.cssContentSize?.height || metrics.contentSize?.height || 1400),
    3600,
  );
  const res = await chrome.page("Page.captureScreenshot", {
    format: "png",
    captureBeyondViewport: fullPage,
    clip: fullPage
      ? {
          x: 0,
          y: 0,
          width: Math.ceil(metrics.cssVisualViewport?.clientWidth || 1280),
          height: contentHeight,
          scale: 2,
        }
      : undefined,
  });
  writeFileSync(path, Buffer.from(res.data, "base64"));
}

if (input.screenshotDir) {
  mkdirSync(input.screenshotDir, { recursive: true });
}

const out = {};
const live = await openChrome(input.chrome, { timeoutMs: 120000 });
try {
  // 1. PASS desktop light
  await setViewport(live, 1280, 900, 2, false);
  await live.page("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await live.goto("about:blank");
  await live.goto(input.base + "index.html#run=" + input.passRun + "&evaluator=livingproof-evaluator-health");
  await waitReady(live, `document.querySelector(".health-panel") !== null && document.querySelector(".evaluator-output-image-svg")?.complete === true`);
  await sleep(300);
  out.passDesktopLight = await live.evaluate(extractFacts);
  const prefix = input.screenshotPrefix || "health-pass";
  if (input.screenshotDir) {
    await capturePng(live, join(input.screenshotDir, prefix + "-desktop-light.png"));
  }

  // 2. PASS desktop dark
  await live.page("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "dark" }],
  });
  await live.evaluate(`(() => { const d = document.getElementById("theme-dark"); if (d) d.checked = true; })()`);
  await sleep(250);
  out.passDesktopDark = await live.evaluate(extractFacts);
  if (input.screenshotDir) {
    await capturePng(live, join(input.screenshotDir, prefix + "-desktop-dark.png"));
  }

  // 3. PASS phone light (390x844)
  await live.page("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await live.evaluate(`(() => { const l = document.getElementById("theme-light"); if (l) l.checked = true; })()`);
  await setViewport(live, 390, 844, 2, true);
  await sleep(300);
  out.passPhoneLight = await live.evaluate(extractFacts);
  if (input.screenshotDir) {
    await capturePng(live, join(input.screenshotDir, prefix + "-phone-light.png"));
  }

  // 4. FAIL desktop light
  await setViewport(live, 1280, 900, 2, false);
  await live.goto("about:blank");
  await live.goto(input.base + "index.html#run=" + input.failRun + "&evaluator=livingproof-evaluator-health");
  await waitReady(live, `document.querySelector(".health-panel") !== null`);
  await sleep(300);
  out.failDesktopLight = await live.evaluate(extractFacts);
  if (input.screenshotDir) {
    await capturePng(live, join(input.screenshotDir, "health-fail-desktop-light.png"));
  }
} finally {
  await live.close();
}

// 5. PASS printable (JavaScript disabled!)
const plain = await openChrome(input.chrome, { javascript: false, timeoutMs: 120000 });
try {
  await setViewport(plain, 1100, 900, 2, false);
  await plain.page("Emulation.setEmulatedMedia", {
    media: "print",
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  await plain.goto("about:blank");
  await plain.goto(input.base + "print/" + input.passRun + "/");
  await sleep(400);
  out.passPrintable = await plain.evaluate(extractFacts);
  if (input.screenshotDir) {
    await capturePng(plain, join(input.screenshotDir, (input.screenshotPrefix || "health-pass") + "-printable.png"));
  }
} finally {
  await plain.close();
}

process.stdout.write(JSON.stringify(out));
