// SPDX-License-Identifier: Apache-2.0
// The "reading this report" links: a small static nav in the page header of
// the report's own index.html, of print/index.html and of every printable run
// page. It is plain HTML, so a reader that does not run JavaScript sees it.
//
// This is the one place to add a link for every reader, such as a guide for
// AI readers: add an entry to SHARED below and every page gets it.
// `href` is relative to the report root; each page adjusts it.

// Links every page carries, after its own.
export const SHARED = [
  // { text: "For AI readers", href: "<path from the report root>" },
];

const ITEMS = {
  report: () => [
    { text: "Printable version for reading without JavaScript", href: "print/" },
  ],
  index: () => [
    { text: "Interactive report", href: "index.html" },
  ],
  run: (runId) => [
    { text: "All printable runs", href: "print/" },
    { text: "Interactive version of this run", href: "run/" + encodeURIComponent(runId) + "/" },
  ],
  // The prerendered interactive page at run/<id>/. Its own nav points back at
  // the report and, when the caller asks, at the printable page.
  live: (runId) => [
    { text: "All runs", href: "index.html" },
    { text: "Printable version", href: "print/" + encodeURIComponent(runId) + "/" },
  ],
};

// Where each kind of page sits, from the report root.
export function pageDir(kind, runId) {
  if (kind === "report") return "";
  if (kind === "index") return "print/";
  if (kind === "live") return "run/" + runId + "/";
  return "print/" + runId + "/";
}

// A root-relative href, made relative to a page in `dir`. snapshot.mjs runs
// in the page and carries its own copy of this rule; keep them the same.
export function relativeTo(dir, href) {
  const at = href.indexOf("#");
  const path = at < 0 ? href : href.slice(0, at);
  const hash = at < 0 ? "" : href.slice(at);
  const from = dir.split("/").filter(Boolean);
  const to = path.split("/");
  let same = 0;
  while (same < from.length && same < to.length - 1 && from[same] === to[same]) same += 1;
  const rel = "../".repeat(from.length - same) + to.slice(same).join("/");
  return (rel || "./") + hash;
}

const escape = (text) => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

// The nav as an HTML string. `data-printable-step` marks what the CI step
// wrote, so a second run replaces it instead of adding another.
export function readerLinks(kind, runId = "") {
  const dir = pageDir(kind, runId);
  const items = [...ITEMS[kind](runId), ...SHARED];
  const links = items.map((item) => `<li><a href="${escape(relativeTo(dir, item.href))}">${escape(item.text)}</a></li>`).join("");
  return `<nav class="reader-links" aria-label="Reading this report" data-printable-step><ul>${links}</ul></nav>`;
}

// The alternate-version link for the report's <head>.
export function alternateLink() {
  return '<link rel="alternate" type="text/html" href="print/" title="Printable version for reading without JavaScript" data-printable-step>';
}
