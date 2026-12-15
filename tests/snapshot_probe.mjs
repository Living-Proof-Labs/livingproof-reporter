// SPDX-License-Identifier: Apache-2.0
// Runs the printable-page snapshot on any served page and prints the saved
// HTML, so its rules can be checked on markup the fixtures do not produce.
// stdin: {"chrome": path, "profile": folder, "url": url, "id": run id, "manifest": path}
// stdout: the saved HTML.
import { openChrome } from "../tools/printable/cdp.mjs";
import { FORMAT_HINTS } from "../tools/printable/formats.mjs";
import { pageDir, readerLinks } from "../tools/printable/readers.mjs";
import { snapshot } from "../tools/printable/snapshot.mjs";

const input = JSON.parse(await new Promise((resolve) => {
  let text = "";
  process.stdin.on("data", (chunk) => (text += chunk));
  process.stdin.on("end", () => resolve(text));
}));
const chrome = await openChrome(input.chrome, { profile: input.profile, timeoutMs: 60000 });
try {
  await chrome.page("Emulation.setEmulatedMedia", { media: "print" });
  await chrome.goto(input.url);
  const options = {
    dir: pageDir("run", input.id),
    runId: input.id,
    manifest: input.manifest,
    siteBase: "",
    nav: readerLinks("run", input.id),
    hints: FORMAT_HINTS,
    title: "",
  };
  const html = await chrome.evaluate(`(${snapshot.toString()})(${JSON.stringify(options)})`);
  process.stdout.write(html);
} finally {
  await chrome.close();
}
