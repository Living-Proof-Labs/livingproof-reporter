// SPDX-License-Identifier: Apache-2.0
// Samples the report index while it loads. With JavaScript, #static-runs
// must never be visible. With JavaScript off, that list must be visible.
//   node tests/index_list_paint.mjs <chrome> <index-url>
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(join(dirname(fileURLToPath(import.meta.url)), "../viewer/package.json"));
const { chromium } = require("playwright-core");

const chrome = process.argv[2];
const url = process.argv[3];
if (!chrome || !url) {
  process.stderr.write("usage: index_list_paint.mjs <chrome> <index-url>\n");
  process.exit(2);
}

const browser = await chromium.launch({ executablePath: chrome, headless: true });
try {
  const page = await browser.newPage();
  await page.addInitScript(() => {
    window.__samples = [];
    const tick = () => {
      const el = document.getElementById("static-runs");
      if (el) {
        const style = getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        window.__samples.push(style.display !== "none" && rect.height > 0);
      }
      if (window.__samples.length < 30) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  await page.goto(url, { waitUntil: "domcontentloaded" });
  const firstHeading = await page.locator("h1").innerText();
  await page.waitForSelector(".history-row");
  await page.waitForTimeout(200);
  const withJs = await page.evaluate(() => ({
    n: window.__samples.length,
    visible: window.__samples.filter(Boolean).length,
    heading: document.querySelector("h1")?.textContent || "",
  }));
  withJs.firstHeading = firstHeading;

  const plain = await browser.newContext({ javaScriptEnabled: false });
  const off = await plain.newPage();
  await off.goto(url, { waitUntil: "domcontentloaded" });
  const box = await off.locator("#static-runs").boundingBox();
  const offText = await off.locator("#static-runs").innerText();
  await plain.close();

  process.stdout.write(
    JSON.stringify({
      withJs,
      off: { height: box ? box.height : 0, text: offText },
    }) + "\n",
  );
} finally {
  await browser.close();
}
