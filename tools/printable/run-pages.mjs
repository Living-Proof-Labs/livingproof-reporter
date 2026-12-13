// SPDX-License-Identifier: Apache-2.0
// Writes run/<run-id>/index.html for every run of an assembled report, plus
// run/index.json and a static run list in the report's index.html.
//
// The page is the viewer's own shell (styles, theme control, scripts) with
// the run's stored detail already in the HTML, so a fetch that does not run
// JavaScript can read it. The scripts then draw the interactive report on
// top. This does not use Chrome and is not part of `assemble`.
//
// `runs/<id>/` stays the run.json manifest. These pages use `run/<id>/`.
//
//   node tools/printable/run-pages.mjs --report <assembled report dir>
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve, sep } from "node:path";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";
import { readerLinks } from "./readers.mjs";

const RUN_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const CAVEAT = "Fixture evidence, not robot safety certification.";
const DECISION_NOTE = "Stored decisions; no regrading.";
const ENVIRONMENT_NOTE = "Incompatible environments and revisions remain separate.";

const escape = (text) =>
  String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function textOrNull(value) {
  return typeof value === "string" && value !== "" ? value : null;
}

function objectRecord(value) {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
  return value;
}

// Where a #run= fragment should go, or null to stay. `pathname` is the URL
// path (no query, no hash). `search` includes the leading "?". Kept in step
// with the inline script in redirectSnippet.
export function redirectTarget(pathname, search, hash, ids) {
  if (/[?&]print=/.test(search || "")) return null;
  if (!Array.isArray(ids) || ids.length === 0) return null;
  const path = String(pathname || "").replace(/\/index\.html$/, "");
  const nested = /\/run\/[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\/?$/.test(path);
  const match = /^#run=([^&]*)$/.exec(hash || "");
  if (match) {
    let id = "";
    try {
      id = decodeURIComponent(match[1]);
    } catch {
      return null;
    }
    if (!ids.includes(id)) return null;
    if (nested && (path.endsWith("/run/" + id) || path.endsWith("/run/" + id + "/"))) return null;
    return (nested ? "../" : "run/") + encodeURIComponent(id) + "/";
  }
  if (!nested && ids.length === 1 && (hash === "" || hash === "#" || hash === undefined)) {
    return "run/" + encodeURIComponent(ids[0]) + "/";
  }
  return null;
}

function redirectSnippet(ids) {
  const json = JSON.stringify(ids);
  // The function body is redirectTarget, inlined so the page needs no module.
  return (
    `<script type="application/json" id="livingproof-run-pages" data-run-pages-redirect>${json}</script>\n` +
    `<script data-run-pages-redirect>
(function () {
  if (/[?&]print=/.test(location.search)) return;
  var node = document.getElementById("livingproof-run-pages");
  if (!node) return;
  var ids;
  try { ids = JSON.parse(node.textContent || ""); } catch (e) { return; }
  if (!Array.isArray(ids) || ids.length === 0) return;
  var path = location.pathname.replace(/\\/index\\.html$/, "");
  var nested = /\\/run\\/[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\\/?$/.test(path);
  var match = /^#run=([^&]*)$/.exec(location.hash);
  if (match) {
    var id = "";
    try { id = decodeURIComponent(match[1]); } catch (e) { return; }
    if (ids.indexOf(id) < 0) return;
    if (nested && (path.endsWith("/run/" + id) || path.endsWith("/run/" + id + "/"))) return;
    location.replace((nested ? "../" : "run/") + encodeURIComponent(id) + "/");
    return;
  }
  if (!nested && ids.length === 1 && (location.hash === "" || location.hash === "#")) {
    location.replace("run/" + encodeURIComponent(ids[0]) + "/");
  }
})();
</script>\n`
  );
}

function stripRunPageMarks(html) {
  return html
    .replace(/\s*<script\b[^>]*\bdata-run-pages-redirect\b[^>]*>[\s\S]*?<\/script>/g, "")
    .replace(/\s*<section\b[^>]*\bdata-run-pages\b[^>]*>[\s\S]*?<\/section>/g, "")
    .replace(/\s*<nav\b[^>]*\bdata-run-pages\b[^>]*>[\s\S]*?<\/nav>/g, "")
    .replace(/\s*<script\b[^>]*\bdata-run-pages-boot\b[^>]*>[\s\S]*?<\/script>/g, "")
    .replace(/\s*<style\b[^>]*\bdata-run-pages-boot\b[^>]*>[\s\S]*?<\/style>/g, "");
}

function stripRedirect(html) {
  return html.replace(/\s*<script\b[^>]*\bdata-run-pages-redirect\b[^>]*>[\s\S]*?<\/script>/g, "");
}

function withRedirect(html, ids) {
  const cleaned = stripRedirect(html);
  const snippet = redirectSnippet(ids);
  const body = cleaned.indexOf("<body>");
  if (body < 0) throw new Error("index.html has no <body>");
  const at = body + "<body>".length;
  return cleaned.slice(0, at) + "\n  " + snippet + cleaned.slice(at);
}

function trialName(entry, run) {
  const trial = objectRecord(run && run.trial) || objectRecord(entry && entry.trial);
  const named = trial ? textOrNull(trial.name) : null;
  if (named) return named;
  if (typeof entry.trial === "string" && entry.trial !== "") return entry.trial;
  return textOrNull(run && run.id) || textOrNull(entry.id) || "Run";
}

function verdictOf(entry, run) {
  return textOrNull(run && run.verdict) || textOrNull(entry && entry.verdict);
}

function badge(verdict) {
  if (verdict === null) return `<span class="badge">Not stored</span>`;
  const known = verdict === "PASS" || verdict === "FAIL" || verdict === "INCONCLUSIVE";
  const suffix = known ? " badge-" + verdict : "";
  return `<span class="badge${suffix}">${escape(verdict)}</span>`;
}

function environmentRows(provenance) {
  const record = objectRecord(provenance);
  if (record === null) return [];
  const rows = [];
  const push = (label, key) => {
    if (!Object.hasOwn(record, key)) return;
    const value = record[key];
    if (value === null) rows.push([label, "Not stored"]);
    else if (typeof value === "string") rows.push([label, value === "" ? "Not stored" : value]);
  };
  push("Verifier version", "verifier_version");
  push("Revision", "commit");
  push("Config ref", "config_ref");
  push("Completed at", "completed_at");
  const simulator = objectRecord(record.simulator);
  if (simulator) {
    for (const [label, key] of [
      ["Simulator", "name"],
      ["Simulator distribution", "distribution"],
      ["Simulator version", "version"],
    ]) {
      if (!Object.hasOwn(simulator, key)) continue;
      const value = simulator[key];
      if (typeof value === "string" && value !== "") rows.push([label, value]);
    }
  }
  return rows;
}

function loadResults(reportDir, entry, run) {
  const manifest = textOrNull(entry.manifest);
  if (manifest === null) return [];
  const folder = dirname(join(reportDir, manifest));
  const evaluators = Array.isArray(run && run.evaluators) ? run.evaluators : [];
  const loaded = [];
  for (const evaluator of evaluators) {
    const record = objectRecord(evaluator);
    if (record === null || typeof record.id !== "string") continue;
    let result = null;
    const artifacts = Array.isArray(record.artifacts) ? record.artifacts : [];
    for (const artifact of artifacts) {
      if (typeof artifact !== "string" || artifact === "" || artifact.includes("..") || artifact.startsWith("/")) continue;
      const file = join(folder, artifact);
      if (!file.startsWith(folder + sep) && file !== folder) continue;
      try {
        result = JSON.parse(readFileSync(file, "utf8"));
        break;
      } catch {
        result = null;
      }
    }
    loaded.push({ evaluator: record, result });
  }
  return loaded;
}

function metricRows(loaded) {
  const rows = [];
  for (const { evaluator, result } of loaded) {
    const descriptor = result ? objectRecord(result.descriptor) : null;
    const facts = descriptor && Array.isArray(descriptor.facts) ? descriptor.facts : [];
    const title = (descriptor && textOrNull(descriptor.title)) || evaluator.id;
    for (const item of facts) {
      const fact = objectRecord(item);
      const label = fact ? textOrNull(fact.label) : null;
      const state = fact ? textOrNull(fact.state) : null;
      const detail = fact ? textOrNull(fact.detail) : null;
      if (label === null || state === null || detail === null) continue;
      rows.push({ title, label, state, detail });
    }
  }
  return rows;
}

function noteTexts(loaded) {
  const seen = new Set();
  const notes = [];
  const add = (value) => {
    const text = textOrNull(value);
    if (text === null || seen.has(text)) return;
    seen.add(text);
    notes.push(text);
  };
  for (const { result } of loaded) {
    if (result === null) continue;
    const descriptor = objectRecord(result.descriptor);
    const findings = descriptor && Array.isArray(descriptor.findings) ? descriptor.findings : [];
    for (const item of findings) {
      const finding = objectRecord(item);
      if (finding) add(finding.text);
    }
    const payload = objectRecord(result.payload);
    if (payload) add(payload.note);
    const scenario = objectRecord(result.scenario);
    if (scenario) add(scenario.summary);
    if (descriptor) {
      add(descriptor.success_copy);
      add(descriptor.details_copy);
    }
  }
  return notes;
}

function table(rows) {
  const body = rows
    .map(([label, value]) => `<tr><th scope="row">${escape(label)}</th><td>${escape(value)}</td></tr>`)
    .join("");
  return `<table class="meta-table"><tbody>${body}</tbody></table>`;
}

function printHref(id) {
  return "../../print/" + encodeURIComponent(id) + "/";
}

function hasPrint(reportDir, id) {
  return existsSync(join(reportDir, "print", id, "index.html"));
}

// The static run detail. `loaded` is [{evaluator, result}].
export function articleHtml(entry, run, loaded, options) {
  const id = entry.id;
  const name = trialName(entry, run);
  const verdict = verdictOf(entry, run);
  const started = textOrNull(run && run.started_at) || textOrNull(entry.started_at);
  const evaluators = Array.isArray(run && run.evaluators) ? run.evaluators : [];
  const evaluatorItems = evaluators
    .filter((item) => item && typeof item.id === "string")
    .map((item) => {
      const version = textOrNull(item.version);
      const mark = textOrNull(item.verdict);
      const who = escape(item.id) + (version ? " " + escape(version) : "");
      return `<li>${who} ${mark ? badge(mark) : badge(null)}</li>`;
    })
    .join("");
  const env = environmentRows(run && run.provenance);
  const metrics = metricRows(loaded);
  const notes = noteTexts(loaded);
  const metricBody = metrics.length
    ? `<table class="meta-table"><tbody>${metrics
        .map(
          (row) =>
            `<tr><th scope="row">${escape(row.title)} · ${escape(row.label)}</th><td>${escape(row.state)}. ${escape(row.detail)}</td></tr>`,
        )
        .join("")}</tbody></table>`
    : `<p>Not stored.</p>`;
  const noteBody = notes.length ? `<ul>${notes.map((note) => `<li>${escape(note)}</li>`).join("")}</ul>` : `<p>Not stored.</p>`;
  const print = options.hasPrint
    ? `<p><a class="printable-link" href="${printHref(id)}">Printable version</a></p>`
    : "";
  const startedRow = started
    ? `<tr><th scope="row">Started</th><td><time datetime="${escape(started)}">${escape(started)}</time></td></tr>`
    : `<tr><th scope="row">Started</th><td>Not stored</td></tr>`;
  return `<article class="run-static" data-run-id="${escape(id)}">
      <p class="card-note">${escape(CAVEAT)}</p>
      <section class="card" aria-labelledby="decision-heading">
        <h2 id="decision-heading">Saved decision</h2>
        <p>${escape(DECISION_NOTE)}</p>
        <p>Run verdict ${badge(verdict)}</p>
        <p>Run id <span class="stored-id">${escape(id)}</span></p>
        ${evaluatorItems ? `<ul>${evaluatorItems}</ul>` : ""}
      </section>
      <section class="card" aria-labelledby="trial-heading">
        <h2 id="trial-heading">Trial</h2>
        <table class="meta-table"><tbody>
          <tr><th scope="row">Trial</th><td>${escape(name)}</td></tr>
          ${startedRow}
        </tbody></table>
      </section>
      <section class="card" aria-labelledby="environment-heading">
        <h2 id="environment-heading">Environment and revision</h2>
        <p>${escape(ENVIRONMENT_NOTE)}</p>
        ${env.length ? table(env) : `<p>Not stored.</p>`}
      </section>
      <section class="card" aria-labelledby="metrics-heading">
        <h2 id="metrics-heading">Metrics</h2>
        ${metricBody}
      </section>
      <section class="card" aria-labelledby="notes-heading">
        <h2 id="notes-heading">Notes</h2>
        ${noteBody}
      </section>
      ${print}
    </article>`;
}

// A stored instant, in the viewer's words, fixed to UTC so the page does not
// depend on the machine that built it. "11 Dec 2026, 01:00 UTC".
export function startedLabel(iso) {
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms) || typeof Intl === "undefined") return iso;
  let parts;
  try {
    parts = {};
    for (const part of new Intl.DateTimeFormat("en-GB", {
      timeZone: "UTC",
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(new Date(ms))) {
      parts[part.type] = part.value;
    }
  } catch {
    return iso;
  }
  if (!parts.day || !parts.month || !parts.year || !parts.hour || !parts.minute) return iso;
  return parts.day + " " + parts.month + " " + parts.year + ", " + parts.hour + ":" + parts.minute + " UTC";
}

function startedText(entry) {
  const started = textOrNull(entry && entry.started_at);
  if (started === null) return { iso: null, label: "Time not stored" };
  return { iso: started, label: startedLabel(started) };
}

function timeElement(entry) {
  const when = startedText(entry);
  if (when.iso === null) return `<span>${escape(when.label)}</span>`;
  return `<time datetime="${escape(when.iso)}">${escape(when.label)}</time>`;
}

// Earlier runs first. A missing start time sorts after every stored time,
// and equal times keep run-id order.
function byStarted(a, b) {
  const as = textOrNull(a && a.started_at);
  const bs = textOrNull(b && b.started_at);
  if (as === null && bs === null) return String(a.id) < String(b.id) ? -1 : 1;
  if (as === null) return 1;
  if (bs === null) return -1;
  if (as !== bs) return as < bs ? -1 : 1;
  return String(a.id) < String(b.id) ? -1 : String(a.id) > String(b.id) ? 1 : 0;
}

function stepLink(kind, entry) {
  const name = trialName(entry, null);
  const verdict = verdictOf(entry, null);
  const href = "../" + encodeURIComponent(entry.id) + "/";
  const rel = kind === "Previous" ? "prev" : "next";
  return `<a class="run-pager-step" rel="${rel}" href="${href}"><span class="run-pager-kicker">${kind} run</span> <span class="run-pager-name">${escape(name)}</span> ${timeElement(entry)} ${badge(verdict)}</a>`;
}

// Compact movement between runs. The full list stays on the report index.
function pagerHtml(runs, currentId) {
  const ordered = [...runs].sort(byStarted);
  const at = ordered.findIndex((entry) => entry.id === currentId);
  const previous = at > 0 ? ordered[at - 1] : null;
  const next = at >= 0 && at < ordered.length - 1 ? ordered[at + 1] : null;
  const steps = [previous ? stepLink("Previous", previous) : "", next ? stepLink("Next", next) : ""].join("");
  return `<nav class="run-pager" aria-label="Run navigation" data-run-pages><a class="run-pager-all" href="../../index.html">All runs</a>${steps}</nav>`;
}

function indexListHtml(reportDir, runs) {
  const items = runs
    .map((entry) => {
      const id = entry.id;
      const name = trialName(entry, null);
      const verdict = verdictOf(entry, null);
      const print = hasPrint(reportDir, id)
        ? ` <a href="print/${encodeURIComponent(id)}/">Printable version</a>`
        : "";
      return `<li><a href="run/${encodeURIComponent(id)}/">${escape(name)}</a> ${timeElement(entry)} ${badge(verdict)} <span class="stored-id">${escape(id)}</span>${print}</li>`;
    })
    .join("");
  return `<section id="static-runs" class="card" aria-labelledby="static-runs-heading" data-run-pages>
      <h2 id="static-runs-heading">Runs</h2>
      <p class="card-note">${escape(CAVEAT)} Each link is that run's page.</p>
      <ul class="runs-list">${items}</ul>
    </section>`;
}

function replaceRunDetail(html, inner) {
  const start = html.indexOf('<div id="run-detail"');
  const end = html.indexOf('<section id="run-switch"');
  if (start < 0 || end < 0 || end < start) {
    throw new Error("index.html has no #run-detail before #run-switch");
  }
  return (
    html.slice(0, start) +
    `<div id="run-detail" class="report-cards">\n      ${inner}\n    </div>\n    ` +
    html.slice(end)
  );
}

const HISTORY_TITLE = "Run history";
const HISTORY_SUBTITLE =
  "Every run these results hold, newest first, across scenarios. Find a run here, or pick a scenario to compare its runs.";

// The heading the history view will set, written now so it does not change
// when the script starts. The report's own words stay on the elements.
function historyShell(html) {
  const h1 = /<h1>([^<]*)<\/h1>/.exec(html);
  const subtitle = /<p class="subtitle">([^<]*)<\/p>/.exec(html);
  let out = html;
  if (h1) {
    out = out.replace(
      /<h1>[^<]*<\/h1>/,
      `<h1 data-report-title="${escape(h1[1])}">${HISTORY_TITLE}</h1>`,
    );
  }
  if (subtitle) {
    out = out.replace(
      /<p class="subtitle">[^<]*<\/p>/,
      `<p class="subtitle" data-report-subtitle="${escape(subtitle[1])}">${escape(HISTORY_SUBTITLE)}</p>`,
    );
  }
  return out.replace(/<title>[^<]*<\/title>/, "<title>Run history · Living Proof Labs</title>");
}

function clearStatus(html) {
  return html.replace(/(<p id="runs-status"[^>]*>)[\s\S]*?(<\/p>)/, "$1$2");
}

function retitle(html, title, description) {
  let out = html.replace(/<title>[^<]*<\/title>/, `<title>${escape(title)}</title>`);
  const meta = `<meta name="description" content="${escape(description)}">`;
  if (out.includes('name="description"')) {
    out = out.replace(/<meta name="description" content="[^"]*">/, meta);
  } else {
    out = out.replace("</head>", `  ${meta}\n</head>`);
  }
  return out;
}

function retargetAssets(html) {
  return html
    .replace('href="style.css"', 'href="../../style.css"')
    .replace('src="run-files.js"', 'src="../../run-files.js"')
    .replace('src="app.js"', 'src="../../app.js"');
}

function placeNav(html, runId, includePrint) {
  const nav = includePrint ? readerLinks("live", runId) : readerLinks("live", runId).replace(/<li><a href="[^"]*">Printable version<\/a><\/li>/, "");
  if (html.includes('class="reader-links"')) {
    return html.replace(/<nav class="reader-links"[\s\S]*?<\/nav>/, nav);
  }
  const subtitle = /<p class="subtitle">[\s\S]*?<\/p>/.exec(html);
  if (!subtitle) throw new Error("index.html has no header subtitle");
  const at = subtitle.index + subtitle[0].length;
  return html.slice(0, at) + "\n      " + nav + html.slice(at);
}

function renderRunPage(shell, reportDir, entry, run, runs) {
  const id = entry.id;
  const loaded = loadResults(reportDir, entry, run);
  const name = trialName(entry, run);
  const verdict = verdictOf(entry, run) || "Not stored";
  const started = textOrNull(run && run.started_at) || textOrNull(entry.started_at) || "time not stored";
  const title = `${name} · ${verdict} · Living Proof Labs capability report`;
  const description = `${name} saved decision ${verdict}, run ${id}, started ${started}. ${CAVEAT}`;
  const printed = hasPrint(reportDir, id);
  let html = stripRunPageMarks(shell);
  html = html.replace("<html lang=\"en\">", `<html lang="en" data-run-page="${escape(id)}">`);
  html = retitle(html, title, description);
  html = retargetAssets(html);
  html = placeNav(html, id, printed);
  // The report index's alternate link is href="print/" (the print folder).
  // On this page it names this run's printable page. A run with no printable
  // page does not keep a link to the folder.
  if (printed) {
    html = html.replaceAll('href="print/"', `href="../../print/${encodeURIComponent(id)}/"`);
  } else {
    html = html.replace(/\s*<link\b[^>]*\bhref="print\/"[^>]*>/g, "");
  }
  html = clearStatus(html);
  html = html.replace(/<h1>[^<]*<\/h1>/, `<h1>${escape(name)}</h1>`);
  html = replaceRunDetail(html, articleHtml(entry, run, loaded, { hasPrint: printed }));
  // Leave #run-switch hidden and empty. The script moves that block onto the
  // page when it is visible, which is the full list this page does not show.
  const status = html.indexOf('<p id="runs-status"');
  if (status < 0) throw new Error("index.html has no runs status");
  html = html.slice(0, status) + pagerHtml(runs, id) + "\n    " + html.slice(status);
  return withRedirect(html, runs.map((item) => item.id));
}

function readRun(reportDir, entry) {
  const manifest = textOrNull(entry.manifest);
  if (manifest === null) return null;
  const file = resolve(reportDir, manifest);
  const root = resolve(reportDir);
  if (file !== root && !file.startsWith(root + sep)) {
    throw new Error("run manifest leaves the report: " + manifest);
  }
  return JSON.parse(readFileSync(file, "utf8"));
}

// Writes the pages and returns the run ids it wrote, sorted.
export function writeRunPages(reportDir) {
  const root = resolve(reportDir);
  const index = JSON.parse(readFileSync(join(root, "index.json"), "utf8"));
  const runs = Array.isArray(index.runs) ? index.runs : [];
  const bad = runs.filter((entry) => !entry || typeof entry.id !== "string" || !RUN_ID.test(entry.id)).map((entry) => JSON.stringify(entry && entry.id));
  if (bad.length) {
    throw new Error("refusing index.json ids that are not lowercase UUIDv7: " + bad.join(", "));
  }
  const shell = readFileSync(join(root, "index.html"), "utf8");
  const runRoot = resolve(root, "run");
  const written = [];
  for (const entry of runs) {
    const run = readRun(root, entry);
    const dir = resolve(runRoot, entry.id);
    if (!dir.startsWith(runRoot + sep)) throw new Error("page path leaves run/: " + entry.id);
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, "index.html"), renderRunPage(shell, root, entry, run, runs));
    written.push(entry.id);
  }
  mkdirSync(runRoot, { recursive: true });
  const ids = [...written].sort();
  writeFileSync(join(runRoot, "index.json"), JSON.stringify({ format: "livingproof-run-pages/1", runs: ids }, null, 2) + "\n");
  let indexHtml = stripRunPageMarks(shell);
  if (runs.length) {
    indexHtml = clearStatus(indexHtml);
    indexHtml = replaceRunDetail(indexHtml, indexListHtml(root, runs));
    indexHtml = withRedirect(indexHtml, ids);
    indexHtml = historyShell(indexHtml);
    // Before the stylesheet, so the class is set before the first paint.
    // The list stays in the HTML for a reader without JavaScript.
    const boot =
      '<script data-run-pages-boot>document.documentElement.classList.add("js")</script>\n' +
      "  <style data-run-pages-boot>html.js #static-runs{display:none}</style>\n  ";
    const head = indexHtml.indexOf("<head>");
    if (head < 0) throw new Error("index.html has no <head>");
    const at = head + "<head>".length;
    indexHtml = indexHtml.slice(0, at) + "\n  " + boot + indexHtml.slice(at);
  }
  writeFileSync(join(root, "index.html"), indexHtml);
  return ids;
}

function main() {
  const { values } = parseArgs({ options: { report: { type: "string" } } });
  if (!values.report) {
    process.stderr.write("run-pages: --report <assembled report dir> is required\n");
    process.exit(2);
  }
  try {
    const ids = writeRunPages(values.report);
    process.stdout.write(JSON.stringify({ runs: ids.length }) + "\n");
  } catch (error) {
    process.stderr.write("run-pages: " + error.message + "\n");
    process.exit(1);
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main();
}
