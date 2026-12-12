// SPDX-License-Identifier: Apache-2.0
// Runs inside the drawn run page (print media emulated, expandForPrint done)
// and returns the static printable document as a string. Serialised with
// toString(), so it must not use anything from its module scope.
export function snapshot(runId, manifest, siteBase) {
  const doc = document;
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
  if (lossless) {
    lossless.textContent = "Saved as ";
    const a = doc.createElement("a");
    a.textContent = "run.json";
    a.setAttribute("href", new URL(manifest, location.href).href);
    lossless.appendChild(a);
  }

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
  doc.querySelectorAll("script, noscript, .theme, .copy-btn, .printable-link, .run-switch, #runs-status, [hidden]").forEach((el) => el.remove());
  doc.querySelectorAll("[tabindex], [aria-controls], [aria-selected], [aria-expanded]").forEach((el) => {
    for (const name of ["tabindex", "aria-controls", "aria-selected", "aria-expanded"]) el.removeAttribute(name);
  });
  doc.querySelectorAll("[role=tablist], [role=tab], [role=tabpanel], [role=none]").forEach((el) => el.removeAttribute("role"));

  // Hrefs: kept, made relative to print/<run-id>/ so the page works wherever
  // the report is published. Hash routes go to the interactive app.
  const root = new URL(".", location.href);
  for (const a of doc.querySelectorAll("a[href]")) {
    const raw = a.getAttribute("href");
    const abs = new URL(raw, location.href);
    if (abs.origin !== root.origin || !abs.pathname.startsWith(root.pathname)) continue;
    // An in-page link (such as "listed under Files" to #evidence) stays in
    // the saved page when that id is in it; hash routes go to the live app.
    if (raw.startsWith("#") && raw.length > 1 && doc.getElementById(raw.slice(1))) continue;
    let rel = abs.pathname.slice(root.pathname.length);
    if (raw.startsWith("#")) rel = "index.html";
    a.setAttribute("href", "../../" + rel + abs.hash);
    // On paper a relative URL helps nobody: print the published URL when the
    // build knows it, otherwise the stored path beside the link does the job.
    if (a.dataset.printUrl) {
      if (siteBase) a.dataset.printUrl = siteBase + rel + abs.hash;
      else delete a.dataset.printUrl;
    }
  }
  for (const link of doc.querySelectorAll('link[rel="stylesheet"]')) {
    link.setAttribute("href", "../../" + link.getAttribute("href"));
  }
  const style = doc.createElement("style");
  style.textContent = "/* Print layout, copied from style.css @media print. */\n" + printRules.join("\n");
  doc.head.appendChild(style);

  const title = doc.querySelector(".summary-head .run-title")?.textContent?.trim();
  const when = doc.querySelector(".summary-head time")?.textContent?.trim();
  if (title) doc.title = title + (when ? " \u00b7 " + when : "") + " \u00b7 printable run report";
  const meta = doc.createElement("meta");
  meta.name = "generator";
  meta.content = "livingproof-reporter printable page";
  doc.head.appendChild(meta);
  const html = doc.documentElement;
  html.dataset.printable = runId;
  for (const name of ["data-run-ready", "data-print-expanded"]) html.removeAttribute(name);
  return "<!doctype html>\n" + html.outerHTML + "\n";
}
