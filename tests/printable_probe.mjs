// SPDX-License-Identifier: Apache-2.0
// Opens printable run pages in headless Chrome with JavaScript turned off and
// reports what a reader with no scripts gets: the visible text, headings,
// links, and whether any script or frame is left.
// It also opens live viewer pages with JavaScript on and counts their
// Printable links, which must only appear when the printable page exists.
// stdin: {"chrome": path, "profile": folder, "urls": [url, ...],
//         "live": [{"url": url, "ready": js expression}, ...]}
// stdout: {"pages": [one entry per url], "live": [one entry per live url]}.
import { openChrome } from "../tools/printable/cdp.mjs";

const input = JSON.parse(await new Promise((resolve) => {
  let text = "";
  process.stdin.on("data", (chunk) => (text += chunk));
  process.stdin.on("end", () => resolve(text));
}));
const chrome = await openChrome(input.chrome, { profile: input.profile, javascript: false, timeoutMs: 60000 });
const pages = [];
try {
  for (const url of input.urls) {
    await chrome.goto(url);
    pages.push(await chrome.evaluate(`(() => ({
      title: document.title,
      text: document.body.innerText,
      html: document.documentElement.outerHTML.length,
      scripts: document.querySelectorAll("script").length,
      frames: document.querySelectorAll("iframe").length,
      headings: [...document.querySelectorAll("h1, h2, h3")].map((h) => h.tagName + " " + h.textContent.trim().replace(/\\s+/g, " ")),
      links: [...document.querySelectorAll("a[href]")].map((a) => ({ text: a.textContent.trim().replace(/\\s+/g, " "), href: a.getAttribute("href") })),
      stylesheet: getComputedStyle(document.body).fontFamily,
    }))()`));
  }
} finally {
  await chrome.close();
}
const live = [];
if ((input.live || []).length) {
  const browser = await openChrome(input.chrome, { timeoutMs: 60000 });
  try {
    for (const item of input.live) {
      await browser.goto("about:blank");
      await browser.goto(item.url);
      await browser.waitFor(item.ready);
      live.push(await browser.evaluate(`[...document.querySelectorAll("a.printable-link")].map((a) => a.getAttribute("href"))`));
    }
  } finally {
    await browser.close();
  }
}
process.stdout.write(JSON.stringify({ pages, live }));
