// SPDX-License-Identifier: Apache-2.0
// Prototype for issue #104: write print/<run-id>/index.html for every run in
// an assembled report by prerendering the live viewer with print media
// emulated, then saving the drawn DOM without scripts. One layout source:
// the viewer's own code and style.css draw the page.
//
//   node tools/printable/prerender.mjs --chrome <path> --report <dir> --base <served url of report>
//        [--site-url <published url of report>] [--run <id> ...]
//
// The report must be served over HTTP (the viewer fetches index.json and
// run.json). Prints one JSON line of timings to stdout.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { parseArgs } from "node:util";
import { openChrome } from "./cdp.mjs";
import { snapshot } from "./snapshot.mjs";

const { values } = parseArgs({
  options: {
    chrome: { type: "string" },
    report: { type: "string" },
    base: { type: "string" },
    "site-url": { type: "string", default: "" },
    run: { type: "string", multiple: true, default: [] },
    profile: { type: "string" },
  },
});
const base = values.base.replace(/\/?$/, "/");
const siteUrl = values["site-url"] ? values["site-url"].replace(/\/?$/, "/") : "";
const index = JSON.parse(readFileSync(join(values.report, "index.json"), "utf8"));
const entries = values.run.length ? index.runs.filter((r) => values.run.includes(r.id)) : index.runs;

const t0 = performance.now();
const chrome = await openChrome(values.chrome, { profile: values.profile });
const times = [];
try {
  await chrome.page("Emulation.setEmulatedMedia", {
    media: "print",
    features: [{ name: "prefers-color-scheme", value: "light" }],
  });
  // A build output should not depend on the builder's zone.
  await chrome.page("Emulation.setTimezoneOverride", { timezoneId: "UTC" });
  await chrome.page("Emulation.setLocaleOverride", { locale: "en-GB" });
  const launched = performance.now();
  for (const entry of entries) {
    const t = performance.now();
    // A fresh document per run: the app reads the hash once at load.
    await chrome.goto("about:blank");
    await chrome.goto(base + "index.html#run=" + encodeURIComponent(entry.id));
    await chrome.waitFor(`document.documentElement.dataset.runReady === ${JSON.stringify(entry.id)}`);
    const html = await chrome.evaluate(`(${snapshot.toString()})(${JSON.stringify(entry.id)}, ${JSON.stringify(entry.manifest)}, ${JSON.stringify(siteUrl)})`);
    const dir = join(values.report, "print", entry.id);
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, "index.html"), html.replaceAll(base, "../../"));
    times.push(performance.now() - t);
  }
  const sorted = [...times].sort((a, b) => a - b);
  process.stdout.write(JSON.stringify({
    runs: entries.length,
    chromeStartMs: Math.round(launched - t0),
    perRunMedianMs: Math.round(sorted[Math.floor(sorted.length / 2)] || 0),
    perRunMaxMs: Math.round(sorted[sorted.length - 1] || 0),
    totalMs: Math.round(performance.now() - t0),
  }) + "\n");
} finally {
  await chrome.close();
}
