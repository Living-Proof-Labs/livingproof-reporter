// SPDX-License-Identifier: Apache-2.0
// Inspect generated versioned-report 404 pages in headless Chrome, including
// HTTP status codes, visibility of original 404 content, and catalog link navigation.
import { openChrome } from "../tools/printable/cdp.mjs";

const input = JSON.parse(await new Promise((resolve) => {
  let text = "";
  process.stdin.on("data", (chunk) => (text += chunk));
  process.stdin.on("end", () => resolve(text));
}));

const INSPECT = `(() => {
  const own = document.getElementById("livingproof-versioned-reports-404");
  const link = document.getElementById("livingproof-versioned-reports-link");
  const heading = document.getElementById("livingproof-versioned-reports-heading");
  const display = (el) => (el ? getComputedStyle(el).display : null);
  return {
    pathname: location.pathname,
    title: document.title,
    bodyText: document.body ? document.body.innerText : "",
    ownDisplay: display(own),
    heading: heading ? heading.textContent : null,
    href: link ? link.getAttribute("href") : null,
    headerDisplay: display(document.querySelector("header")),
    originalMainDisplay: display(document.querySelector("main.original")),
    footerDisplay: display(document.querySelector("footer.original-footer")),
  };
})()`;

const browser = await openChrome(input.chrome, { timeoutMs: 60000 });
const results = [];
try {
  const { frameTree } = await browser.page("Page.getFrameTree");
  const mainFrameId = frameTree.frame.id;
  await browser.page("Network.enable");
  let lastStatus = null;
  browser.onEvent((msg) => {
    if (
      msg.method === "Network.responseReceived" &&
      msg.params.type === "Document" &&
      msg.params.frameId === mainFrameId
    ) {
      lastStatus = msg.params.response.status;
    }
  });
  for (const item of input.cases) {
    lastStatus = null;
    await browser.goto("about:blank");
    lastStatus = null;
    await browser.goto(item.url);
    const status = lastStatus;
    const state = await browser.evaluate(INSPECT);
    let navigated = null;
    if (item.clickLink) {
      lastStatus = null;
      await browser.evaluate(
        'document.getElementById("livingproof-versioned-reports-link").click(); true;'
      );
      await browser.waitFor(
        `location.pathname === ${JSON.stringify(item.clickExpectedPath)} && document.readyState === "complete"`
      );
      const deadline = Date.now() + 5000;
      while (lastStatus === null && Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, 25));
      }
      navigated = {
        status: lastStatus,
        pathname: await browser.evaluate("location.pathname"),
        bodyText: await browser.evaluate("document.body ? document.body.innerText : ''"),
      };
    }
    results.push({ name: item.name, status, state, navigated });
  }
} finally {
  await browser.close();
}

process.stdout.write(JSON.stringify(results));
