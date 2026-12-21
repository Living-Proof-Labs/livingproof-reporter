// SPDX-License-Identifier: Apache-2.0
// Verifies pure Markdown parsing and artifact resolution helpers, and when given
// browser URLs checks rendered evaluator panels (JS on) and printable pages (JS off).
import {
  isEvaluatorImageOutput,
  isMarkdownOutputArtifact,
  isSafeExternalUrl,
  isSafeLinkableArtifact,
  isSafeRasterImageArtifact,
  parseMarkdown,
  resolveMarkdownImage,
  resolveMarkdownLink,
  resolveRelativeArtifactPath,
} from "../viewer/src/markdown.ts";
import { openChrome } from "../tools/printable/cdp.mjs";

const input = JSON.parse(await new Promise((resolve) => {
  let text = "";
  process.stdin.on("data", (chunk) => (text += chunk));
  process.stdin.on("end", () => resolve(text));
}));

if (input.mode === "unit") {
  const outputs = new Map((input.outputs || []).map((item) => [item.path, item]));
  const start = performance.now();
  const blocks = parseMarkdown(input.source || "");
  const elapsedMs = performance.now() - start;
  const resolvedImages = (input.images || []).map((src) => {
    const found = resolveMarkdownImage(input.basePath, src, outputs);
    return found ? found.path : null;
  });
  const resolvedLinks = (input.links || []).map((href) => {
    const found = resolveMarkdownLink(input.basePath, href, outputs);
    if (!found) return null;
    return found.kind === "external"
      ? { kind: "external", href: found.href }
      : { kind: "artifact", path: found.artifact.path };
  });
  process.stdout.write(JSON.stringify({
    blocks,
    elapsedMs,
    resolvedImages,
    resolvedLinks,
    relativePaths: (input.relPaths || []).map((raw) => resolveRelativeArtifactPath(input.basePath, raw)),
    externalUrls: (input.urls || []).map((raw) => isSafeExternalUrl(raw)),
    markdownFlags: (input.artifacts || []).map((a) => isMarkdownOutputArtifact(a, input.evaluatorId)),
    rasterFlags: (input.artifacts || []).map((a) => isSafeRasterImageArtifact(a)),
    imageOutputFlags: (input.artifacts || []).map((a) => isEvaluatorImageOutput(a, input.evaluatorId)),
    linkableFlags: (input.artifacts || []).map((a) => isSafeLinkableArtifact(a)),
  }), () => process.exit(0));
  await new Promise(() => {});
}

const INSPECT_EXPR = `(() => {
  const panels = [...document.querySelectorAll("#run-detail .eval-tabpanel")];
  const disclosures = [...document.querySelectorAll("#run-detail .eval-disclosure")];
  return {
    scripts: document.querySelectorAll("script").length,
    frames: document.querySelectorAll("iframe").length,
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
    collapsedAtRest: disclosures.every((d) => !d.open),
    panels: panels.map((panel) => {
      const mdSections = [...panel.querySelectorAll(".evaluator-markdown")].map((section) => {
        const body = section.querySelector(".evaluator-markdown-body");
        return {
          title: section.querySelector(".evaluator-markdown-head > h4")?.textContent ?? null,
          originalHref: section.querySelector(".evaluator-markdown-head a.evaluator-output-link")?.getAttribute("href") ?? null,
          originalText: section.querySelector(".evaluator-markdown-head a.evaluator-output-link")?.textContent ?? null,
          headings: [...body.querySelectorAll("h1,h2,h3,h4,h5,h6")].map((h) => ({ tag: h.tagName, cls: h.className, text: h.textContent })),
          paragraphs: [...body.querySelectorAll("p")].map((p) => p.textContent),
          links: [...body.querySelectorAll("a")].map((a) => ({ text: a.textContent, href: a.getAttribute("href"), rel: a.getAttribute("rel"), target: a.getAttribute("target") })),
          images: [...body.querySelectorAll("img")].map((img) => ({ alt: img.getAttribute("alt"), src: img.getAttribute("src"), complete: img.complete, naturalWidth: img.naturalWidth })),
          omitted: [...body.querySelectorAll(".md-image-omitted")].map((el) => el.textContent),
          codeBlocks: [...body.querySelectorAll("pre > code")].map((el) => el.textContent),
          tableHeaders: [...body.querySelectorAll("table th")].map((el) => ({ text: el.textContent, cls: el.className })),
          tableCells: [...body.querySelectorAll("table td")].map((el) => ({ text: el.textContent, cls: el.className })),
          listItems: [...body.querySelectorAll("li")].map((el) => el.textContent.trim()),
          blockquotes: [...body.querySelectorAll("blockquote")].map((el) => el.textContent.trim()),
          notes: [...body.querySelectorAll(".evaluator-markdown-note")].map((el) => el.textContent),
          errors: [...body.querySelectorAll(".evaluator-error")].map((el) => el.textContent),
          injectedScripts: body.querySelectorAll("script").length,
          rawHtmlImgs: body.querySelectorAll("img[onerror]").length,
          nestedAnchors: body.querySelectorAll("a a").length,
          textContent: body.textContent,
        };
      });
      const outputFigures = [...panel.querySelectorAll(".evaluator-outputs > .evaluator-output")].map((fig) => ({
        imgSrc: fig.querySelector("img")?.getAttribute("src") ?? null,
        imgAlt: fig.querySelector("img")?.getAttribute("alt") ?? null,
        naturalWidth: fig.querySelector("img")?.naturalWidth ?? 0,
        description: fig.querySelector(".evaluator-output-description")?.textContent ?? null,
        originalHref: fig.querySelector(".evaluator-output-file a.evaluator-output-link")?.getAttribute("href") ?? null,
      }));
      return {
        hidden: panel.hidden,
        mdSections,
        outputFigures,
      };
    }),
  };
})()`;

const liveResults = [];
if ((input.live || []).length > 0) {
  const browser = await openChrome(input.chrome, { timeoutMs: 60000 });
  try {
    await browser.page("Page.enable");
    await browser.page("Runtime.enable");
    for (const item of input.live) {
      const width = item.width || 1200;
      await browser.page("Emulation.setDeviceMetricsOverride", {
        width,
        height: 900,
        deviceScaleFactor: 1,
        mobile: width < 600,
      });
      await browser.goto("about:blank");
      await browser.goto(item.url);
      await browser.waitFor("Boolean(document.documentElement.dataset.runReady)");
      const before = await browser.evaluate(INSPECT_EXPR);
      await browser.evaluate(`(() => {
        for (const el of document.querySelectorAll("#run-detail .eval-mark")) el.click();
        return true;
      })()`);
      await new Promise((r) => setTimeout(r, 150));
      const after = await browser.evaluate(INSPECT_EXPR);
      liveResults.push({ width, before, after });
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
