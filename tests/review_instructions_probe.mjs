// SPDX-License-Identifier: Apache-2.0
// Verifies pure review-instructions extraction and, when passed browser URLs,
// inspects live run pages (JS on) and static printable pages (JS off).
import { reviewInstructions } from "../viewer/src/review-instructions.ts";
import { openChrome } from "../tools/printable/cdp.mjs";

const input = JSON.parse(await new Promise((resolve) => {
  let text = "";
  process.stdin.on("data", (chunk) => (text += chunk));
  process.stdin.on("end", () => resolve(text));
}));

if (input.mode === "unit") {
  const result = reviewInstructions(input.artifacts).map((item) => ({
    path: item.path,
    title: item.title,
    description: item.description,
  }));
  process.stdout.write(JSON.stringify({ items: result }));
  process.exit(0);
}

const INSPECT_EXPR = `(() => {
  const detail = document.getElementById("run-detail");
  const cards = detail ? [...detail.querySelectorAll(":scope > .card")] : [];
  const cardKinds = cards.map((card) => {
    if (card.classList.contains("review-instructions")) return "review-instructions";
    if (card.classList.contains("what-this-run-does")) return "what-this-run-does";
    if (card.classList.contains("lossless")) return "lossless";
    return card.querySelector(":scope > h2, :scope > summary")?.textContent?.trim() ?? "";
  });
  // Since #120 the review instructions sit inside "How to review this run".
  const card = detail?.querySelector(":scope > .card.how-to-review .review-instructions") ?? null;
  const items = card ? [...card.querySelectorAll(".review-instructions-item")].map((item) => {
    const heading = item.querySelector(".review-instructions-title");
    const link = heading?.querySelector("a");
    const printPath = heading?.querySelector(".print-path");
    const desc = item.querySelector(".review-instructions-description");
    return {
      headingId: heading?.id ?? null,
      text: link?.textContent ?? null,
      href: link?.getAttribute("href") ?? null,
      titleAttr: link?.getAttribute("title") ?? null,
      printPath: printPath?.textContent ?? null,
      description: desc?.textContent ?? null,
    };
  }) : [];
  return {
    scripts: document.querySelectorAll("script").length,
    frames: document.querySelectorAll("iframe").length,
    cardKinds,
    hasCard: card !== null,
    cardLabelCount: card ? card.querySelectorAll(":scope > h2").length : 0,
    guideHeading: detail?.querySelector(":scope > .card.how-to-review > h2")?.textContent ?? null,
    items,
  };
})()`;

const liveResults = [];
if ((input.live || []).length > 0) {
  const browser = await openChrome(input.chrome, { timeoutMs: 60000 });
  try {
    for (const url of input.live) {
      await browser.goto("about:blank");
      await browser.goto(url);
      await browser.waitFor("Boolean(document.documentElement.dataset.runReady)");
      liveResults.push(await browser.evaluate(INSPECT_EXPR));
    }
  } finally {
    await browser.close();
  }
}

const staticResults = [];
if ((input.static || []).length > 0) {
  const browser = await openChrome(input.chrome, { javascript: false, timeoutMs: 60000 });
  try {
    for (const url of input.static) {
      await browser.goto(url);
      staticResults.push(await browser.evaluate(INSPECT_EXPR));
    }
  } finally {
    await browser.close();
  }
}

process.stdout.write(JSON.stringify({ live: liveResults, static: staticResults }));
