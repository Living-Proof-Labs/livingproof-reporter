// SPDX-License-Identifier: Apache-2.0
// Opens assembled run, history, compare and printable pages in headless
// Chrome and reports the verdict marks, Advisory labels and automated
// verdict notes each page draws.
// stdin: {"chrome": path, "base": url, "run": id, "legacy": id, "trial": name}
import { openChrome } from "../tools/printable/cdp.mjs";

const input = JSON.parse(await new Promise((resolve) => {
  let text = "";
  process.stdin.on("data", (chunk) => (text += chunk));
  process.stdin.on("end", () => resolve(text));
}));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const runFacts = `(() => ({
  headline: document.querySelector(".summary-verdict > .badge")?.textContent ?? null,
  automated: document.querySelector(".automated-verdict")?.textContent ?? null,
  marks: [...document.querySelectorAll(".eval-mark")].map((m) => ({
    label: m.getAttribute("aria-label"),
    pip: m.querySelector(".eval-pip") !== null,
    advisory: m.querySelector(".advisory-tag") !== null,
  })),
  cards: [...document.querySelectorAll(".evaluator-card")].map((c) => ({
    title: c.querySelector("h3")?.textContent ?? null,
    badge: c.querySelector(".evaluator-card-head .badge")?.textContent ?? null,
    advisory: c.querySelector(".advisory-tag") !== null,
  })),
  panels: document.querySelectorAll(".eval-tabpanel").length,
  provenance: document.querySelector(".provenance")?.textContent ?? "",
  similarLine: document.querySelector(".sim-line")?.textContent ?? null,
  tiles: [...document.querySelectorAll(".sim-tile")].map((t) => ({
    verdict: t.querySelector(".sim-verdict")?.textContent ?? null,
    pips: t.querySelectorAll(".eval-pip").length,
    label: t.getAttribute("aria-label"),
    overflow: t.scrollWidth > t.clientWidth,
  })),
  unknown: document.body.innerText.includes("UNKNOWN"),
  predecessorOutsideProvenance: [...document.querySelectorAll("body *")].some((el) =>
    el.children.length === 0 && /Predecessor Digest/.test(el.textContent || "") && !el.closest(".provenance")),
}))()`;

const historyFacts = `(() => ({
  rows: [...document.querySelectorAll(".history-row")].map((r) => ({
    text: r.innerText.replace(/\\s+/g, " "),
    marks: [...r.querySelectorAll(".history-mark")].map((m) => m.getAttribute("aria-label")),
  })),
  unknown: document.body.innerText.includes("UNKNOWN"),
}))()`;

const compareFacts = `(() => {
  const table = document.querySelector("table.compare-table, .compare-table table, table");
  const heads = [...table.querySelectorAll("thead th")].map((h) => h.textContent.trim());
  return {
    heads,
    rows: [...table.querySelectorAll("tbody tr")].map((tr) =>
      [...tr.querySelectorAll("td")].map((td) => ({
        text: td.textContent.trim(),
        marks: [...td.querySelectorAll(".history-mark")].map((m) => m.getAttribute("aria-label")),
      })),
    ),
    unknown: document.body.innerText.includes("UNKNOWN"),
  };
})()`;

async function waitReady(chrome, expression, ms = 20000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try {
      const v = await chrome.evaluate(expression);
      if (v) return;
    } catch {
      // The page may still be swapping documents.
    }
    await sleep(150);
  }
  throw new Error("not ready: " + expression);
}

const out = {};
const live = await openChrome(input.chrome, { timeoutMs: 120000 });
try {
  await live.goto("about:blank");
  await live.goto(input.base + "index.html#run=" + input.run);
  await waitReady(live, `document.querySelectorAll(".eval-mark").length > 0 && document.querySelectorAll(".sim-tile").length > 0`);
  await sleep(500);
  // Open each evaluator panel in turn so every card is drawn and visible.
  out.run = await live.evaluate(runFacts);
  await live.goto("about:blank");
  await live.goto(input.base + "index.html#run=" + input.legacy);
  await waitReady(live, `document.querySelectorAll(".eval-mark").length > 0`);
  await sleep(500);
  out.legacy = await live.evaluate(runFacts);
  await live.goto("about:blank");
  await live.goto(input.base + "index.html");
  await waitReady(live, `document.querySelectorAll(".history-row .history-mark").length > 0`);
  await sleep(500);
  out.history = await live.evaluate(historyFacts);
  await live.goto("about:blank");
  await live.goto(input.base + "index.html#compare=" + encodeURIComponent(input.trial));
  await waitReady(live, `document.querySelectorAll("tbody tr").length > 0`);
  await sleep(500);
  out.compare = await live.evaluate(compareFacts);
} finally {
  await live.close();
}
const plain = await openChrome(input.chrome, { javascript: false, timeoutMs: 120000 });
try {
  out.print = {};
  for (const [key, id] of [["run", input.run], ["legacy", input.legacy]]) {
    await plain.goto("about:blank");
    await plain.goto(input.base + "print/" + id + "/");
    await sleep(500);
    out.print[key] = await plain.evaluate(`(() => ({
      text: document.body.innerText,
      badges: [...document.querySelectorAll(".evaluator-card-head")].map((h) => ({
        title: h.querySelector("h3")?.textContent ?? null,
        badge: h.querySelector(".badge")?.textContent ?? null,
        advisory: h.querySelector(".advisory-tag") !== null,
      })),
      pips: [...document.querySelectorAll(".eval-mark")].map((m) => ({
        label: m.getAttribute("aria-label"),
        pip: m.querySelector(".eval-pip") !== null,
      })),
      headline: document.querySelector(".summary-verdict > .badge")?.textContent ?? null,
      automated: document.querySelector(".automated-verdict")?.textContent ?? null,
      scripts: document.querySelectorAll("script").length,
    }))()`);
  }
} finally {
  await plain.close();
}
process.stdout.write(JSON.stringify(out));
