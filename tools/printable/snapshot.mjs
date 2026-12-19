// SPDX-License-Identifier: Apache-2.0
// Runs inside the drawn page (print media emulated, expandForPrint done) and
// returns the static printable document as a string. Serialised with
// toString(), so it must not use anything from its module scope.
//
// options: {
//   dir:      where the saved page sits, from the report root ("print/<id>/"),
//   runId:    the run id, or "" for print/index.html,
//   manifest: the run's run.json path from the report root, or "",
//   siteBase: the published report URL, or "",
//   nav:      the reader-links nav HTML (readers.mjs),
//   hints:    FORMAT_HINTS (formats.mjs),
//   title:    the page title, or "" to name it after the run,
// }
export function snapshot(options) {
  const { dir, runId, manifest, siteBase, nav, hints, title: pageTitle } = options;
  const doc = document;
  // The same rule as relativeTo() in readers.mjs.
  const relativeTo = (href) => {
    const at = href.indexOf("#");
    const path = at < 0 ? href : href.slice(0, at);
    const hash = at < 0 ? "" : href.slice(at);
    const from = dir.split("/").filter(Boolean);
    const to = path.split("/");
    let same = 0;
    while (same < from.length && same < to.length - 1 && from[same] === to[same]) same += 1;
    const rel = "../".repeat(from.length - same) + to.slice(same).join("/");
    return (rel || "./") + hash;
  };
  // A view may report back after the page was expanded: open everything again.
  for (const d of doc.querySelectorAll("details")) d.open = true;

  // The @media print rules from the page's own stylesheets, unwrapped, so the
  // saved page shows the print layout on screen as well as on paper.
  const printRules = [];
  for (const sheet of doc.styleSheets) {
    let rules;
    try { rules = sheet.cssRules; } catch { continue; }
    for (const rule of rules) {
      if (rule instanceof CSSMediaRule && /\bprint\b/.test(rule.media.mediaText)) {
        for (const inner of rule.cssRules) printRules.push(inner.cssText);
      }
    }
  }

  // Evaluator views are sandboxed frames: nothing they draw is in this DOM.
  // The panel already holds the evaluator's stored fields as text. Whether
  // the view had drawn, was still loading or had fallen back, every panel
  // with a view gets the same one-line note above those fields.
  doc.querySelectorAll("iframe, .eval-view-link, .eval-view-note").forEach((el) => el.remove());
  for (const body of doc.querySelectorAll("[data-view]")) {
    body.dataset.view = "printed";
    const note = doc.createElement("p");
    note.className = "eval-view-note";
    note.textContent = "This evaluator has its own interactive view; the printable page shows its stored fields.";
    body.insertBefore(note, body.querySelector(".eval-fields"));
  }
  // A <video> becomes a link to its file; the caption beside it stays.
  for (const video of doc.querySelectorAll("video")) {
    const src = video.getAttribute("src") || video.querySelector("source")?.getAttribute("src");
    if (!src) { video.remove(); continue; }
    const a = doc.createElement("a");
    a.href = src;
    a.textContent = "Screencast video file";
    video.replaceWith(a);
  }

  // Stale on a saved page, and the short digest repeats the full one.
  doc.querySelectorAll(".run-relative, .short-id:has(.print-full) > .stored-id:not(.print-full)").forEach((el) => el.remove());

  // The saved run.json is linked, not inlined.
  doc.querySelectorAll("pre.lossless-json").forEach((el) => el.remove());
  const lossless = doc.querySelector(".lossless-path");
  if (lossless && manifest) {
    lossless.textContent = "Saved as ";
    const a = doc.createElement("a");
    a.textContent = "run.json";
    a.setAttribute("href", new URL(manifest, location.href).href);
    lossless.appendChild(a);
  }

  // Binary files get a plain-text hint: what the file is, and how to read it.
  const hintFor = (path, mediaType) => {
    const ext = (path.split("/").pop() || "").split(".").pop().toLowerCase();
    const byExt = hints.find((row) => row.extensions.includes(ext));
    return byExt || hints.find((row) => mediaType && row.mediaTypes.includes(mediaType.toLowerCase())) || null;
  };
  for (const item of doc.querySelectorAll(".file-item, .evidence-list > li")) {
    if (item.querySelector(".print-hint")) continue;
    const named = item.querySelector(".print-path")?.textContent || (item.querySelector("[title]")?.getAttribute("title") || "").split("\n")[0];
    const row = hintFor(named.trim(), item.querySelector(".type-chip")?.getAttribute("title") || "");
    if (!row) continue;
    const hint = doc.createElement("span");
    hint.className = "print-hint";
    hint.textContent = row.hint;
    item.appendChild(hint);
  }

  // The reader-links nav, written fresh for this page.
  doc.querySelectorAll(".reader-links").forEach((el) => el.remove());
  const anchor = doc.querySelector(".page-header .subtitle") || doc.querySelector(".page-header h1");
  if (anchor && nav) anchor.insertAdjacentHTML("afterend", nav);

  // The Full lossless report and Provenance get real headings for readers
  // that skip <summary>.
  for (const summary of doc.querySelectorAll("details.card > summary")) {
    if (summary.querySelector("h2")) continue;
    const h = doc.createElement("h2");
    h.className = "print-summary-heading";
    while (summary.firstChild) h.appendChild(summary.firstChild);
    summary.appendChild(h);
  }

  // Scripts, controls, and anything still hidden.
  doc.querySelectorAll('script, noscript, link[rel="preload"], .theme, .copy-btn, .eval-panel-actions, .printable-link, .run-switch, #runs-status, [hidden]').forEach((el) => el.remove());
  doc.querySelectorAll("[tabindex], [aria-controls], [aria-selected], [aria-expanded]").forEach((el) => {
    for (const name of ["tabindex", "aria-controls", "aria-selected", "aria-expanded"]) el.removeAttribute(name);
  });
  doc.querySelectorAll("[role=tablist], [role=tab], [role=tabpanel], [role=none]").forEach((el) => el.removeAttribute("role"));

  // Hrefs: kept, made relative to the saved page so it works wherever the
  // report is published. Hash routes go to the interactive app. The reader
  // links are already written relative to this page.
  const root = new URL(".", location.href);
  for (const a of doc.querySelectorAll("a[href]")) {
    if (a.closest(".reader-links")) continue;
    const raw = a.getAttribute("href");
    const abs = new URL(raw, location.href);
    if (abs.origin !== root.origin || !abs.pathname.startsWith(root.pathname)) continue;
    // An in-page link (such as "listed under Files" to #evidence) stays in
    // the saved page when that id is in it; hash routes go to the live app.
    if (raw.startsWith("#") && raw.length > 1 && doc.getElementById(raw.slice(1))) continue;
    let rel = abs.pathname.slice(root.pathname.length);
    if (raw.startsWith("#")) rel = "index.html";
    a.setAttribute("href", relativeTo(rel + abs.hash));
    // On paper a relative URL helps nobody: print the published URL when the
    // build knows it, otherwise the stored path beside the link does the job.
    if (a.dataset.printUrl) {
      if (siteBase) a.dataset.printUrl = siteBase + rel + abs.hash;
      else delete a.dataset.printUrl;
    }
  }
  for (const img of doc.querySelectorAll("img[src]")) {
    const raw = img.getAttribute("src");
    if (!raw || raw.startsWith("data:") || raw.startsWith("blob:")) continue;
    let abs;
    try { abs = new URL(raw, location.href); } catch { continue; }
    if (abs.origin !== root.origin || !abs.pathname.startsWith(root.pathname)) continue;
    const rel = abs.pathname.slice(root.pathname.length);
    img.setAttribute("src", relativeTo(rel + abs.search + abs.hash));
  }
  for (const link of doc.querySelectorAll('link[rel="stylesheet"]')) {
    link.setAttribute("href", relativeTo(link.getAttribute("href")));
  }
  const style = doc.createElement("style");
  style.textContent = "/* Print layout, copied from style.css @media print. */\n" + printRules.join("\n");
  doc.head.appendChild(style);

  if (pageTitle) {
    doc.title = pageTitle;
  } else {
    const title = doc.querySelector(".summary-head .run-title")?.textContent?.trim();
    const when = doc.querySelector(".summary-head time")?.textContent?.trim();
    if (title) doc.title = title + (when ? " \u00b7 " + when : "") + " \u00b7 printable run report";
  }
  const meta = doc.createElement("meta");
  meta.name = "generator";
  meta.content = "livingproof-reporter printable page";
  doc.head.appendChild(meta);
  const html = doc.documentElement;
  html.dataset.printable = runId || "index";
  for (const name of ["data-run-ready", "data-print-expanded"]) html.removeAttribute(name);
  return "<!doctype html>\n" + html.outerHTML + "\n";
}
