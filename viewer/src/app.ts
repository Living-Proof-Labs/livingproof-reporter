// SPDX-License-Identifier: Apache-2.0
// Browser page for the static viewer. Loaded after run-files.js, which sets
// window.LivingProofRun. This file does not import that module, so the built
// app.js stays a separate script and the helpers stay the file Node tests load.
import { evaluatorCard, type EvaluatorCard, type EvaluatorFact } from "./cards";
import { safeMarkIcon } from "./icon";
import { observationRows } from "./evidence";
import { provenanceRows } from "./provenance";
import type { RunFiles } from "./run-files";
import { openingTime, openingTitle, satisfactionLine } from "./opening";
import { originPieces, storedTimeText } from "./time";
import {
  integrityTrials,
  omittedResultsNote,
  trialsSection,
  trialsSummary,
  type IntegrityTrialRow,
  type TrialResultRow,
  type TrialsSection,
} from "./trials";

declare global {
  interface Window {
    LivingProofRun: RunFiles;
  }
}

const statusEl = document.getElementById("runs-status") as HTMLElement;
const switchEl = document.getElementById("run-switch") as HTMLElement;
const listEl = document.getElementById("runs-list") as HTMLElement;
const detailEl = document.getElementById("run-detail") as HTMLElement;
const reportEl = detailEl.parentElement as HTMLElement;

function clear(node: HTMLElement): void {
  // The run switch lives in the detail only while a run is open. Park it
  // before the detail is emptied so a failed load can still offer the others.
  if (switchEl.parentElement === node) {
    reportEl.appendChild(switchEl);
  }
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

function badge(verdict: string | null | undefined): HTMLSpanElement {
  const span = document.createElement("span");
  const known = verdict !== null && verdict !== undefined && ["PASS", "FAIL", "INCONCLUSIVE"].includes(verdict);
  const safe = known ? verdict : "INCONCLUSIVE";
  span.className = "badge badge-" + safe;
  span.textContent = verdict || "UNKNOWN";
  return span;
}

// Summary started time and provenance completed time. Other cells stay as stored.
const TIME_LABELS = new Set(["Started At", "Completed At"]);

function appendStoredTime(parent: HTMLElement, text: string, datetime: string | null): void {
  if (datetime === null) {
    parent.appendChild(document.createTextNode(text));
    return;
  }
  const time = document.createElement("time");
  time.dateTime = datetime;
  time.title = datetime;
  time.textContent = text;
  parent.appendChild(time);
}

function addRow(table: HTMLTableElement, label: string, value: Node | string | null | undefined): void {
  const tr = document.createElement("tr");
  const th = document.createElement("th");
  th.textContent = label;
  const td = document.createElement("td");
  const shown = value instanceof Node || !TIME_LABELS.has(label) ? null : storedTimeText(value);
  if (value instanceof Node) {
    td.appendChild(value);
  } else if (shown !== null) {
    appendStoredTime(td, shown.text, shown.datetime);
  } else {
    td.textContent = value == null ? "—" : String(value);
  }
  tr.appendChild(th);
  tr.appendChild(td);
  table.appendChild(tr);
}

// Stored hashes, digests, commits, and run ids. A system monospace face keeps
// 0 and O, and 1 and l, distinct. Null and empty cells stay in the body face.
const STORED_ID_LABELS = new Set(["Run ID", "Config Digest", "Commit", "Digest"]);

function storedId(value: string): HTMLSpanElement {
  const span = document.createElement("span");
  span.className = "stored-id";
  span.textContent = value;
  return span;
}

function displayValue(label: string, value: unknown): Node | string | null | undefined {
  if (typeof value === "string" && value !== "" && STORED_ID_LABELS.has(label)) {
    return storedId(value);
  }
  if (value == null || typeof value === "string") {
    return value;
  }
  return String(value);
}

function appendStoredId(parent: HTMLElement, value: unknown): void {
  if (typeof value === "string" && value !== "") {
    parent.appendChild(storedId(value));
    return;
  }
  parent.appendChild(document.createTextNode(String(value)));
}

// The visible text stays `trial (id)`, or `id (id)` when the index has no trial.
function runButtonLabel(entry: { trial?: unknown; id?: unknown }): HTMLSpanElement {
  const label = document.createElement("span");
  const trial = entry.trial;
  const id = entry.id;
  if (typeof trial === "string" && trial !== "") {
    label.appendChild(document.createTextNode(trial));
  } else {
    appendStoredId(label, trial || id);
  }
  label.appendChild(document.createTextNode(" ("));
  appendStoredId(label, id);
  label.appendChild(document.createTextNode(")"));
  return label;
}

const files = window.LivingProofRun;
let schemaPromise: Promise<any> | null = null;

function loadSchema(): Promise<any> {
  if (schemaPromise === null) {
    schemaPromise = fetch("run.schema.json", { cache: "no-store" }).then(function (response) {
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      return response.json();
    });
  }
  return schemaPromise;
}

function sectionCard(title: string): HTMLElement {
  const section = document.createElement("section");
  section.className = "card";
  const heading = document.createElement("h2");
  heading.textContent = title;
  section.appendChild(heading);
  return section;
}

function showDetailMessage(text: string): void {
  clear(detailEl);
  const note = document.createElement("p");
  note.className = "card card-note";
  note.textContent = text;
  detailEl.appendChild(note);
}

function artifactLink(entry: any, artifact: any): HTMLAnchorElement {
  const a = document.createElement("a");
  a.href = files.artifactUrl(entry, artifact);
  a.textContent = artifact.path;
  return a;
}

function verdictBanner(run: any): HTMLDivElement {
  const banner = document.createElement("div");
  const verdict = run && run.verdict;
  const known = ["PASS", "FAIL", "INCONCLUSIVE"].includes(verdict);
  banner.className = "verdict-banner" + (known ? " verdict-" + verdict : "");
  const trial = run && run.trial && run.trial.name;
  if (trial) {
    const name = document.createElement("p");
    name.className = "verdict-trial";
    name.textContent = trial;
    banner.appendChild(name);
  }
  const label = document.createElement("p");
  label.className = "verdict-label";
  label.textContent = "Run verdict";
  banner.appendChild(label);
  banner.appendChild(badge(verdict));
  return banner;
}

function addText(parent: HTMLElement, className: string, text: string): void {
  const node = document.createElement("p");
  node.className = className;
  node.textContent = text;
  parent.appendChild(node);
}

function factStateLabel(state: string): string {
  if (state === "failed") {
    return "Failed";
  }
  if (state === "passed") {
    return "Passed";
  }
  if (state === "not_checked") {
    return "Not checked";
  }
  if (state === "setting") {
    return "Setting";
  }
  return state;
}

function renderFactGroup(heading: string, rows: EvaluatorFact[], article: HTMLElement): void {
  if (rows.length === 0) {
    return;
  }
  const section = document.createElement("section");
  section.className = "evaluator-facts";
  const groupHeading = document.createElement("h4");
  groupHeading.textContent = heading;
  section.appendChild(groupHeading);
  const list = document.createElement("ul");
  list.className = "fact-list";
  for (const fact of rows) {
    const item = document.createElement("li");
    item.className = "fact-row fact-" + fact.state;
    const state = document.createElement("span");
    state.className = "fact-state";
    state.textContent = factStateLabel(fact.state);
    const body = document.createElement("div");
    body.className = "fact-body";
    const label = document.createElement("p");
    label.className = "fact-label";
    label.textContent = fact.label;
    if (fact.usesDefault) {
      const marker = document.createElement("span");
      marker.className = "fact-default";
      marker.textContent = "Default";
      label.appendChild(document.createTextNode(" "));
      label.appendChild(marker);
    }
    const detail = document.createElement("p");
    detail.className = "fact-detail";
    detail.textContent = fact.detail;
    body.appendChild(label);
    body.appendChild(detail);
    item.appendChild(state);
    item.appendChild(body);
    list.appendChild(item);
  }
  section.appendChild(list);
  article.appendChild(section);
}

function renderCard(card: EvaluatorCard, container: HTMLElement): void {
  const article = document.createElement("article");
  article.className = "evaluator-card";
  const head = document.createElement("header");
  head.className = "evaluator-card-head";
  const titles = document.createElement("div");
  titles.className = "evaluator-titles";
  const title = document.createElement("h3");
  title.textContent = card.title;
  titles.appendChild(title);
  const identity = [card.id, card.version].filter(function (part) {
    return part !== null && part !== "";
  });
  if (identity.length > 0) {
    addText(titles, "evaluator-id", identity.join(" · "));
  }
  if (card.origin) {
    const origin = document.createElement("p");
    origin.className = "evaluator-origin";
    for (const piece of originPieces(card.origin)) {
      if (piece.kind === "text") {
        origin.appendChild(document.createTextNode(piece.text));
        continue;
      }
      origin.appendChild(document.createTextNode(piece.prefix));
      appendStoredTime(origin, piece.text, piece.datetime);
    }
    titles.appendChild(origin);
  }
  head.appendChild(titles);
  head.appendChild(badge(card.verdict));
  article.appendChild(head);
  if (card.purpose) {
    addText(article, "evaluator-purpose", card.purpose);
  }
  renderFactGroup("Checks", card.checks, article);
  renderFactGroup("Not checked", card.notChecked, article);
  renderFactGroup("Settings used", card.settings, article);
  if (card.findings.length > 0) {
    const findings = document.createElement("section");
    findings.className = "evaluator-findings";
    const findingsHeading = document.createElement("h4");
    findingsHeading.textContent = "Findings";
    findings.appendChild(findingsHeading);
    const list = document.createElement("ul");
    for (const finding of card.findings) {
      const item = document.createElement("li");
      if (finding.severity) {
        const severity = document.createElement("span");
        severity.className = "finding-severity";
        severity.textContent = finding.severity;
        item.appendChild(severity);
        item.appendChild(document.createTextNode(" "));
      }
      const text = document.createElement("span");
      text.className = "finding-text";
      text.textContent = finding.text;
      item.appendChild(text);
      list.appendChild(item);
    }
    findings.appendChild(list);
    article.appendChild(findings);
  }
  if (card.scenarioVerdict || card.scenarioSummary) {
    const scenario = document.createElement("section");
    scenario.className = "evaluator-scenario";
    const scenarioHeading = document.createElement("h4");
    scenarioHeading.textContent = "Scenario";
    scenario.appendChild(scenarioHeading);
    if (card.scenarioVerdict) {
      scenario.appendChild(badge(card.scenarioVerdict));
    }
    if (card.scenarioSummary) {
      addText(scenario, "scenario-summary", card.scenarioSummary);
    }
    article.appendChild(scenario);
  }
  container.appendChild(article);
}

const SVG_NS = "http://www.w3.org/2000/svg";

function verdictPipClass(verdict: string | null): string {
  if (verdict === "PASS" || verdict === "FAIL" || verdict === "INCONCLUSIVE") {
    return "pip-" + verdict;
  }
  return "pip-UNKNOWN";
}

function pipGlyph(verdict: string | null): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "2.2");
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("stroke-linejoin", "round");
  if (verdict === "PASS") {
    path.setAttribute("d", "M3.2 8.2 6.1 11.1 12.8 4.4");
  } else if (verdict === "FAIL") {
    path.setAttribute("d", "M4.2 4.2 11.8 11.8 M11.8 4.2 4.2 11.8");
  } else {
    path.setAttribute("d", "M4 8h8");
  }
  svg.appendChild(path);
  return svg;
}

function markLetter(title: string): string {
  const trimmed = title.trim();
  return trimmed === "" ? "?" : trimmed.charAt(0).toLocaleUpperCase();
}

// The stored icon is a CSS mask painted in the face colour. The SVG stays
// inside the mask URL, so a style rule in the picture cannot restyle the page.
function markGlyph(markup: string): HTMLSpanElement | null {
  const safe = safeMarkIcon(markup);
  if (safe === null) {
    return null;
  }
  const glyph = document.createElement("span");
  glyph.className = "eval-glyph";
  glyph.style.setProperty(
    "--mark-icon",
    'url("data:image/svg+xml,' + encodeURIComponent(safe) + '")',
  );
  return glyph;
}

function evaluatorMark(card: EvaluatorCard, index: number, panelId: string): HTMLButtonElement {
  const tab = document.createElement("button");
  tab.type = "button";
  tab.className = "eval-mark";
  tab.id = "evaluator-tab-" + String(index);
  tab.setAttribute("role", "tab");
  tab.setAttribute("aria-controls", panelId);
  const verdict = card.verdict || "UNKNOWN";
  tab.setAttribute("aria-label", card.title + ", " + verdict);

  const face = document.createElement("span");
  face.className = "eval-face";
  face.setAttribute("aria-hidden", "true");
  const icon = card.iconSvg ? markGlyph(card.iconSvg) : null;
  if (icon) {
    face.appendChild(icon);
  } else {
    const letter = document.createElement("span");
    letter.className = "eval-fallback";
    letter.textContent = markLetter(card.title);
    face.appendChild(letter);
  }
  const pip = document.createElement("span");
  pip.className = "eval-pip " + verdictPipClass(card.verdict);
  pip.appendChild(pipGlyph(card.verdict));
  face.appendChild(pip);

  const name = document.createElement("span");
  name.className = "eval-name";
  name.textContent = card.title;
  tab.appendChild(face);
  tab.appendChild(name);
  return tab;
}

function onEvaluatorKey(event: KeyboardEvent, tabs: HTMLButtonElement[]): void {
  const key = event.key;
  if (key !== "ArrowRight" && key !== "ArrowLeft" && key !== "Home" && key !== "End") {
    return;
  }
  event.preventDefault();
  const current = tabs.indexOf(event.currentTarget as HTMLButtonElement);
  let next = current;
  if (key === "ArrowRight") {
    next = (current + 1) % tabs.length;
  } else if (key === "ArrowLeft") {
    next = (current - 1 + tabs.length) % tabs.length;
  } else if (key === "Home") {
    next = 0;
  } else {
    next = tabs.length - 1;
  }
  // Arrow keys move between marks. They do not open a panel. Opening is a
  // choice, the same as the earlier report.
  for (let i = 0; i < tabs.length; i += 1) {
    tabs[i].tabIndex = i === next ? 0 : -1;
  }
  tabs[next].focus();
}

async function renderEvaluatorResult(
  entry: any,
  artifact: any,
  evaluator: any,
  container: HTMLElement,
): Promise<{ card: EvaluatorCard; loaded: boolean }> {
  let result: unknown = null;
  let problem: string | null = null;
  try {
    const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store" });
    if (!response.ok) {
      throw new Error("HTTP " + response.status);
    }
    result = await response.json();
  } catch (err) {
    problem = (err as Error).message;
  }
  const card = evaluatorCard(evaluator, result);
  renderCard(card, container);
  if (problem) {
    addText(container, "evaluator-error", "Could not load the evaluator result: " + problem);
  }
  return { card: card, loaded: problem === null };
}

async function fillEvaluatorPanel(
  entry: any,
  run: any,
  evaluator: any,
  panel: HTMLElement,
): Promise<{ card: EvaluatorCard; findings: number; loaded: boolean }> {
  let card: EvaluatorCard | null = null;
  let findings = 0;
  let loaded = true;
  let saw = false;
  for (const id of evaluator.artifacts || []) {
    const artifact = files.artifactById(run, id);
    if (artifact && artifact.role === "evaluator-result") {
      saw = true;
      const outcome = await renderEvaluatorResult(entry, artifact, evaluator, panel);
      if (card === null) {
        card = outcome.card;
      }
      if (outcome.loaded) {
        findings += outcome.card.findings.length;
      } else {
        loaded = false;
      }
    }
  }
  if (!saw || card === null) {
    card = evaluatorCard(evaluator, null);
    renderCard(card, panel);
    return { card: card, findings: 0, loaded: false };
  }
  return { card: card, findings: findings, loaded: loaded };
}

// One circular mark per stored evaluator: the stored icon, the title, and a
// pip for the stored verdict. Every panel starts closed. Choosing a mark
// opens that evaluator's stored panel between the marks and the satisfaction
// line. Choosing the open mark again closes it. The satisfaction line uses
// stored finding counts. A result that failed to load is left off that line.
async function renderEvaluators(entry: any, run: any, section: HTMLElement): Promise<void> {
  const evaluators = run.evaluators || [];
  if (evaluators.length === 0) {
    return;
  }
  const block = document.createElement("div");
  block.className = "evaluators";
  const label = document.createElement("p");
  label.className = "evaluators-label";
  label.textContent = "Evaluators";
  block.appendChild(label);
  const row = document.createElement("div");
  row.className = "eval-row";
  row.setAttribute("role", "tablist");
  row.setAttribute("aria-label", "Evaluators");
  const panels = document.createElement("div");
  panels.className = "eval-panels";
  block.appendChild(row);
  block.appendChild(panels);
  section.appendChild(block);
  const tabs: HTMLButtonElement[] = [];
  const panelEls: HTMLElement[] = [];
  const counts: number[] = [];
  let known = true;
  let chosen = -1;

  function select(index: number): void {
    chosen = chosen === index ? -1 : index;
    for (let i = 0; i < tabs.length; i += 1) {
      const on = i === chosen;
      tabs[i].setAttribute("aria-selected", on ? "true" : "false");
      tabs[i].tabIndex = on || (chosen === -1 && i === index) ? 0 : -1;
      panelEls[i].hidden = !on;
    }
  }

  for (let index = 0; index < evaluators.length; index += 1) {
    const panel = document.createElement("div");
    panel.className = "eval-panel";
    panel.id = "evaluator-panel-" + String(index);
    panel.setAttribute("role", "tabpanel");
    panel.hidden = true;
    const outcome = await fillEvaluatorPanel(entry, run, evaluators[index], panel);
    if (outcome.loaded) {
      counts.push(outcome.findings);
    } else {
      known = false;
    }
    const tab = evaluatorMark(outcome.card, index, panel.id);
    panel.setAttribute("aria-labelledby", tab.id);
    tab.setAttribute("aria-selected", "false");
    tab.tabIndex = index === 0 ? 0 : -1;
    tab.addEventListener("click", function () {
      select(index);
    });
    tab.addEventListener("keydown", function (event) {
      onEvaluatorKey(event, tabs);
    });
    tabs.push(tab);
    panelEls.push(panel);
    row.appendChild(tab);
    panels.appendChild(panel);
  }
  const line = known ? satisfactionLine(counts) : null;
  if (line) {
    const note = document.createElement("p");
    note.className = line.quiet ? "callout-ok" : "callout-headline";
    note.textContent = line.text;
    block.appendChild(note);
  }
}

function trialsTable(rows: TrialResultRow[]): HTMLTableElement {
  const columns: { key: keyof TrialResultRow; label: string }[] = [];
  if (
    rows.some(function (row) {
      return row.trial !== null;
    })
  ) {
    columns.push({ key: "trial", label: "Trial" });
  }
  if (
    rows.some(function (row) {
      return row.status !== null;
    })
  ) {
    columns.push({ key: "status", label: "Status" });
  }
  if (
    rows.some(function (row) {
      return row.evidence !== null;
    })
  ) {
    columns.push({ key: "evidence", label: "Evidence" });
  }
  if (
    rows.some(function (row) {
      return row.digest !== null;
    })
  ) {
    columns.push({ key: "digest", label: "Digest" });
  }
  const table = document.createElement("table");
  table.className = "trials-table";
  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const column of columns) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = column.label;
    headRow.appendChild(cell);
  }
  head.appendChild(headRow);
  table.appendChild(head);
  const body = document.createElement("tbody");
  for (const row of rows) {
    const tr = document.createElement("tr");
    for (const column of columns) {
      const cell = document.createElement("td");
      cell.dataset.label = column.label;
      const value = row[column.key];
      if (
        column.key === "status" &&
        value !== null &&
        ["PASS", "FAIL", "INCONCLUSIVE"].includes(value)
      ) {
        cell.appendChild(badge(value));
      } else if (column.key === "digest" && typeof value === "string" && value !== "") {
        cell.appendChild(storedId(value));
      } else {
        cell.textContent = value === null ? "—" : value;
      }
      tr.appendChild(cell);
    }
    body.appendChild(tr);
  }
  table.appendChild(body);
  return table;
}

function renderTrialsBlock(section: TrialsSection, trialName: string | null): HTMLElement {
  const block = document.createElement("section");
  block.className = "trials";
  if (trialName) {
    addText(block, "trials-name", trialName);
  }
  const summary = document.createElement("table");
  summary.className = "meta-table";
  for (const row of trialsSummary(section)) {
    addRow(summary, row.label, row.value);
  }
  if (summary.rows.length > 0) {
    block.appendChild(summary);
  }
  if (section.results !== null && section.results.length > 0) {
    block.appendChild(trialsTable(section.results));
  }
  const omitted = omittedResultsNote(section);
  if (omitted) {
    addText(block, "trials-note", omitted);
  }
  return block;
}

async function loadTrialsBlock(entry: any, artifact: any): Promise<HTMLElement | null> {
  let manifest: unknown = null;
  let problem: string | null = null;
  try {
    const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store" });
    if (!response.ok) {
      throw new Error("HTTP " + response.status);
    }
    manifest = await response.json();
  } catch (err) {
    problem = (err as Error).message;
  }
  const section = problem === null ? trialsSection(manifest) : null;
  if (section === null && problem === null) {
    return null;
  }
  const trialName = typeof artifact.trial === "string" && artifact.trial !== "" ? artifact.trial : null;
  if (section === null) {
    const block = document.createElement("section");
    block.className = "trials";
    if (trialName) {
      addText(block, "trials-name", trialName);
    }
    addText(block, "evaluator-error", "Could not load the evidence manifest: " + problem);
    return block;
  }
  return renderTrialsBlock(section, trialName);
}

// The stored test-system status, as text. It is not a scenario verdict, so
// it does not use the PASS, FAIL, or INCONCLUSIVE badge.
function renderIntegrityTrials(rows: IntegrityTrialRow[]): HTMLElement {
  const block = document.createElement("section");
  block.className = "trials";
  const title = document.createElement("h3");
  title.className = "trials-status-heading";
  title.textContent = "Test-system status";
  block.appendChild(title);
  addText(block, "trials-note", "Stored on the evaluator result.");
  const labels = ["Trial", "Test-system status"];
  const table = document.createElement("table");
  table.className = "trials-table";
  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const label of labels) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    headRow.appendChild(cell);
  }
  head.appendChild(headRow);
  table.appendChild(head);
  const body = document.createElement("tbody");
  for (const row of rows) {
    const tr = document.createElement("tr");
    const fields = [
      { label: "Trial", value: row.id },
      { label: "Test-system status", value: row.testSystemStatus },
    ];
    for (const field of fields) {
      const cell = document.createElement("td");
      cell.dataset.label = field.label;
      cell.textContent = field.value === null ? "—" : field.value;
      tr.appendChild(cell);
    }
    body.appendChild(tr);
  }
  table.appendChild(body);
  block.appendChild(table);
  return block;
}

// A result that fails to load stays off this list. The evaluator card already
// reports that failure. A result with no integrity.trials list stays off too.
async function loadIntegrityTrials(entry: any, artifact: any): Promise<IntegrityTrialRow[] | null> {
  try {
    const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store" });
    if (!response.ok) {
      throw new Error("HTTP " + response.status);
    }
    return integrityTrials(await response.json());
  } catch {
    return null;
  }
}

async function renderTrials(entry: any, run: any): Promise<void> {
  const blocks: HTMLElement[] = [];
  for (const artifact of files.findArtifacts(run, { role: "evidence-manifest" })) {
    const block = await loadTrialsBlock(entry, artifact);
    if (block) {
      blocks.push(block);
    }
  }
  const integrity: HTMLElement[] = [];
  for (const artifact of files.findArtifacts(run, { role: "evaluator-result" })) {
    const rows = await loadIntegrityTrials(entry, artifact);
    if (rows !== null && rows.length > 0) {
      integrity.push(renderIntegrityTrials(rows));
    }
  }
  if (blocks.length === 0 && integrity.length === 0) {
    return;
  }
  const section = sectionCard("Trials");
  for (const block of blocks) {
    section.appendChild(block);
  }
  for (const block of integrity) {
    section.appendChild(block);
  }
  detailEl.appendChild(section);
}

// Observation files the open run stores. The link uses artifactUrl, the same
// relative URL as the Files list. A run with no observation stays without
// this section. There is no video player: a missing video is not invented.
function renderEvidence(entry: any, run: any): void {
  const rows = observationRows(files.findArtifacts(run, { role: "observation" }));
  if (rows.length === 0) {
    return;
  }
  const section = sectionCard("Evidence");
  const body = document.createElement("div");
  body.className = "evidence";
  for (const row of rows) {
    const table = document.createElement("table");
    table.className = "meta-table";
    const link = document.createElement("a");
    link.href = files.artifactUrl(entry, { path: row.path });
    link.textContent = row.path;
    addRow(table, "File", link);
    if (row.trial !== null) {
      addRow(table, "Trial", row.trial);
    }
    if (row.mediaType !== null) {
      addRow(table, "Media type", row.mediaType);
    }
    if (row.digest !== null) {
      addRow(table, "Digest", displayValue("Digest", row.digest));
    }
    body.appendChild(table);
  }
  section.appendChild(body);
  detailEl.appendChild(section);
}

// The saved run.json text, shown as stored. The page does not reformat it.
// A details element starts closed. Show opens the stored text; Hide closes it.
function renderStoredReport(manifestPath: string, stored: string): HTMLElement {
  const details = document.createElement("details");
  details.className = "card lossless";
  const summary = document.createElement("summary");
  summary.textContent = "Full lossless report";
  details.appendChild(summary);
  const path = document.createElement("p");
  path.className = "lossless-path";
  path.textContent = manifestPath;
  details.appendChild(path);
  const pre = document.createElement("pre");
  pre.className = "lossless-json";
  pre.textContent = stored;
  details.appendChild(pre);
  return details;
}

function shownOpeningTitle(run: unknown, entry: any): string {
  const title = openingTitle(run);
  if (title !== "") {
    return title;
  }
  if (typeof entry.id === "string" && entry.id !== "") {
    return entry.id;
  }
  if (typeof entry.trial === "string" && entry.trial !== "") {
    return entry.trial;
  }
  return "Run";
}

function openingTimeLine(value: unknown): HTMLParagraphElement {
  const line = document.createElement("p");
  const shown = openingTime(value);
  if (shown.missing || shown.shown === null) {
    line.className = "run-time is-missing";
    line.textContent = "Time not recorded";
    return line;
  }
  line.className = "run-time";
  appendStoredTime(line, shown.shown.text, shown.shown.datetime);
  return line;
}

async function renderRunDetail(entry: any, run: any, stored: string): Promise<void> {
  clear(detailEl);
  const opening = document.createElement("section");
  opening.className = "card opening";
  opening.setAttribute("aria-labelledby", "opening-title");
  const title = document.createElement("h2");
  title.id = "opening-title";
  title.className = "run-title";
  title.textContent = shownOpeningTitle(run, entry);
  opening.appendChild(title);
  opening.appendChild(openingTimeLine(run && run.started_at));
  detailEl.appendChild(opening);
  await renderEvaluators(entry, run, opening);
  if (!switchEl.hidden) {
    detailEl.appendChild(switchEl);
  }

  const summary = sectionCard("Summary");
  summary.appendChild(verdictBanner(run));
  const table = document.createElement("table");
  table.className = "meta-table";
  addRow(table, "Run ID", displayValue("Run ID", run.id));
  addRow(table, "Format", run.format);
  addRow(table, "Trial", run.trial && run.trial.name);
  addRow(table, "Verdict", badge(run.verdict));
  addRow(table, "Started At", run.started_at);
  summary.appendChild(table);
  detailEl.appendChild(summary);

  const provenance = sectionCard("Provenance");
  const provenanceTable = document.createElement("table");
  provenanceTable.className = "meta-table";
  for (const row of provenanceRows(run && run.provenance)) {
    addRow(provenanceTable, row.label, displayValue(row.label, row.value));
  }
  provenance.appendChild(provenanceTable);
  detailEl.appendChild(provenance);

  await renderTrials(entry, run);
  renderEvidence(entry, run);

  const filesCard = sectionCard("Files");
  const list = document.createElement("table");
  list.className = "meta-table";
  for (const artifact of files.findArtifacts(run)) {
    const scope = [artifact.evaluator, artifact.trial].filter(Boolean).join(" / ");
    addRow(list, artifact.role + (scope ? " (" + scope + ")" : ""), artifactLink(entry, artifact));
  }
  filesCard.appendChild(list);
  detailEl.appendChild(filesCard);
  const manifestPath = typeof entry.manifest === "string" ? entry.manifest : "";
  detailEl.appendChild(renderStoredReport(manifestPath, stored));
}

async function loadRun(entry: any, button: HTMLButtonElement): Promise<void> {
  for (const btn of listEl.querySelectorAll<HTMLButtonElement>(".run-button")) {
    btn.removeAttribute("aria-current");
  }
  button.setAttribute("aria-current", "true");
  const entryProblem = files.entryProblem(entry);
  if (entryProblem) {
    showDetailMessage("Cannot show run: " + entryProblem);
    return;
  }
  showDetailMessage("Loading " + entry.manifest + "…");
  try {
    const response = await fetch(files.manifestUrl(entry), { cache: "no-store" });
    if (!response.ok) {
      throw new Error("HTTP " + response.status);
    }
    const stored = await response.text();
    const run = JSON.parse(stored);
    const problem = files.formatProblem(await loadSchema(), run);
    if (problem) {
      throw new Error(problem);
    }
    await renderRunDetail(entry, run, stored);
  } catch (err) {
    showDetailMessage("Failed to load run: " + (err as Error).message);
  }
}

async function init(): Promise<void> {
  try {
    const response = await fetch("index.json", { cache: "no-store" });
    if (!response.ok) {
      throw new Error("HTTP " + response.status);
    }
    const index = await response.json();
    const runs = files.listEntries(index);
    if (runs.length === 0) {
      statusEl.hidden = false;
      statusEl.textContent = "No runs listed in index.json.";
      return;
    }
    statusEl.textContent = "";
    statusEl.hidden = true;
    switchEl.hidden = runs.length < 2;
    runs.forEach(function (entry: any, idx: number) {
      const li = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "run-button";
      button.appendChild(runButtonLabel(entry));
      button.appendChild(badge(entry.verdict));
      button.addEventListener("click", function () {
        void loadRun(entry, button);
      });
      li.appendChild(button);
      listEl.appendChild(li);
      if (idx === 0) {
        void loadRun(entry, button);
      }
    });
  } catch (err) {
    statusEl.hidden = false;
    statusEl.textContent = "Cannot load index.json: " + (err as Error).message;
  }
}

void init();
