// SPDX-License-Identifier: Apache-2.0
// Checks the "How to review this run" checklist and comment stripping, and,
// when passed browser URLs, inspects the section on live and printable pages.
import { reviewChecklist, stripLeadingComments } from "../viewer/src/review-guide.ts";
import { openChrome } from "../tools/printable/cdp.mjs";

const input = JSON.parse(await new Promise((resolve) => {
  let text = "";
  process.stdin.on("data", (chunk) => (text += chunk));
  process.stdin.on("end", () => resolve(text));
}));

if (input.mode === "unit") {
  process.stdout.write(JSON.stringify({
    checklist: reviewChecklist(input.checklist),
    stripped: (input.sources || []).map((s) => stripLeadingComments(s)),
  }));
  process.exit(0);
}

const INSPECT = "(() => {" +
  "const detail = document.getElementById('run-detail');" +
  "const guide = document.getElementById('how-to-review');" +
  "if (!guide) return { exists: false };" +
  "const ids = [...document.querySelectorAll('[id]')].map((e) => e.id);" +
  "const steps = [...guide.querySelectorAll('.review-checklist-list > li')].map((li) => {" +
  "  const a = li.querySelector('a');" +
  "  return { text: li.textContent, href: a ? a.getAttribute('href') : null };" +
  "});" +
  "return {" +
  "  exists: true," +
  "  tag: guide.tagName," +
  "  labelledby: guide.getAttribute('aria-labelledby')," +
  "  heading: guide.querySelector(':scope > h2')?.textContent ?? null," +
  "  parts: [...guide.querySelectorAll('.review-guide-label')].map((h) => h.tagName + ' ' + h.textContent)," +
  "  missing: [...guide.querySelectorAll('.review-guide-missing')].map((p) => p.textContent)," +
  "  fileLinks: [...guide.querySelectorAll('.review-guide-file a')].map((a) => [a.textContent, a.getAttribute('title')])," +
  "  instructionsOpen: [...guide.querySelectorAll('details.review-instructions-full')].map((d) => d.open)," +
  "  instructionsText: guide.querySelector('.review-instructions-body')?.textContent ?? null," +
  "  commentShown: (guide.querySelector('.review-instructions-body')?.textContent ?? '').includes('<!--')," +
  "  steps," +
  "  brokenAnchors: steps.filter((s) => s.href && s.href.startsWith('#') && !ids.includes(s.href.slice(1))).map((s) => s.href)," +
  "  order: [...detail.querySelectorAll(':scope > .card')].map((c) => c.querySelector(':scope > h2, :scope > summary')?.textContent?.trim() ?? '')," +
  "  scripts: document.querySelectorAll('script').length," +
  "  aiLink: document.querySelector('.reader-links a[href=\"#how-to-review\"]')?.textContent ?? null," +
  "};" +
  "})()";

const out = { live: [], static: [] };
if ((input.live || []).length > 0) {
  const browser = await openChrome(input.chrome, { timeoutMs: 60000 });
  try {
    for (const url of input.live) {
      await browser.goto("about:blank");
      await browser.goto(url);
      await browser.waitFor("Boolean(document.documentElement.dataset.runReady)");
      await browser.waitFor("Boolean(document.querySelector('#how-to-review .review-checklist-list'))");
      out.live.push(await browser.evaluate(INSPECT));
    }
  } finally {
    await browser.close();
  }
}
if ((input.static || []).length > 0) {
  const browser = await openChrome(input.chrome, { javascript: false, timeoutMs: 60000 });
  try {
    for (const url of input.static) {
      await browser.goto(url);
      out.static.push(await browser.evaluate(INSPECT));
    }
  } finally {
    await browser.close();
  }
}
process.stdout.write(JSON.stringify(out));
