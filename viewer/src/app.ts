// SPDX-License-Identifier: Apache-2.0
// Browser page for the static viewer. Loaded after run-files.js, which sets
// window.LivingProofRun. This file does not import that module, so the built
// app.js stays a separate script and the helpers stay the file Node tests load.
import { evaluatorCard, type EvaluatorCard, type EvaluatorFact, type EvaluatorInput } from "./cards";
import {
  findHealthJsonArtifact,
  HARDWARE_ONLY_UNKNOWN_NOTE,
  HOST_VITALS_SCOPE_NOTE,
  ROBOT_TRIAL_SUMMARY_NOTE,
  parseHealthData,
  type DynamicHealthAdapterSummary,
  type DynamicHealthItemRow,
  type DynamicHealthStatus,
  type DynamicHealthTrialView,
  type HealthCoverage,
  type HealthMetricRow,
  type HealthMetricStatus,
  type HealthPanelData,
} from "./health";
import { safeMarkIcon } from "./icon";
import {
  fileKind,
  fileLabel,
  numberRepeats,
  relativeTime,
  runDates,
  scenarioLabel,
  scenarioText,
  shortHex,
  uniqueFileLabels,
  type RunDate,
} from "./friendly";
import { observationRows } from "./evidence";
import { runDescription, type RunDescription, type StoredRef } from "./description";
import { reviewInstructions } from "./review-instructions";
import {
  HOW_TO_REVIEW_HEADING,
  NO_INSTRUCTIONS_TEXT,
  NO_SCENARIO_TEXT,
  NO_WORLD_TEXT,
  reviewChecklist,
  stripLeadingComments,
} from "./review-guide";
import {
  EXT_SCENARIO_DESCRIPTION,
  EXT_WORLD,
  ROLE_EVALUATOR_OUTPUT,
  ROLE_EVIDENCE_MANIFEST,
  ROLE_OBSERVATION,
  ROLE_REVIEW_INSTRUCTIONS,
} from "./roles";
import { provenanceRows } from "./provenance";
import {
  originalAutomatedVerdict,
  predecessorDigest,
  showsVerdictMark,
} from "./participation";
import type { BootResult, BootRunResult } from "./boot";
import type { RunFiles } from "./run-files";
import { countedFindings, openingTime, openingTitle } from "./opening";
import { originPieces, storedClockText, storedDayText, storedTimeText } from "./time";
import {
  compareHref,
  dayGroups,
  filterRuns,
  historyCap,
  historyCountText,
  historyRun,
  humanWorldTitle,
  markOrder,
  newestFirst,
  parseRoute,
  runCountText,
  runHref,
  singleRunEvaluator,
  scenarioCountText,
  shouldGroupByWorld,
  trialNameParts,
  trialNames,
  worldGroups,
  worldStorageKey,
  type HistoryRun,
  type TrialName,
  type VerdictCount,
} from "./history";
import {
  compareRow,
  compareSummary,
  durationText,
  repeatVariants,
  sortRows,
  trendPoints,
  type CompareRow,
  type SortDirection,
  type SortKey,
  type TrendPoint,
} from "./compare";
import { mountView, viewEntry, viewFiles } from "./views";
import {
  isEvaluatorImageOutput,
  isMarkdownOutputArtifact,
  isSafeLinkableArtifact,
  MAX_MARKDOWN_BYTES,
  parseMarkdown,
  resolveMarkdownImage,
  resolveMarkdownLink,
  type MdBlock,
  type MdInline,
} from "./markdown";
import { screencast } from "./screencast";
import { closestEarlier, deltaText, earlierTimeText, similarView } from "./similar";
import {
  goToCardInPlace,
  omittedResultsNote,
  RUN_DETAILS_HEADING,
  RUN_PAGE_ORDER,
  trialCard,
  trialsSection,
  trialsSummary,
  type RunPageCard,
  type TrialCard,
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
  const known = verdict !== null && verdict !== undefined && ["PASS", "FAIL", "INCONCLUSIVE", "NONE"].includes(verdict);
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

function copyIcon(): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const front = document.createElementNS(SVG_NS, "rect");
  front.setAttribute("x", "5.5");
  front.setAttribute("y", "5.5");
  front.setAttribute("width", "8");
  front.setAttribute("height", "8");
  front.setAttribute("rx", "1.6");
  const back = document.createElementNS(SVG_NS, "path");
  back.setAttribute("d", "M10.5 3.5v-.4a1.6 1.6 0 0 0-1.6-1.6H3.6A1.6 1.6 0 0 0 2 3.1v5.3a1.6 1.6 0 0 0 1.6 1.6h.4");
  for (const part of [front, back]) {
    part.setAttribute("fill", "none");
    part.setAttribute("stroke", "currentColor");
    part.setAttribute("stroke-width", "1.5");
    svg.appendChild(part);
  }
  return svg;
}

// A small copy button. The page shows a short form of a long value and this
// copies the full stored value. aria-live on the button text announces it.
function copyButton(value: string, what: string): HTMLButtonElement {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "copy-btn";
  button.setAttribute("aria-label", "Copy " + what);
  button.title = "Copy " + what;
  button.appendChild(copyIcon());
    '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><rect x="5.5" y="5.5" width="8" height="8" rx="1.6" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M10.5 3.5v-.4a1.6 1.6 0 0 0-1.6-1.6H3.6A1.6 1.6 0 0 0 2 3.1v5.3a1.6 1.6 0 0 0 1.6 1.6h.4" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>';
  button.addEventListener("click", async function () {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      const area = document.createElement("textarea");
      area.value = value;
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      document.body.removeChild(area);
    }
    button.classList.add("is-copied");
    button.title = "Copied";
    window.setTimeout(function () {
      button.classList.remove("is-copied");
      button.title = "Copy " + what;
    }, 1500);
  });
  return button;
}

// A long id or digest: the first characters in monospace, the whole value in
// the tooltip, the whole value behind the copy button.
function shortIdNode(value: string, what: string, n = 8): HTMLSpanElement {
  const wrap = document.createElement("span");
  wrap.className = "short-id";
  const text = document.createElement("span");
  text.className = "stored-id";
  text.textContent = shortHex(value, n);
  text.title = value;
  wrap.appendChild(text);
  wrap.appendChild(copyButton(value, what));
  return wrap;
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
const artifactJsonCache = new Map<string, Promise<unknown>>();
const runJsonCache = new Map<string, any>();

function enableWebFont(): void {
  const root = document.documentElement;
  if (root.classList.contains("lp-font")) {
    return;
  }
  const add = (): void => {
    root.classList.add("lp-font");
  };
  if (typeof requestAnimationFrame === "function") {
    requestAnimationFrame(function () {
      add();
    });
  } else {
    add();
  }
}

function fetchJsonCached(url: string): Promise<unknown> {
  let cached = artifactJsonCache.get(url);
  if (!cached) {
    cached = fetch(url, { cache: "no-store" })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("HTTP " + response.status);
        }
        return response.json();
      })
      .catch(function (err) {
        artifactJsonCache.delete(url);
        throw err;
      });
    artifactJsonCache.set(url, cached);
  }
  return cached;
}

function fetchRunText(url: string): Promise<string> {
  const win = window as unknown as {
    __lpRunUrl?: string;
    __lpRunText?: Promise<string>;
  };
  if (win.__lpRunText && win.__lpRunUrl === url) {
    const prefetched = win.__lpRunText;
    win.__lpRunText = undefined;
    win.__lpRunUrl = undefined;
    return prefetched;
  }
  return fetch(url, { cache: "no-store" }).then(function (response) {
    if (!response.ok) {
      throw new Error("HTTP " + response.status);
    }
    return response.text();
  });
}

function loadSchema(): Promise<any> {
  if (schemaPromise === null) {
    schemaPromise = fetch("run.schema.json", { cache: "no-store" })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("HTTP " + response.status);
        }
        return response.json();
      })
      .catch(function (err) {
        schemaPromise = null;
        throw err;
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

// A slow panel's place on the page: a frame of about its final size with a
// spinner and a status line, so the page does not jump when the panel arrives.
// aria-busy marks the region until it fills. The CSS waits a moment before
// showing the spinner, so a quick load does not flash it.
function loadingSlot(text: string, className: string, card = true): HTMLElement {
  const slot = document.createElement("div");
  slot.className = (card ? "card " : "") + "loading-slot " + className;
  slot.setAttribute("aria-busy", "true");
  const inner = document.createElement("div");
  inner.className = "loading-inner";
  const spinner = document.createElement("span");
  spinner.className = "spinner";
  spinner.setAttribute("aria-hidden", "true");
  const note = document.createElement("p");
  note.className = "loading-note";
  note.setAttribute("role", "status");
  note.textContent = text;
  inner.appendChild(spinner);
  inner.appendChild(note);
  slot.appendChild(inner);
  return slot;
}

// Swaps a placeholder for what it was holding a place for (or for nothing).
// On a failed load, replaces the spinner with a short message instead of
// leaving the indicator spinning forever.
async function fillSlot(
  slot: HTMLElement,
  load: () => Promise<HTMLElement[]>,
  errorPrefix = "Could not load section",
): Promise<void> {
  try {
    const nodes = await load();
    slot.replaceWith(...nodes);
  } catch (err) {
    const msg = (err as Error)?.message || "Unexpected error";
    const note = document.createElement("p");
    note.className = "evaluator-error";
    note.textContent = errorPrefix + ": " + msg;
    if (slot.classList.contains("card")) {
      const wrap = document.createElement("section");
      wrap.className = "card";
      wrap.appendChild(note);
      slot.replaceWith(wrap);
    } else {
      slot.replaceWith(note);
    }
  }
}

// Opens the Files card on the run page, if there is one, and returns it.
function openFiles(): HTMLDetailsElement | null {
  const card = document.getElementById("evidence");
  if (card instanceof HTMLDetailsElement) {
    card.open = true;
    return card;
  }
  return null;
}

// A link to #evidence (or a page opened at it) opens Files and moves there.
function revealFiles(): boolean {
  const card = openFiles();
  if (card === null) {
    return false;
  }
  card.scrollIntoView({ block: "start" });
  const summary = card.querySelector("summary");
  if (summary !== null) {
    summary.focus({ preventScroll: true });
  }
  return true;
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

function renderFactGroup(
  heading: string,
  rows: EvaluatorFact[],
  article: HTMLElement,
  stateLabelOverride: string | null = null,
): void {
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
    state.textContent = stateLabelOverride ?? factStateLabel(fact.state);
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

// Each saved file's label in words, unique within the run. The Files list,
// Provenance and the evaluator Evidence lists all use the same label for the
// same file, so a reader can match them up.
const runLabelCache = new WeakMap<object, Map<string, string>>();

function runFileLabels(run: any): Map<string, string> {
  const known = run && typeof run === "object" ? runLabelCache.get(run) : undefined;
  if (known !== undefined) {
    return known;
  }
  const artifacts = files.findArtifacts(run);
  const labels = uniqueFileLabels(
    artifacts.map((artifact: any) => ({
      role: artifact.role || null,
      evaluator: files.artifactEvaluator(artifact),
      path: artifact.path,
    })),
  );
  const map = new Map<string, string>();
  artifacts.forEach((artifact: any, index: number) => map.set(artifact.path, labels[index]));
  if (run && typeof run === "object") {
    runLabelCache.set(run, map);
  }
  return map;
}

function artifactLabel(run: any, artifact: any): string {
  return runFileLabels(run).get(artifact.path) ?? fileLabel(artifact.role || null, files.artifactEvaluator(artifact));
}

// The run's stored trial name, or null.
function runTrialName(run: any): string | null {
  return run && run.trial && typeof run.trial.name === "string" && run.trial.name !== "" ? run.trial.name : null;
}

// What the evaluator read, as it names it. A file the run lists with the same
// digest links to the run's own copy. Anything else stays as plain stored text.
function renderEvaluatorEvidence(
  inputs: EvaluatorInput[],
  open: (input: EvaluatorInput) => HTMLAnchorElement | null,
  article: HTMLElement,
  name: (input: EvaluatorInput) => string | null = () => null,
): void {
  if (inputs.length === 0) {
    return;
  }
  const section = document.createElement("section");
  section.className = "evaluator-evidence";
  const heading = document.createElement("h4");
  heading.textContent = "Evidence";
  section.appendChild(heading);
  const list = document.createElement("ul");
  list.className = "evidence-list";
  // A file the run lists keeps its run label; any other input is named by its
  // role, numbered when two share one.
  const labels = numberRepeats(
    inputs.map((input) => name(input) ?? fileLabel(input.role, null)),
  );
  inputs.forEach(function (input, index) {
    const item = document.createElement("li");
    const link = open(input);
    const label = labels[index];
    const tip = input.sha256 === null ? input.uri : input.uri + "\nSHA-256 " + input.sha256;
    if (link !== null) {
      link.title = tip;
      link.textContent = label;
      item.appendChild(link);
    } else {
      const plain = document.createElement("span");
      plain.textContent = label;
      plain.title = tip;
      item.appendChild(plain);
    }
    const kind = fileKind(null, input.uri);
    if (kind !== null) {
      const chip = document.createElement("span");
      chip.className = "type-chip";
      chip.textContent = kind;
      item.appendChild(chip);
    }
    list.appendChild(item);
  });
  section.appendChild(list);
  article.appendChild(section);
}

// A quiet label for an entry stored as advisory: recorded, never counted in
// the run verdict. It is text, not a verdict colour.
function advisoryTag(): HTMLSpanElement {
  const tag = document.createElement("span");
  tag.className = "advisory-tag";
  tag.textContent = "Advisory";
  return tag;
}

// The original automated verdict of a graded review revision, beside the
// revision's own stored verdict. The words are the stored value only.
function automatedVerdictNote(run: any): HTMLElement | null {
  const automated = originalAutomatedVerdict(run);
  if (automated === null) {
    return null;
  }
  const note = document.createElement("p");
  note.className = "automated-verdict";
  note.appendChild(document.createTextNode("Automated verdict: "));
  note.appendChild(badge(automated));
  return note;
}

function healthStatusIcon(status: HealthMetricStatus): string {
  if (status === "below_threshold") {
    return "↓";
  }
  if (status === "above_threshold") {
    return "↑";
  }
  if (status === "not_recorded") {
    return "—";
  }
  return "•";
}

function renderHealthGroup(
  heading: string,
  rows: readonly HealthMetricRow[],
  scopeNote: string | null,
  parent: HTMLElement,
): void {
  if (rows.length === 0) {
    return;
  }
  const group = document.createElement("div");
  group.className = "health-group";
  const h = document.createElement("h4");
  h.className = "health-group-heading";
  h.textContent = heading;
  group.appendChild(h);
  if (scopeNote !== null) {
    const note = document.createElement("p");
    note.className = "health-scope-note";
    note.textContent = scopeNote;
    group.appendChild(note);
  }
  const table = document.createElement("table");
  table.className = "health-table";
  const thead = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const col of ["Metric", "Value", "At", "Reference", "Status"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = col;
    headRow.appendChild(th);
  }
  thead.appendChild(headRow);
  table.appendChild(thead);
  const tbody = document.createElement("tbody");
  for (const row of rows) {
    const tr = document.createElement("tr");
    tr.className = "health-row health-row-" + row.status;

    const metricTd = document.createElement("td");
    metricTd.className = "health-col-metric";
    metricTd.dataset.label = "Metric";
    metricTd.textContent = row.label;
    tr.appendChild(metricTd);

    const valueTd = document.createElement("td");
    valueTd.className = "health-col-value";
    valueTd.dataset.label = "Value";
    valueTd.textContent = row.valueText;
    tr.appendChild(valueTd);

    const atTd = document.createElement("td");
    atTd.className = "health-col-at";
    atTd.dataset.label = "At";
    atTd.dataset.hasAt = row.atText !== "—" ? "true" : "false";
    atTd.textContent = row.atText;
    tr.appendChild(atTd);

    const refTd = document.createElement("td");
    refTd.className = "health-col-ref";
    refTd.dataset.label = "Reference";
    refTd.dataset.hasRef = row.referenceText !== "—" ? "true" : "false";
    refTd.textContent = row.referenceText;
    tr.appendChild(refTd);

    const statusTd = document.createElement("td");
    statusTd.className = "health-col-status";
    statusTd.dataset.label = "Status";
    const pill = document.createElement("span");
    pill.className = "health-status health-status-" + row.status;
    const icon = document.createElement("span");
    icon.className = "health-status-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = healthStatusIcon(row.status);
    const label = document.createElement("span");
    label.textContent = row.statusLabel;
    pill.appendChild(icon);
    pill.appendChild(label);
    statusTd.appendChild(pill);
    tr.appendChild(statusTd);

    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  group.appendChild(table);
  parent.appendChild(group);
}

function dynamicStatusIcon(status: DynamicHealthStatus): string {
  if (status === "nominal") {
    return "✓";
  }
  if (status === "attention") {
    return "▲";
  }
  if (status === "stale") {
    return "◷";
  }
  if (status === "partial") {
    return "◐";
  }
  if (status === "unknown") {
    return "?";
  }
  return "—";
}

function coverageIcon(coverage: HealthCoverage): string {
  if (coverage === "covered") {
    return "✓";
  }
  if (coverage === "partial") {
    return "◐";
  }
  return "—";
}

function makeCoverageBadge(text: string, coverage: HealthCoverage): HTMLSpanElement {
  const badge = document.createElement("span");
  badge.className = "health-coverage-badge health-coverage-" + coverage;
  const icon = document.createElement("span");
  icon.className = "health-status-icon";
  icon.setAttribute("aria-hidden", "true");
  icon.textContent = coverageIcon(coverage);
  const label = document.createElement("span");
  label.textContent = text;
  badge.appendChild(icon);
  badge.appendChild(label);
  return badge;
}

function renderDynamicOverview(dyn: DynamicHealthTrialView, parent: HTMLElement): void {
  const overview = document.createElement("div");
  overview.className = "health-overview";

  if (dyn.behaviorContext.length > 0) {
    const strip = document.createElement("div");
    strip.className = "health-context-strip";
    strip.setAttribute("aria-label", "Scenario context");
    for (const chip of dyn.behaviorContext) {
      const el = document.createElement("span");
      el.className = "health-context-chip";
      const lbl = document.createElement("span");
      lbl.className = "health-source-label";
      lbl.textContent = chip.label + ":";
      const val = document.createElement("span");
      val.textContent = chip.value;
      el.appendChild(lbl);
      el.appendChild(document.createTextNode(" "));
      el.appendChild(val);
      strip.appendChild(el);
    }
    overview.appendChild(strip);
  }

  const bar = document.createElement("div");
  bar.className = "health-coverage-bar";
  bar.setAttribute("aria-label", "Health coverage and status summary");

  if (dyn.robotAdapter !== null) {
    const name = dyn.robotAdapter.adapter
      ? "Robot (" + dyn.robotAdapter.adapter + ")"
      : "Robot adapter";
    bar.appendChild(
      makeCoverageBadge(name + ": " + dyn.robotAdapter.coverageLabel, dyn.robotAdapter.coverage),
    );
  }
  if (dyn.hostAdapter !== null) {
    const samplesText =
      dyn.hostAdapter.sampleCount !== null && dyn.hostAdapter.sampleCount > 0
        ? " · " + dyn.hostAdapter.sampleCount + " samples"
        : "";
    bar.appendChild(
      makeCoverageBadge(
        "Host vitals: " + dyn.hostAdapter.coverageLabel + samplesText,
        dyn.hostAdapter.coverage,
      ),
    );
  }

  if (dyn.statusCounts.length > 0) {
    const countsWrap = document.createElement("div");
    countsWrap.className = "health-status-counts";
    for (const sc of dyn.statusCounts) {
      const pill = document.createElement("span");
      pill.className = "health-status health-status-dyn-" + sc.status;
      const icon = document.createElement("span");
      icon.className = "health-status-icon";
      icon.setAttribute("aria-hidden", "true");
      icon.textContent = dynamicStatusIcon(sc.status);
      const txt = document.createElement("span");
      txt.textContent = sc.count + " " + sc.label.toLowerCase();
      pill.appendChild(icon);
      pill.appendChild(txt);
      countsWrap.appendChild(pill);
    }
    bar.appendChild(countsWrap);
  }

  if (bar.childElementCount > 0) {
    overview.appendChild(bar);
  }
  if (overview.childElementCount > 0) {
    parent.appendChild(overview);
  }
}

function renderDynamicGroup(
  heading: string,
  items: readonly DynamicHealthItemRow[],
  adapter: DynamicHealthAdapterSummary | null,
  scopeNote: string | readonly string[] | null,
  extraClass: string | null,
  parent: HTMLElement,
): void {
  if (items.length === 0 && adapter === null) {
    return;
  }
  const group = document.createElement("div");
  group.className = extraClass ? "health-group " + extraClass : "health-group";

  const headRow = document.createElement("div");
  headRow.className = "health-group-head";
  const h = document.createElement("h4");
  h.className = "health-group-heading";
  h.textContent = heading;
  headRow.appendChild(h);
  if (adapter !== null) {
    const label = adapter.adapter
      ? adapter.adapter + " · " + adapter.coverageLabel
      : adapter.coverageLabel;
    headRow.appendChild(makeCoverageBadge(label, adapter.coverage));
  }
  group.appendChild(headRow);

  const scopeNotes = scopeNote === null ? [] : typeof scopeNote === "string" ? [scopeNote] : scopeNote;
  for (const text of scopeNotes) {
    const note = document.createElement("p");
    note.className = "health-scope-note";
    note.textContent = text;
    group.appendChild(note);
  }

  if (items.length === 0) {
    const callout = document.createElement("div");
    callout.className = "health-callout";
    const icon = document.createElement("span");
    icon.className = "health-callout-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = "—";
    const text = document.createElement("span");
    text.textContent =
      (adapter && adapter.reason) ||
      "No health items reported for this group (not checked; not a sign of good or bad health).";
    callout.appendChild(icon);
    callout.appendChild(text);
    group.appendChild(callout);
    parent.appendChild(group);
    return;
  }

  // Deduplicate identical reason strings when every row shares the exact same non-nominal reason.
  const distinctReasons = new Set(
    items
      .filter((r) => r.status !== "nominal" && r.reason !== null)
      .map((r) => r.reason as string),
  );
  const sharedReason =
    distinctReasons.size === 1 && items.length > 1 && items.every((r) => r.status !== "nominal" && r.reason !== null)
      ? Array.from(distinctReasons)[0]
      : null;

  if (sharedReason !== null) {
    const shared = document.createElement("p");
    shared.className = "health-scope-note health-scope-reason";
    shared.textContent = sharedReason;
    group.appendChild(shared);
  }

  const showThresholds = items.some((r) => r.thresholdText !== "—");
  const table = document.createElement("table");
  table.className = showThresholds
    ? "health-table health-table-dynamic"
    : "health-table health-table-dynamic health-table-no-threshold";
  const thead = document.createElement("thead");
  const trHead = document.createElement("tr");
  const cols = showThresholds
    ? ["Item", "Value", "Freshness", "Threshold", "Status"]
    : ["Item", "Value", "Freshness", "Status"];
  for (const col of cols) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = col;
    trHead.appendChild(th);
  }
  thead.appendChild(trHead);
  table.appendChild(thead);

  const tbody = document.createElement("tbody");
  for (const row of items) {
    const tr = document.createElement("tr");
    tr.className = "health-row health-row-dyn-" + row.status;

    const itemTd = document.createElement("td");
    itemTd.className = "health-col-metric";
    itemTd.dataset.label = "Item";
    const mainLine = document.createElement("div");
    mainLine.className = "health-item-main";
    const nameSpan = document.createElement("span");
    nameSpan.className = "health-item-label";
    nameSpan.textContent = row.label;
    if (row.description !== null) {
      nameSpan.title = row.description;
    }
    mainLine.appendChild(nameSpan);
    if (row.realRobotOnly) {
      const hw = document.createElement("span");
      hw.className = "health-tag-hw";
      hw.textContent = "Hardware only";
      mainLine.appendChild(hw);
    }
    itemTd.appendChild(mainLine);
    if (row.reason !== null && row.status !== "nominal" && row.reason !== sharedReason) {
      const reasonEl = document.createElement("div");
      reasonEl.className = "health-item-reason";
      reasonEl.textContent = row.reason;
      itemTd.appendChild(reasonEl);
    }
    tr.appendChild(itemTd);

    const valueTd = document.createElement("td");
    valueTd.className = "health-col-value";
    valueTd.dataset.label = "Value";
    if (row.valueParts !== null && row.valueParts.length > 0) {
      valueTd.classList.add("health-col-value-parts");
      const list = document.createElement("ul");
      list.className = "health-value-parts";
      list.setAttribute("aria-label", row.valueText);
      for (const part of row.valueParts) {
        const li = document.createElement("li");
        li.className =
          part.tone === "secondary" ? "health-value-part is-secondary" : "health-value-part";
        li.textContent = part.text;
        list.appendChild(li);
      }
      valueTd.appendChild(list);
    } else {
      valueTd.textContent = row.valueText;
    }
    tr.appendChild(valueTd);

    const freshTd = document.createElement("td");
    freshTd.className = "health-col-at health-col-freshness";
    freshTd.dataset.label = "Freshness";
    freshTd.dataset.hasFreshness = row.freshnessText !== "—" ? "true" : "false";
    freshTd.textContent = row.freshnessText;
    tr.appendChild(freshTd);

    if (showThresholds) {
      const threshTd = document.createElement("td");
      threshTd.className = "health-col-ref";
      threshTd.dataset.label = "Threshold";
      threshTd.dataset.hasRef = row.thresholdText !== "—" ? "true" : "false";
      threshTd.textContent = row.thresholdText;
      tr.appendChild(threshTd);
    }

    const statusTd = document.createElement("td");
    statusTd.className = "health-col-status";
    statusTd.dataset.label = "Status";
    const pill = document.createElement("span");
    pill.className = "health-status health-status-dyn-" + row.status;
    const icon = document.createElement("span");
    icon.className = "health-status-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = dynamicStatusIcon(row.status);
    const label = document.createElement("span");
    label.textContent = row.statusLabel;
    pill.appendChild(icon);
    pill.appendChild(label);
    statusTd.appendChild(pill);
    tr.appendChild(statusTd);

    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  group.appendChild(table);
  parent.appendChild(group);
}

function renderHealthPanel(data: HealthPanelData, article: HTMLElement): void {
  const section = document.createElement("section");
  section.className = "health-panel";
  section.setAttribute("aria-label", "Health observations");
  const multiTrial = data.trials.length > 1;
  for (const trial of data.trials) {
    const block = document.createElement("div");
    block.className = "health-trial";
    if (multiTrial && trial.name !== null) {
      const heading = document.createElement("h4");
      heading.className = "health-trial-heading";
      heading.textContent = trial.name;
      block.appendChild(heading);
    }

    if (trial.dynamic !== null) {
      const dyn = trial.dynamic;
      renderDynamicOverview(dyn, block);

      const hasHwOnlyUnknown = dyn.robotItems.some(
        (item) =>
          item.realRobotOnly && (item.status === "unknown" || item.status === "not_checked"),
      );
      renderDynamicGroup(
        "Robot health",
        dyn.robotItems,
        dyn.robotAdapter,
        hasHwOnlyUnknown
          ? [ROBOT_TRIAL_SUMMARY_NOTE, HARDWARE_ONLY_UNKNOWN_NOTE]
          : ROBOT_TRIAL_SUMMARY_NOTE,
        "health-group-robot",
        block,
      );

      if (dyn.otherItems.length > 0) {
        renderDynamicGroup("Other health items", dyn.otherItems, null, null, null, block);
      }

      renderDynamicGroup(
        "Host & runtime vitals",
        dyn.hostItems,
        dyn.hostAdapter,
        HOST_VITALS_SCOPE_NOTE,
        "health-group-host",
        block,
      );

      if (trial.simulatorRows.length > 0) {
        const simChip = trial.sources.find((c) => c.label === "Data");
        const simNote = simChip ? "Source: " + simChip.detail : null;
        renderHealthGroup("Simulator observations", trial.simulatorRows, simNote, block);
      }

      if (
        dyn.robotItems.length === 0 &&
        trial.robotRows.some((row) => row.status !== "not_recorded")
      ) {
        renderHealthGroup("Robot telemetry", trial.robotRows, trial.robotScopeNote, block);
      }
    } else {
      if (trial.sources.length > 0) {
        const chips = document.createElement("div");
        chips.className = "health-sources";
        for (const chip of trial.sources) {
          const el = document.createElement("span");
          el.className = chip.muted ? "health-source-chip is-muted" : "health-source-chip";
          const lbl = document.createElement("span");
          lbl.className = "health-source-label";
          lbl.textContent = chip.label + ":";
          const det = document.createElement("span");
          det.className = "health-source-detail";
          det.textContent = chip.detail;
          el.appendChild(lbl);
          el.appendChild(document.createTextNode(" "));
          el.appendChild(det);
          chips.appendChild(el);
        }
        block.appendChild(chips);
      }
      renderHealthGroup("Simulator observations", trial.simulatorRows, null, block);
      renderHealthGroup("Robot telemetry", trial.robotRows, trial.robotScopeNote, block);
    }

    section.appendChild(block);
  }
  article.appendChild(section);
}

function renderCard(
  card: EvaluatorCard,
  container: HTMLElement,
  open: (input: EvaluatorInput) => HTMLAnchorElement | null = () => null,
  name: (input: EvaluatorInput) => string | null = () => null,
  healthData: HealthPanelData | null = null,
): void {
  const article = document.createElement("article");
  article.className = "evaluator-card";
  const head = document.createElement("header");
  head.className = "evaluator-card-head";
  const titles = document.createElement("div");
  titles.className = "evaluator-titles";
  const title = document.createElement("h3");
  title.textContent = card.title;
  titles.appendChild(title);
  if (card.version !== null && card.version !== "") {
    const version = document.createElement("p");
    version.className = "evaluator-id";
    version.textContent = "Version " + card.version;
    if (card.id !== null && card.id !== "") {
      version.title = card.id;
    }
    titles.appendChild(version);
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
  // An instructional entry, or one with no stored verdict, shows no badge.
  if (showsVerdictMark(card.verdict, card.participation)) {
    head.appendChild(badge(card.verdict));
  }
  if (card.participation === "advisory") {
    head.appendChild(advisoryTag());
  }
  article.appendChild(head);
  // The evaluator's own one-line text, in full. When it is the first finding,
  // the findings list below already shows it.
  if (card.line !== null && (card.findings.length === 0 || card.line !== card.findings[0].text)) {
    addText(article, "es-summary", card.line);
  }
  if (card.advisoryDetails !== null) {
    addText(article, "advisory-details", card.advisoryDetails);
  }
  if (healthData !== null) {
    renderHealthPanel(healthData, article);
  }
  if (card.purpose) {
    addText(article, "evaluator-purpose", card.purpose);
  }
  renderFactGroup("Checks", card.checks, article);
  renderFactGroup(
    card.participation === "advisory" ? "Not recorded" : "Not checked",
    card.notChecked,
    article,
    card.participation === "advisory" ? "Not recorded" : null,
  );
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
  renderEvaluatorEvidence(card.inputs, open, article, name);
  container.appendChild(article);
}

const SVG_NS = "http://www.w3.org/2000/svg";

function verdictPipClass(verdict: string | null): string {
  if (verdict === "PASS" || verdict === "FAIL" || verdict === "INCONCLUSIVE" || verdict === "NONE") {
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

// The mark is a <summary>: one compact mark per evaluator, the stored icon, a
// pip for the stored verdict, the title, and the evaluator's own one-line text
// (clamped to two lines; the panel has it in full).
function evaluatorMark(card: EvaluatorCard, index: number, panelId: string): HTMLElement {
  const mark = document.createElement("summary");
  mark.className = "eval-mark";
  mark.id = "evaluator-tab-" + String(index);
  mark.setAttribute("role", "tab");
  mark.setAttribute("aria-controls", panelId);
  mark.setAttribute("aria-selected", "false");
  mark.tabIndex = index === 0 ? 0 : -1;
  const showsMark = showsVerdictMark(card.verdict, card.participation);
  const advisory = card.participation === "advisory";
  const verdict = card.verdict || "UNKNOWN";
  mark.setAttribute(
    "aria-label",
    card.title + (showsMark ? ", " + verdict : "") + (advisory ? ", Advisory" : ""),
  );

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
  if (showsMark) {
    const pip = document.createElement("span");
    pip.className = "eval-pip " + verdictPipClass(card.verdict);
    pip.appendChild(pipGlyph(card.verdict));
    face.appendChild(pip);
  }
  mark.appendChild(face);

  const name = document.createElement("span");
  name.className = "eval-name";
  name.textContent = card.title;
  mark.appendChild(name);
  if (advisory) {
    const tag = advisoryTag();
    tag.setAttribute("aria-hidden", "true");
    mark.appendChild(tag);
  }
  if (card.line !== null) {
    const line = document.createElement("span");
    line.className = "eval-line";
    line.setAttribute("aria-hidden", "true");
    line.textContent = card.line;
    mark.appendChild(line);
  }
  return mark;
}

// The frame around one evaluator panel does not know what fills it. This is
// the one function that fills a panel body from the stored result, and it
// returns the little the mark needs: title, verdict, icon and one line. When
// the evaluator ships a view (see views.ts), the body is that view in a
// sandboxed frame, with the generic display of the stored fields kept below it
// as a closed "All stored fields" section. Otherwise the body is the generic
// display.
function outputFileName(path: string): string {
  const parts = path.split("/");
  return parts[parts.length - 1] || path;
}

function originalFileLink(entry: any, artifact: any): HTMLAnchorElement {
  const link = document.createElement("a");
  link.className = "evaluator-output-link";
  link.href = files.artifactUrl(entry, artifact);
  link.title = artifact.path;
  link.textContent = "Original file: " + outputFileName(artifact.path);
  return link;
}

function tryOriginalFileLink(entry: any, artifact: any): HTMLAnchorElement | null {
  try {
    return originalFileLink(entry, artifact);
  } catch {
    return null;
  }
}

const MARKDOWN_FETCH_TIMEOUT_MS = 15000;
const OVERSIZED_MARKDOWN_NOTE =
  "This Markdown file exceeds the inline display limit (256 KiB). Open the original file to read it.";
const OVERSIZED_MARKDOWN_NOTE_NO_LINK =
  "This Markdown file exceeds the inline display limit (256 KiB).";

async function readBoundedText(response: Response, maxBytes: number): Promise<string | null> {
  const contentLength = response.headers.get("content-length");
  if (contentLength !== null) {
    const parsedLength = Number.parseInt(contentLength, 10);
    if (Number.isFinite(parsedLength) && parsedLength > maxBytes) {
      void response.body?.cancel();
      return null;
    }
  }
  if (!response.body) {
    const text = await response.text();
    if (new TextEncoder().encode(text).length > maxBytes) {
      return null;
    }
    return text;
  }
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      total += value.byteLength;
      if (total > maxBytes) {
        void reader.cancel();
        return null;
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const merged = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new TextDecoder().decode(merged);
}

function appendMarkdownImage(
  parent: HTMLElement,
  node: Extract<MdInline, { type: "image" }>,
  basePath: string,
  entry: any,
  ownOutputs: ReadonlyMap<string, any>,
  renderedImagePaths: Set<string>,
  inlineInText = false,
  inLink = false,
): void {
  const artifact = resolveMarkdownImage(basePath, node.src, ownOutputs);
  if (artifact === null) {
    const omitted = document.createElement("span");
    omitted.className = "md-image-omitted";
    omitted.textContent = node.alt ? "[Image omitted: " + node.alt + "]" : "[Image omitted]";
    parent.appendChild(omitted);
    return;
  }
  renderedImagePaths.add(artifact.path);
  const figure = document.createElement(inlineInText ? "span" : "figure");
  figure.className = inlineInText ? "evaluator-output evaluator-output-inline" : "evaluator-output";
  const img = document.createElement("img");
  img.className =
    artifact.media_type === "image/svg+xml" ||
    (typeof artifact.path === "string" && artifact.path.toLowerCase().endsWith(".svg"))
      ? "evaluator-output-image evaluator-output-image-svg"
      : "evaluator-output-image";
  img.src = files.artifactUrl(entry, artifact);
  const title = typeof artifact.title === "string" ? artifact.title : "";
  img.alt = node.alt || title || outputFileName(artifact.path);
  if (node.title !== null && node.title !== "") {
    img.title = node.title;
  }
  figure.appendChild(img);
  const link = !inLink && isSafeLinkableArtifact(artifact) ? tryOriginalFileLink(entry, artifact) : null;
  const canLink = link !== null;
  if (node.alt !== "" || canLink) {
    const caption = document.createElement(inlineInText ? "span" : "figcaption");
    caption.className = "evaluator-output-description";
    if (node.alt !== "" && canLink) {
      caption.appendChild(document.createTextNode(node.alt + " · "));
    } else if (node.alt !== "") {
      caption.textContent = node.alt;
    }
    if (link !== null) {
      caption.appendChild(link);
    }
    figure.appendChild(caption);
  }
  parent.appendChild(figure);
}

function appendMarkdownInlines(
  parent: HTMLElement,
  inlines: readonly MdInline[],
  basePath: string,
  entry: any,
  ownOutputs: ReadonlyMap<string, any>,
  renderedImagePaths: Set<string>,
  inLink = false,
): void {
  for (const node of inlines) {
    if (node.type === "text") {
      parent.appendChild(document.createTextNode(node.text));
    } else if (node.type === "code") {
      const code = document.createElement("code");
      code.textContent = node.text;
      parent.appendChild(code);
    } else if (node.type === "br") {
      parent.appendChild(document.createElement("br"));
    } else if (node.type === "em" || node.type === "strong" || node.type === "del") {
      const el = document.createElement(node.type);
      appendMarkdownInlines(
        el,
        node.children,
        basePath,
        entry,
        ownOutputs,
        renderedImagePaths,
        inLink,
      );
      parent.appendChild(el);
    } else if (node.type === "link") {
      const resolved = resolveMarkdownLink(basePath, node.href, ownOutputs);
      if (resolved === null) {
        appendMarkdownInlines(
          parent,
          node.children,
          basePath,
          entry,
          ownOutputs,
          renderedImagePaths,
          inLink,
        );
        continue;
      }
      const link = document.createElement("a");
      link.className = "evaluator-output-link";
      if (resolved.kind === "external") {
        link.href = resolved.href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
      } else {
        link.href = files.artifactUrl(entry, resolved.artifact);
        link.title = resolved.artifact.path;
      }
      if (node.title !== null && node.title !== "") {
        link.title = node.title;
      }
      appendMarkdownInlines(link, node.children, basePath, entry, ownOutputs, renderedImagePaths, true);
      parent.appendChild(link);
    } else if (node.type === "image") {
      appendMarkdownImage(parent, node, basePath, entry, ownOutputs, renderedImagePaths, true, inLink);
    }
  }
}

function appendMarkdownBlocks(
  container: HTMLElement,
  blocks: readonly MdBlock[],
  basePath: string,
  entry: any,
  ownOutputs: ReadonlyMap<string, any>,
  renderedImagePaths: Set<string>,
): void {
  for (const block of blocks) {
    if (block.type === "heading") {
      // Evaluator panels sit under h3 (evaluator) and h4 (file heading).
      const tag = block.depth === 1 ? "h5" : "h6";
      const heading = document.createElement(tag);
      heading.className = "md-h" + String(block.depth);
      appendMarkdownInlines(heading, block.children, basePath, entry, ownOutputs, renderedImagePaths);
      container.appendChild(heading);
    } else if (block.type === "paragraph") {
      const onlyImages =
        block.children.length > 0 &&
        block.children.every(
          (child) => child.type === "image" || (child.type === "text" && child.text.trim() === ""),
        );
      if (onlyImages) {
        for (const child of block.children) {
          if (child.type === "image") {
            appendMarkdownImage(container, child, basePath, entry, ownOutputs, renderedImagePaths);
          }
        }
        continue;
      }
      const p = document.createElement("p");
      appendMarkdownInlines(p, block.children, basePath, entry, ownOutputs, renderedImagePaths);
      container.appendChild(p);
    } else if (block.type === "code") {
      const pre = document.createElement("pre");
      const code = document.createElement("code");
      code.textContent = block.text;
      pre.appendChild(code);
      container.appendChild(pre);
    } else if (block.type === "hr") {
      container.appendChild(document.createElement("hr"));
    } else if (block.type === "blockquote") {
      const quote = document.createElement("blockquote");
      appendMarkdownBlocks(quote, block.blocks, basePath, entry, ownOutputs, renderedImagePaths);
      container.appendChild(quote);
    } else if (block.type === "list") {
      let list: HTMLOListElement | HTMLUListElement;
      if (block.ordered) {
        const ol = document.createElement("ol");
        if (block.start !== 1) {
          ol.start = block.start;
        }
        list = ol;
      } else {
        list = document.createElement("ul");
      }
      for (const itemBlocks of block.items) {
        const li = document.createElement("li");
        appendMarkdownBlocks(li, itemBlocks, basePath, entry, ownOutputs, renderedImagePaths);
        list.appendChild(li);
      }
      container.appendChild(list);
    } else if (block.type === "table") {
      const wrap = document.createElement("div");
      wrap.className = "md-table-wrap";
      const table = document.createElement("table");
      const thead = document.createElement("thead");
      const headRow = document.createElement("tr");
      block.header.forEach((cell, index) => {
        const th = document.createElement("th");
        th.scope = "col";
        const align = block.align[index];
        if (align !== null) {
          th.className = "md-align-" + align;
        }
        appendMarkdownInlines(th, cell, basePath, entry, ownOutputs, renderedImagePaths);
        headRow.appendChild(th);
      });
      thead.appendChild(headRow);
      table.appendChild(thead);
      if (block.rows.length > 0) {
        const tbody = document.createElement("tbody");
        for (const row of block.rows) {
          const tr = document.createElement("tr");
          row.forEach((cell, index) => {
            const td = document.createElement("td");
            const align = block.align[index];
            if (align !== null) {
              td.className = "md-align-" + align;
            }
            appendMarkdownInlines(td, cell, basePath, entry, ownOutputs, renderedImagePaths);
            tr.appendChild(td);
          });
          tbody.appendChild(tr);
        }
        table.appendChild(tbody);
      }
      wrap.appendChild(table);
      container.appendChild(wrap);
    }
  }
}

async function renderEvaluatorMarkdown(
  run: any,
  entry: any,
  evaluatorId: unknown,
  container: HTMLElement,
): Promise<Set<string>> {
  const renderedImagePaths = new Set<string>();
  if (typeof evaluatorId !== "string" || evaluatorId === "" || evaluatorId === "verifier") {
    return renderedImagePaths;
  }
  const ownOutputs = new Map<string, any>();
  const markdowns: any[] = [];
  for (const artifact of files.findArtifacts(run, { role: ROLE_EVALUATOR_OUTPUT })) {
    if (artifact.producer !== evaluatorId || typeof artifact.path !== "string") {
      continue;
    }
    ownOutputs.set(artifact.path, artifact);
    if (isMarkdownOutputArtifact(artifact, evaluatorId)) {
      markdowns.push(artifact);
    }
  }
  if (markdowns.length === 0) {
    return renderedImagePaths;
  }
  const loaded = await Promise.all(
    markdowns.map(async (artifact) => {
      if (typeof artifact.size_bytes === "number" && artifact.size_bytes > MAX_MARKDOWN_BYTES) {
        return { artifact, kind: "oversized" as const };
      }
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), MARKDOWN_FETCH_TIMEOUT_MS);
      try {
        const response = await fetch(files.artifactUrl(entry, artifact), {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!response.ok) {
          void response.body?.cancel().catch(() => {});
          throw new Error("HTTP " + response.status);
        }
        const text = await readBoundedText(response, MAX_MARKDOWN_BYTES);
        if (text === null) {
          return { artifact, kind: "oversized" as const };
        }
        return { artifact, kind: "ok" as const, text };
      } catch (err) {
        return {
          artifact,
          kind: "error" as const,
          message: controller.signal.aborted
            ? "Request timed out"
            : (err as Error).message || "Unexpected error",
        };
      } finally {
        clearTimeout(timer);
      }
    }),
  );
  for (const item of loaded) {
    const { artifact } = item;
    const section = document.createElement("section");
    section.className = "evaluator-markdown";
    const head = document.createElement("header");
    head.className = "evaluator-markdown-head";
    const heading = document.createElement("h4");
    const title = typeof artifact.title === "string" && artifact.title.trim() !== ""
      ? artifact.title
      : outputFileName(artifact.path);
    heading.textContent = title;
    head.appendChild(heading);
    const link = isSafeLinkableArtifact(artifact) ? tryOriginalFileLink(entry, artifact) : null;
    if (link !== null) {
      head.appendChild(link);
    }
    section.appendChild(head);
    const body = document.createElement("div");
    body.className = "evaluator-markdown-body";
    if (item.kind === "oversized") {
      addText(
        body,
        "evaluator-markdown-note",
        link !== null ? OVERSIZED_MARKDOWN_NOTE : OVERSIZED_MARKDOWN_NOTE_NO_LINK,
      );
    } else if (item.kind === "error") {
      addText(body, "evaluator-error", "Could not load the Markdown output: " + item.message);
    } else {
      appendMarkdownBlocks(
        body,
        parseMarkdown(item.text),
        artifact.path,
        entry,
        ownOutputs,
        renderedImagePaths,
      );
    }
    section.appendChild(body);
    container.appendChild(section);
  }
  return renderedImagePaths;
}

function renderEvaluatorOutputs(
  run: any,
  entry: any,
  evaluatorId: unknown,
  container: HTMLElement,
  renderedImagePaths: ReadonlySet<string> = new Set(),
): void {
  if (typeof evaluatorId !== "string" || evaluatorId === "" || evaluatorId === "verifier") {
    return;
  }
  const images: any[] = [];
  for (const artifact of files.findArtifacts(run, { role: ROLE_EVALUATOR_OUTPUT })) {
    if (!isEvaluatorImageOutput(artifact, evaluatorId)) {
      continue;
    }
    if (renderedImagePaths.has(artifact.path)) {
      continue;
    }
    images.push(artifact);
  }
  if (images.length === 0) {
    return;
  }
  const section = document.createElement("section");
  section.className = "evaluator-outputs";
  const heading = document.createElement("h4");
  heading.textContent = "Outputs";
  section.appendChild(heading);
  for (const artifact of images) {
    let imageUrl: string;
    try {
      imageUrl = files.artifactUrl(entry, artifact);
    } catch {
      continue;
    }
    const figure = document.createElement("figure");
    figure.className = "evaluator-output";
    const img = document.createElement("img");
    img.className =
      artifact.media_type === "image/svg+xml" ||
      (typeof artifact.path === "string" && artifact.path.toLowerCase().endsWith(".svg"))
        ? "evaluator-output-image evaluator-output-image-svg"
        : "evaluator-output-image";
    img.src = imageUrl;
    const title = typeof artifact.title === "string" ? artifact.title : "";
    const description = typeof artifact.description === "string" ? artifact.description : "";
    img.alt = title || artifact.path;
    figure.appendChild(img);
    const captionText = description || title;
    if (captionText !== "") {
      const caption = document.createElement("figcaption");
      caption.className = "evaluator-output-description";
      caption.textContent = captionText;
      figure.appendChild(caption);
    }
    if (isSafeLinkableArtifact(artifact)) {
      const link = tryOriginalFileLink(entry, artifact);
      if (link !== null) {
        const fileNote = document.createElement("p");
        fileNote.className = "evaluator-output-file";
        fileNote.appendChild(link);
        figure.appendChild(fileNote);
      }
    }
    section.appendChild(figure);
  }
  container.appendChild(section);
}

async function fillEvaluatorPanel(
  entry: any,
  run: any,
  evaluator: any,
  body: HTMLElement,
  pendingViews: (() => void)[],
): Promise<EvaluatorCard> {
  const open = function (input: EvaluatorInput): HTMLAnchorElement | null {
    const listed = (run.artifacts || []).find(function (artifact: any) {
      return artifact && input.sha256 !== null && artifact.sha256 === input.sha256;
    });
    return listed ? artifactLink(entry, listed) : null;
  };
  // The same file under the same label as in Files: matched by digest, else
  // by the stored path.
  const name = function (input: EvaluatorInput): string | null {
    const listed = (run.artifacts || []).find(function (artifact: any) {
      return artifact && ((input.sha256 !== null && artifact.sha256 === input.sha256) || artifact.path === input.uri);
    });
    return listed ? artifactLabel(run, listed) : null;
  };
  // The generic display of every stored field. It is the whole body when the
  // evaluator ships no view, and the fallback beside one when it does.
  const generic = document.createElement("div");
  generic.className = "eval-generic";
  let card: EvaluatorCard | null = null;
  let firstResult: unknown = null;
  for (const artifact of files.evaluatorResults(run, evaluator.id)) {
    let result: unknown = null;
    let problem: string | null = null;
    try {
      result = await fetchJsonCached(files.artifactUrl(entry, artifact));
    } catch (err) {
      problem = (err as Error).message;
    }
    const shown = evaluatorCard(evaluator, result);
    let healthData: HealthPanelData | null = null;
    const healthArtifact = findHealthJsonArtifact(run.artifacts || [], evaluator.id, result);
    if (healthArtifact !== null) {
      try {
        const rawHealth = await fetchJsonCached(files.artifactUrl(entry, healthArtifact));
        healthData = parseHealthData(rawHealth);
      } catch {
        // Fall back cleanly to the stored descriptor and advisory fields.
      }
    }
    renderCard(shown, generic, open, name, healthData);
    if (problem) {
      addText(generic, "evaluator-error", "Could not load the evaluator result: " + problem);
    }
    if (card === null) {
      card = shown;
      firstResult = result;
    }
  }
  if (card === null) {
    card = evaluatorCard(evaluator, null);
    renderCard(card, generic, open, name);
  }
  const renderedImagePaths = await renderEvaluatorMarkdown(run, entry, evaluator.id, generic);
  renderEvaluatorOutputs(run, entry, evaluator.id, generic, renderedImagePaths);
  const src = firstResult === null ? null : viewEntry(await loadViews(), evaluator.id);
  if (src === null) {
    body.appendChild(generic);
    return card;
  }
  const fields = document.createElement("details");
  fields.className = "eval-fields";
  fields.open = true;
  const label = document.createElement("summary");
  label.textContent = "All stored fields";
  fields.appendChild(label);
  fields.appendChild(generic);
  body.appendChild(fields);
  const viewOptions: Parameters<typeof mountView>[0] = {
    body: body,
    fields: fields,
    src: src,
    title: card.title + " view",
    result: firstResult,
    files: viewFiles(run.artifacts || [], evaluator.id, card.inputs, function (artifact: any) {
      return new URL(files.artifactUrl(entry, artifact), window.location.href).href;
    }),
  };
  // The iframe cannot load while its panel is off the page. Start it, and its
  // fallback timer, only once the whole evaluator row has been attached.
  pendingViews.push(function () {
    mountView(viewOptions);
  });
  return card;
}

// evaluators/views.json lists the views assemble copied. A report without it
// has no views, and every panel uses the generic display.
let viewsPromise: Promise<unknown> | null = null;

function loadViews(): Promise<unknown> {
  if (viewsPromise === null) {
    // Pages written by older reporters have no marker and still look for the file.
    if (
      document.querySelector('meta[name="livingproof-evaluator-views"][content="none"]') !== null
    ) {
      viewsPromise = Promise.resolve(null);
      return viewsPromise;
    }
    viewsPromise = fetch("evaluators/views.json", { cache: "no-store" })
      .then((response) => (response.ok ? response.json() : null))
      .then((record) => (record && typeof record === "object" ? record.views : null))
      .catch(() => null);
  }
  return viewsPromise;
}

// The compact evaluator row inside Summary. Every evaluator starts collapsed.
// Choosing a mark opens that evaluator's panel below the row, across the
// card's full width. Only one panel is open at a time: <details name> closes
// the others. Closed panels stay in the page, hidden. The marks are tabs with
// one in the Tab order; arrow keys, Home and End move between them without
// opening, and Enter or Space opens.
interface EvaluatorPanelController {
  runId: string;
  container: HTMLElement;
  select: (evaluatorId: string | null, options?: { focus?: boolean; scroll?: boolean }) => boolean;
}

let activeEvaluators: EvaluatorPanelController | null = null;

async function renderEvaluators(
  entry: any,
  run: any,
  host: HTMLElement,
  pendingViews: (() => void)[],
): Promise<EvaluatorPanelController | null> {
  const evaluators = run.evaluators || [];
  if (evaluators.length === 0) {
    return null;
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
  panels.className = "eval-tabpanels";
  block.appendChild(row);
  block.appendChild(panels);
  host.appendChild(block);

  const runId = typeof entry.id === "string" ? entry.id : "";
  const disclosures: HTMLDetailsElement[] = [];
  const marks: HTMLElement[] = [];
  const panelEls: HTMLElement[] = [];
  const evaluatorIds: string[] = [];
  const built = await Promise.all(
    evaluators.map(async function (evaluator: any, index: number) {
      const panel = document.createElement("div");
      panel.className = "eval-tabpanel";
      panel.id = "evaluator-panel-" + String(index);
      panel.setAttribute("role", "tabpanel");
      panel.hidden = true;
      const body = document.createElement("div");
      body.className = "eval-panel";
      panel.appendChild(body);
      const card = await fillEvaluatorPanel(entry, run, evaluator, body, pendingViews);
      if (runId !== "" && card.id !== "") {
        const actions = document.createElement("div");
        actions.className = "eval-panel-actions";
        const href = runHref(runId, card.id);
        const shareTarget = card.title === card.id ? card.id : card.title + " (" + card.id + ")";
        const share = document.createElement("a");
        share.className = "eval-share-link";
        share.href = href;
        share.textContent = "Link to this panel";
        share.title = "Shareable link to " + shareTarget;
        share.setAttribute("aria-label", "Link to " + shareTarget);
        actions.appendChild(share);
        const shareUrl = new URL(href, window.location.href);
        shareUrl.username = "";
        shareUrl.password = "";
        actions.appendChild(copyButton(shareUrl.href, "link to " + shareTarget));
        body.insertBefore(actions, body.firstChild);
      }
      const mark = evaluatorMark(card, index, panel.id);
      panel.setAttribute("aria-labelledby", mark.id);
      const disclosure = document.createElement("details");
      disclosure.className = "eval-disclosure";
      disclosure.setAttribute("name", "run-evaluators");
      disclosure.setAttribute("role", "none");
      disclosure.id = "evaluator-" + String(index);
      if (card.id !== "") {
        disclosure.dataset.evaluatorId = card.id;
      }
      disclosure.appendChild(mark);
      return { id: card.id, disclosure, mark, panel };
    }),
  );
  for (const item of built) {
    row.appendChild(item.disclosure);
    panels.appendChild(item.panel);
    disclosures.push(item.disclosure);
    marks.push(item.mark);
    panelEls.push(item.panel);
    evaluatorIds.push(item.id);
  }

  let current: HTMLElement | null = null;
  function clearLanded(): void {
    for (const item of disclosures) {
      item.removeAttribute("data-landed");
    }
  }
  function sync(): void {
    const open = disclosures.findIndex(function (item) {
      return item.open;
    });
    let stop = current !== null ? marks.indexOf(current) : -1;
    if (stop < 0) {
      stop = open >= 0 ? open : 0;
    }
    for (let i = 0; i < marks.length; i += 1) {
      marks[i].setAttribute("aria-selected", disclosures[i].open ? "true" : "false");
      marks[i].tabIndex = i === stop ? 0 : -1;
      panelEls[i].hidden = !disclosures[i].open;
    }
  }
  function select(
    evaluatorId: string | null,
    options: { focus?: boolean; scroll?: boolean } = {},
  ): boolean {
    clearLanded();
    const index =
      evaluatorId === null || evaluatorId === ""
        ? -1
        : evaluatorIds.findIndex(function (id) {
            return id === evaluatorId;
          });
    for (let i = 0; i < disclosures.length; i += 1) {
      disclosures[i].open = i === index;
    }
    if (index >= 0) {
      current = marks[index];
      disclosures[index].toggleAttribute("data-landed", true);
    } else {
      current = null;
    }
    sync();
    if (index < 0) {
      return false;
    }
    if (options.scroll) {
      panelEls[index].scrollIntoView({ block: "nearest" });
      disclosures[index].scrollIntoView({ block: "nearest" });
    }
    if (options.focus) {
      marks[index].focus({ preventScroll: true });
    }
    return true;
  }
  row.addEventListener("toggle", sync, true);
  row.addEventListener("click", clearLanded, true);
  row.addEventListener("focusin", function (event) {
    const at = marks.indexOf(event.target as HTMLElement);
    if (at >= 0) {
      current = marks[at];
    }
    sync();
  });
  row.addEventListener("keydown", function (event) {
    const at = marks.indexOf(event.target as HTMLElement);
    const key = event.key;
    if (key === "Enter" || key === " ") {
      clearLanded();
      return;
    }
    if (at < 0 || (key !== "ArrowRight" && key !== "ArrowLeft" && key !== "Home" && key !== "End")) {
      return;
    }
    event.preventDefault();
    clearLanded();
    let next = at;
    if (key === "ArrowRight") {
      next = (at + 1) % marks.length;
    } else if (key === "ArrowLeft") {
      next = (at - 1 + marks.length) % marks.length;
    } else if (key === "Home") {
      next = 0;
    } else {
      next = marks.length - 1;
    }
    marks[next].focus();
  });
  sync();
  return { runId, container: block, select };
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
    // The stored digest is not on the page; it is the row's tooltip, and the
    // Provenance card lists the run's file digests.
    if (row.digest !== null) {
      tr.title = "SHA-256 " + row.digest;
    }
    for (const column of columns) {
      const cell = document.createElement("td");
      cell.dataset.label = column.label;
      const value = row[column.key];
      if (
        column.key === "status" &&
        value !== null &&
        ["PASS", "FAIL", "INCONCLUSIVE", "NONE"].includes(value)
      ) {
        cell.appendChild(badge(value));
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

interface TrialsLoad {
  block: HTMLElement | null;
  card: TrialCard | null;
}

async function loadTrialsBlock(entry: any, run: any, artifact: any, namedElsewhere: boolean): Promise<TrialsLoad> {
  let manifest: unknown = null;
  let problem: string | null = null;
  try {
    manifest = await fetchJsonCached(files.artifactUrl(entry, artifact));
  } catch (err) {
    problem = (err as Error).message;
  }
  const runFiles: string[] = files.findArtifacts(run).map(function (item: any) {
    return item.path;
  });
  const card = problem === null ? trialCard(manifest, artifact.path, runFiles) : null;
  const section = problem === null ? trialsSection(manifest) : null;
  if (section === null && problem === null) {
    return { block: null, card: card };
  }
  // The Run details card writes the run's trial name. The block repeats it
  // only when the run itself stores no name.
  const trialName = runTrialName(run);
  if (section === null) {
    const block = document.createElement("section");
    block.className = "trials";
    if (trialName && !namedElsewhere) {
      addText(block, "trials-name", trialName);
    }
    addText(block, "evaluator-error", "Could not load the evidence manifest: " + problem);
    return { block: block, card: null };
  }
  // The run's Run details card already writes the trial name once.
  return { block: renderTrialsBlock(section, namedElsewhere ? null : trialName), card: card };
}

function trialRow(table: HTMLTableElement, label: string, value: Node | null, note?: string): void {
  const tr = document.createElement("tr");
  const th = document.createElement("th");
  th.scope = "row";
  th.textContent = label;
  const td = document.createElement("td");
  if (value === null) {
    const missing = document.createElement("span");
    missing.className = "is-missing";
    missing.textContent = "Not stored";
    td.appendChild(missing);
  } else {
    td.appendChild(value);
  }
  if (note) {
    const small = document.createElement("small");
    small.className = "trial-note";
    small.textContent = note;
    td.appendChild(small);
  }
  tr.appendChild(th);
  tr.appendChild(td);
  table.appendChild(tr);
}

// The one trial the run drove, as the manifest stores it, headed Run details:
// one run drives one trial. Every value is the stored text. The outcome is a
// neutral chip: no badge class, no pass/fail colour, no reading of it. A
// missing key says "Not stored". The repeat suffix is the pill inside the
// whole name, with no second line under it.
function emptyTrialCard(): TrialCard {
  return { stem: null, suffix: null, outcome: null, path: null, file: null, sha256: null };
}

function renderTrialCard(entry: any, card: TrialCard, hasFiles: boolean, runName: string | null): HTMLElement {
  const recorded = card.stem !== null || card.outcome !== null || card.path !== null || card.sha256 !== null;
  const section = sectionCard(RUN_DETAILS_HEADING);
  const table = document.createElement("table");
  table.className = "meta-table";
  const name = card.stem === null ? runName : card.stem + (card.suffix ?? "");
  // The one place the whole trial name is written out. Everything else on
  // the page says the scenario in words. The suffix chip and the copy button
  // stay together so the button never wraps alone.
  let nameNode: Node | null = null;
  if (name !== null) {
    const wrap = document.createElement("span");
    wrap.className = "trial-name name-with-copy";
    const parts = trialNameParts(name);
    wrap.appendChild(document.createTextNode(parts.stem));
    const tail = document.createElement("span");
    tail.className = "name-tail";
    if (parts.suffix !== null) {
      const suffix = document.createElement("span");
      suffix.className = "trial-suffix";
      suffix.textContent = parts.suffix;
      tail.appendChild(suffix);
    }
    tail.appendChild(copyButton(name, "trial name"));
    wrap.appendChild(tail);
    nameNode = wrap;
  }
  trialRow(table, "Trial name", nameNode);
  // With no trial record there is nothing more to say than the name: no
  // "Not stored" rows for a record the run never had.
  if (!recorded) {
    section.appendChild(table);
    return section;
  }
  let outcome: Node | null = null;
  if (card.outcome !== null) {
    const chip = document.createElement("span");
    chip.className = "stored-id trial-outcome";
    chip.textContent = card.outcome;
    outcome = chip;
  }
  trialRow(table, "Outcome", outcome);
  // The trial file is the setup the robot was given. Only the label shows:
  // the stored path is the tooltip, and the digest is under Provenance.
  let setup: Node | null = null;
  if (card.path !== null) {
    if (card.file !== null) {
      const link = artifactLink(entry, { path: card.file });
      link.textContent = fileLabel("trial", null);
      link.title = card.path;
      setup = link;
    } else {
      const plain = document.createElement("span");
      plain.textContent = fileLabel("trial", null);
      plain.title = card.path;
      setup = plain;
    }
  }
  trialRow(
    table,
    "Trial setup",
    setup,
    card.path !== null && card.file === null ? "This file is not in this report\u2019s files." : undefined,
  );
  section.appendChild(table);
  if (hasFiles) {
    const note = document.createElement("p");
    note.className = "card-note trial-note";
    const link = document.createElement("a");
    link.href = "#evidence";
    link.textContent = "Recorded files for this trial are listed under Files.";
    // The viewer routes on the hash: scroll and focus in place instead.
    link.addEventListener("click", function (event) {
      const target = openFiles();
      goToCardInPlace(event, target, target === null ? null : target.querySelector("summary"));
    });
    note.appendChild(link);
    section.appendChild(note);
  }
  return section;
}

interface TrialsCards {
  details: HTMLElement[];
  trials: HTMLElement | null;
  digests: { label: string; value: string }[];
}

async function loadDescriptionJson(entry: any, artifact: any): Promise<{ doc: unknown; problem: string | null }> {
  try {
    return { doc: await fetchJsonCached(files.artifactUrl(entry, artifact)), problem: null };
  } catch (err) {
    return { doc: null, problem: (err as Error).message };
  }
}

function appendRefRow(parent: HTMLElement, ref: StoredRef): void {
  const meta = document.createElement("p");
  meta.className = "description-meta";
  if (ref.id !== null) {
    meta.appendChild(storedId(ref.id));
  }
  if (ref.id !== null && ref.version !== null) {
    meta.appendChild(document.createTextNode(" \u00b7 "));
  }
  if (ref.version !== null) {
    meta.appendChild(storedId(ref.version));
  }
  parent.appendChild(meta);
}

function renderRefTable(ref: StoredRef, primaryLabel: string): HTMLTableElement {
  const table = document.createElement("table");
  table.className = "meta-table";
  const rows: [string, string][] = [];
  if (ref.id !== null) {
    rows.push([primaryLabel, ref.id]);
  }
  if (ref.version !== null) {
    rows.push(["Version", ref.version]);
  }
  for (const [label, value] of rows) {
    const tr = document.createElement("tr");
    const th = document.createElement("th");
    th.scope = "row";
    th.textContent = label;
    const td = document.createElement("td");
    td.appendChild(storedId(value));
    tr.appendChild(th);
    tr.appendChild(td);
    table.appendChild(tr);
  }
  return table;
}


// "How to review this run" (reporter #120). The section sits right after
// Summary and holds, in order: the stored scenario, the stored world, the
// stored review instructions, and a checklist that links to the evidence on
// this page. It replaces the separate "What this run does" and
// review-instructions cards, and keeps their classes and ids so existing
// links and print rules still apply. Every sentence of stored content is the
// producer's own text; the reporter only adds the headings, the checklist
// pointers and one line for each part that was not recorded.

interface LoadedInstructions {
  item: ReturnType<typeof reviewInstructions>[number];
  text: string | null;
  problem: string | null;
}

function guideHeading(tag: "h3" | "h4", text: string, id: string | null): HTMLElement {
  const h = document.createElement(tag);
  h.className = "review-guide-label";
  h.textContent = text;
  if (id !== null) {
    h.id = id;
  }
  return h;
}

function guideFileRow(entry: any, artifact: any, fallback: string, lead: string): HTMLElement {
  const link = artifactLink(entry, artifact);
  const title = typeof artifact.title === "string" && artifact.title.trim() !== "" ? artifact.title : fallback;
  link.textContent = title;
  link.title = artifact.path;
  const p = document.createElement("p");
  p.className = "review-guide-file";
  p.appendChild(document.createTextNode(lead + " "));
  p.appendChild(link);
  return p;
}

async function loadInstructionText(entry: any, artifact: any): Promise<{ text: string | null; problem: string | null }> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), MARKDOWN_FETCH_TIMEOUT_MS);
  try {
    const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store", signal: controller.signal });
    if (!response.ok) {
      void response.body?.cancel().catch(() => {});
      throw new Error("HTTP " + response.status);
    }
    const text = await readBoundedText(response, MAX_MARKDOWN_BYTES);
    if (text === null) {
      return { text: null, problem: "the file is too large to show here" };
    }
    return { text: text, problem: null };
  } catch (err) {
    return { text: null, problem: controller.signal.aborted ? "the request timed out" : (err as Error).message || "unexpected error" };
  } finally {
    clearTimeout(timer);
  }
}

function goToReviewTarget(event: Event, href: string): void {
  const id = href.startsWith("#") ? href.slice(1) : "";
  if (id === "evidence") {
    const files = openFiles();
    goToCardInPlace(event, files, files === null ? null : files.querySelector("summary"));
    return;
  }
  const target = id === "" ? null : document.getElementById(id);
  if (target === null) {
    return;
  }
  if (target instanceof HTMLDetailsElement) {
    target.open = true;
  }
  const focusable =
    target.matches("summary, h2, h3, h4, figure, [tabindex]")
      ? target
      : (target.querySelector("summary, h2, h3, h4") ?? target);
  goToCardInPlace(event, target, focusable as HTMLElement);
}

function renderReviewGuide(
  entry: any,
  run: any,
  desc: RunDescription | null,
  problems: string[],
  scenarioArtifact: any,
  worldArtifact: any,
  instructions: LoadedInstructions[],
): HTMLElement {
  const section = document.createElement("section");
  section.className = "card how-to-review what-this-run-does";
  section.id = "how-to-review";
  section.setAttribute("aria-labelledby", "how-to-review-heading");
  const heading = document.createElement("h2");
  heading.id = "how-to-review-heading";
  heading.textContent = HOW_TO_REVIEW_HEADING;
  section.appendChild(heading);

  // Scenario
  const scenario = document.createElement("div");
  scenario.className = "review-guide-part";
  scenario.id = "review-scenario";
  scenario.appendChild(guideHeading("h3", "Scenario", "description-heading"));
  const hasScenarioProse =
    desc !== null &&
    (desc.scenarioTitle !== null || desc.scenarioDescription !== null || desc.successCriteria.length > 0);
  if (desc !== null && desc.scenarioTitle !== null) {
    const title = document.createElement("h4");
    title.className = "description-title";
    title.textContent = desc.scenarioTitle;
    scenario.appendChild(title);
  }
  if (desc !== null && desc.scenarioRef !== null) {
    if (hasScenarioProse) {
      appendRefRow(scenario, desc.scenarioRef);
    } else {
      scenario.appendChild(renderRefTable(desc.scenarioRef, "Scenario"));
    }
  }
  if (desc !== null && desc.scenarioDescription !== null) {
    addText(scenario, "description-text", desc.scenarioDescription);
  }
  if (desc !== null && desc.successCriteria.length > 0) {
    addText(scenario, "description-label", "Success criteria");
    const list = document.createElement("ul");
    list.className = "criteria-list";
    for (const criterion of desc.successCriteria) {
      const li = document.createElement("li");
      li.textContent = criterion;
      list.appendChild(li);
    }
    scenario.appendChild(list);
  }
  if (!hasScenarioProse) {
    addText(scenario, "review-guide-missing", NO_SCENARIO_TEXT);
  }
  if (scenarioArtifact !== null) {
    scenario.appendChild(guideFileRow(entry, scenarioArtifact, "Scenario description", "Stored scenario description:"));
  }
  section.appendChild(scenario);

  // World
  const world = document.createElement("div");
  world.className = "review-guide-part description-world";
  world.appendChild(guideHeading("h3", "World", null));
  const worldDesc = desc === null ? null : desc.world;
  if (worldDesc !== null) {
    if (worldDesc.title !== null) {
      const worldTitle = document.createElement("h4");
      worldTitle.className = "description-world-title";
      worldTitle.textContent = worldDesc.title;
      world.appendChild(worldTitle);
    }
    if (worldDesc.ref !== null) {
      appendRefRow(world, worldDesc.ref);
    }
    if (worldDesc.description !== null) {
      addText(world, "description-text", worldDesc.description);
    }
  }
  if (worldDesc === null || (worldDesc.title === null && worldDesc.description === null)) {
    addText(world, "review-guide-missing", NO_WORLD_TEXT);
  }
  if (worldArtifact !== null) {
    world.appendChild(guideFileRow(entry, worldArtifact, "World document", "Stored world file:"));
  }
  section.appendChild(world);

  for (const problem of problems) {
    addText(section, "evaluator-error", problem);
  }

  // Review instructions
  const guide = document.createElement("div");
  guide.className = "review-guide-part review-instructions";
  guide.appendChild(guideHeading("h3", "Review instructions", null));
  if (instructions.length === 0) {
    addText(guide, "review-guide-missing", NO_INSTRUCTIONS_TEXT);
  }
  instructions.forEach(function (loaded, idx) {
    const item = loaded.item;
    const block = document.createElement("div");
    block.className = "review-instructions-item";
    const title = document.createElement("h4");
    title.className = "review-instructions-title";
    title.id = idx === 0 ? "review-instructions" : "review-instructions-" + String(idx + 1);
    const link = artifactLink(entry, item.artifact);
    link.textContent = item.title;
    link.title = item.path;
    title.appendChild(link);
    block.appendChild(title);
    if (item.description !== null) {
      const text = document.createElement("p");
      text.className = "review-instructions-description";
      text.textContent = item.description;
      block.appendChild(text);
    }
    if (loaded.text !== null) {
      const full = document.createElement("details");
      full.className = "review-instructions-full";
      const summary = document.createElement("summary");
      summary.textContent = "Full text of " + item.title;
      full.appendChild(summary);
      const body = document.createElement("div");
      body.className = "review-instructions-body evaluator-markdown-body";
      const own = new Map<string, any>();
      appendMarkdownBlocks(body, parseMarkdown(stripLeadingComments(loaded.text)), item.path, entry, own, new Set<string>());
      full.appendChild(body);
      block.appendChild(full);
    } else if (loaded.problem !== null) {
      addText(block, "evaluator-error", "Could not show the review instructions here: " + loaded.problem + ". Open the file instead.");
    }
    guide.appendChild(block);
  });
  section.appendChild(guide);

  // Checklist
  const check = document.createElement("div");
  check.className = "review-guide-part review-checklist";
  check.appendChild(guideHeading("h3", "What to look at", null));
  const video = screencast(files.findArtifacts(run));
  const evaluators = Array.isArray(run.evaluators) ? run.evaluators : [];
  const steps = reviewChecklist({
    hasScenario: hasScenarioProse || (desc !== null && desc.scenarioRef !== null),
    hasWorld: worldDesc !== null,
    hasVideo: video !== null,
    videoTitle: video === null ? null : video.title,
    evaluators: evaluators.map(function (_e: unknown, idx: number) {
        return { anchor: "#evaluator-" + String(idx), name: "" };
      }),
    fileCount: files.findArtifacts(run).length,
    instructions: instructions.map(function (loaded, idx) {
      return {
        anchor: idx === 0 ? "#review-instructions" : "#review-instructions-" + String(idx + 1),
        title: loaded.item.title,
      };
    }),
  });
  const ol = document.createElement("ol");
  ol.className = "review-checklist-list";
  for (const step of steps) {
    const li = document.createElement("li");
    if (step.href !== null) {
      const a = document.createElement("a");
      a.href = step.href;
      a.textContent = step.text;
      // The viewer routes on the hash, so a plain "#..." link would leave the
      // open run in a multi-run report. Scroll and focus in place instead.
      // Without JavaScript (printable page) the link is an ordinary anchor.
      a.addEventListener("click", function (event) {
        goToReviewTarget(event, step.href as string);
      });
      li.appendChild(a);
    } else {
      li.textContent = step.text;
    }
    if (step.detail !== null && step.detail !== step.text) {
      const detail = document.createElement("span");
      detail.className = "review-checklist-detail";
      detail.textContent = " (" + step.detail + ")";
      li.appendChild(detail);
    }
    ol.appendChild(li);
  }
  check.appendChild(ol);
  section.appendChild(check);
  return section;
}

// The run's screencast, first inside Run details: a native player labelled
// with the file's stored title, its stored description as the accessible
// text, and a link to the file inside the player as the fallback. The file
// stays in Files too. Nothing is shown for a run with no video.
function screencastFigure(entry: any, run: any): HTMLElement | null {
  const found = screencast(files.findArtifacts(run));
  if (found === null) {
    return null;
  }
  const url = files.artifactUrl(entry, found.artifact);
  const title = found.title ?? artifactLabel(run, found.artifact);
  const figure = document.createElement("figure");
  figure.className = "screencast";
  figure.id = "screencast";
  const caption = document.createElement("figcaption");
  caption.className = "screencast-title";
  caption.id = "screencast-title";
  caption.textContent = title;
  figure.appendChild(caption);
  const video = document.createElement("video");
  video.className = "screencast-video";
  video.controls = true;
  video.preload = "metadata";
  video.setAttribute("playsinline", "");
  video.setAttribute("aria-labelledby", caption.id);
  const source = document.createElement("source");
  source.src = url;
  source.type = found.mediaType;
  video.appendChild(source);
  const fallback = document.createElement("a");
  fallback.href = url;
  fallback.textContent = title;
  video.appendChild(fallback);
  figure.appendChild(video);
  if (found.description !== null) {
    const description = document.createElement("p");
    description.className = "screencast-description";
    description.id = "screencast-description";
    description.textContent = found.description;
    video.setAttribute("aria-describedby", description.id);
    figure.appendChild(description);
  }
  return figure;
}

async function renderTrials(entry: any, run: any): Promise<TrialsCards> {
  const details: HTMLElement[] = [];
  const blocks: HTMLElement[] = [];
  const digests: { label: string; value: string }[] = [];
  const hasFiles = observationRows(files.findArtifacts(run, { role: ROLE_OBSERVATION })).length > 0;
  const name = runTrialName(run);
  const manifestArtifacts = files.findArtifacts(run, { role: ROLE_EVIDENCE_MANIFEST });
  const loadedBlocks = await Promise.all(
    manifestArtifacts.map((artifact: any) => loadTrialsBlock(entry, run, artifact, name !== null)),
  );
  for (const loaded of loadedBlocks) {
    if (loaded.card) {
      details.push(renderTrialCard(entry, loaded.card, hasFiles, name));
      if (loaded.card.sha256 !== null) {
        digests.push({ label: fileLabel("trial", null), value: loaded.card.sha256 });
      }
    }
    if (loaded.block) {
      blocks.push(loaded.block);
    }
  }
  // A run with no trial record still names its trial once, in the same place
  // as every other run: a Run details card holding only the trial name.
  if (details.length === 0 && name !== null) {
    details.push(renderTrialCard(entry, emptyTrialCard(), hasFiles, name));
  }
  const video = screencastFigure(entry, run);
  if (video !== null) {
    if (details.length === 0) {
      details.push(sectionCard(RUN_DETAILS_HEADING));
    }
    const heading = details[0].querySelector("h2");
    details[0].insertBefore(video, heading === null ? details[0].firstChild : heading.nextSibling);
  }
  if (blocks.length === 0) {
    return { details: details, trials: null, digests: digests };
  }
  const section = sectionCard("Trials");
  for (const block of blocks) {
    section.appendChild(block);
  }
  return { details: details, trials: section, digests: digests };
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
  path.textContent = "Saved as run.json";
  path.title = manifestPath;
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

// A card that starts closed: the heading is the toggle. The content stays in
// the page, so find-in-page and the stored text are still there.
function collapsedCard(title: string, className: string): { card: HTMLDetailsElement; body: HTMLElement } {
  const details = document.createElement("details");
  details.className = "card lossless collapsed-card " + className;
  const summary = document.createElement("summary");
  summary.textContent = title;
  details.appendChild(summary);
  const body = document.createElement("div");
  body.className = "collapsed-body";
  details.appendChild(body);
  return { card: details, body: body };
}

// The line under the title: the repeat chip, then how long ago and the stored
// time with its zone. The long trial name is not repeated here.
function openingMeta(startedAt: unknown, chipText: string | null, suffix: string | null): HTMLElement {
  const line = document.createElement("p");
  line.className = "run-time run-meta";
  const parts: Node[] = [];
  if (chipText !== null) {
    const chip = document.createElement("span");
    chip.className = "repeat-chip";
    chip.textContent = chipText;
    chip.title = "Repeat suffix " + (suffix || "") + " in the trial name";
    parts.push(chip);
  }
  const shown = openingTime(startedAt);
  if (shown.missing || shown.shown === null) {
    line.className = "run-time is-missing";
    const none = document.createElement("span");
    none.textContent = "Time not recorded";
    parts.push(none);
  } else {
    const holder = document.createElement("span");
    const rel = shown.shown.datetime === null ? null : relativeTime(shown.shown.datetime, Date.now());
    if (rel !== null) {
      // Relative time goes stale on paper and in a saved page; print hides it.
      const relNode = document.createElement("span");
      relNode.className = "run-relative";
      relNode.textContent = rel + " \u00b7 ";
      holder.appendChild(relNode);
    }
    appendStoredTime(holder, shown.shown.text, shown.shown.datetime);
    parts.push(holder);
  }
  parts.forEach(function (node) {
    line.appendChild(node);
  });
  return line;
}

async function renderRunDetail(
  entry: any,
  run: any,
  stored: string,
  bootRun: BootRunResult | null = null,
  routeToken?: number,
): Promise<void> {
  const canReuseSummary = bootRun !== null && detailEl.contains(bootRun.summaryCard);
  if (!canReuseSummary) {
    clear(detailEl);
  }
  enableWebFont();
  // Summary: the run's name and stored start time, the stored run verdict, and
  // the compact evaluator row. No sentence of the reporter's own.
  let summary: HTMLElement;
  let verdict: HTMLElement;
  let evaluatorsSlot: HTMLElement | null = null;
  const trialName = run && run.trial && typeof run.trial.name === "string" && run.trial.name !== "" ? run.trial.name : null;
  if (canReuseSummary && bootRun !== null) {
    summary = bootRun.summaryCard;
    verdict = summary.querySelector(".summary-verdict") as HTMLElement;
    if (!verdict.querySelector(".automated-verdict")) {
      const automatedNote = automatedVerdictNote(run);
      if (automatedNote !== null) {
        const headline = verdict.querySelector(".badge");
        if (headline !== null) {
          headline.after(automatedNote);
        } else {
          verdict.appendChild(automatedNote);
        }
      }
    }
    evaluatorsSlot = summary.querySelector(".evaluators-loading") as HTMLElement | null;
  } else {
    summary = sectionCard("Summary");
    summary.setAttribute("aria-labelledby", "summary-title");
    summary.querySelector("h2")!.id = "summary-title";
    const head = document.createElement("div");
    head.className = "summary-head";
    const who = document.createElement("div");
    const title = document.createElement("h3");
    title.id = "opening-title";
    title.className = "run-title";
    const scenario = trialName === null ? null : scenarioLabel(trialName);
    title.textContent = scenario === null ? shownOpeningTitle(run, entry) : scenario.words;
    if (trialName !== null) {
      title.title = trialName;
    }
    who.appendChild(title);
    who.appendChild(
      openingMeta(run && run.started_at, scenario === null ? null : scenario.chip, trialName === null ? null : trialNameParts(trialName).suffix),
    );
    head.appendChild(who);
    verdict = document.createElement("div");
    verdict.className = "summary-verdict";
    addText(verdict, "verdict-label", "Run verdict");
    verdict.appendChild(badge(run && run.verdict));
    const automatedNote = automatedVerdictNote(run);
    if (automatedNote !== null) {
      verdict.appendChild(automatedNote);
    }
    head.appendChild(verdict);
    summary.appendChild(head);
    if ((run.evaluators || []).length > 0) {
      evaluatorsSlot = loadingSlot("Loading evaluators…", "evaluators-loading", false);
      summary.appendChild(evaluatorsSlot);
    }
  }
  // Everything read from run.json is drawn at once. Slower parts (the
  // evaluator results, the trial record, other runs) hold a placeholder and
  // fill in as they arrive. Each promise ends when its part is in place; a
  // failing slow slot turns into a short error message instead of stalling.
  const pending: Promise<void>[] = [];
  if (typeof entry.id === "string") {
    const id: string = entry.id;
    pending.push(
      printableRuns().then(function (ids) {
        if (ids.has(id) && !verdict.querySelector(".printable-link")) {
          const printable = document.createElement("a");
          printable.className = "printable-link";
          printable.href = "print/" + encodeURIComponent(id) + "/";
          printable.textContent = "Printable version";
          verdict.appendChild(printable);
        }
      }),
    );
  }
  if (evaluatorsSlot !== null) {
    // The row is built off the page and put in place whole, as before: an
    // evaluator's view frame starts loading only once the row is in the page,
    // after the evaluator's own result has been read.
    let builtEvaluators: EvaluatorPanelController | null = null;
    const pendingViews: (() => void)[] = [];
    pending.push(
      fillSlot(
        evaluatorsSlot,
        async function () {
          const host = document.createElement("div");
          host.className = "evaluators-host";
          builtEvaluators = await renderEvaluators(entry, run, host, pendingViews);
          return [host];
        },
        "Could not load evaluators",
      ).then(function () {
        if (
          builtEvaluators !== null &&
          builtEvaluators.container.isConnected &&
          (routeToken === undefined || routeToken === currentRouteToken)
        ) {
          for (const startView of pendingViews) {
            startView();
          }
        }
        if (
          builtEvaluators !== null &&
          builtEvaluators.container.isConnected &&
          (routeToken === undefined || routeToken === currentRouteToken)
        ) {
          activeEvaluators = builtEvaluators;
        }
      }),
    );
  }

  const provenance = collapsedCard("Provenance", "provenance");
  const provenanceTable = document.createElement("table");
  provenanceTable.className = "meta-table";
  addRow(provenanceTable, "Run ID", typeof run.id === "string" ? shortIdNode(run.id, "run id") : run.id);
  addRow(provenanceTable, "Format", run.format);
  for (const row of provenanceRows(run && run.provenance)) {
    if (row.label === "Config Digest" && typeof row.value === "string" && row.value !== "") {
      addRow(provenanceTable, row.label, shortIdNode(row.value, "config digest"));
    } else if (
      /^Installed Wheel(?: \d+)? Digest$/.test(row.label) &&
      typeof row.value === "string" &&
      row.value !== ""
    ) {
      addRow(provenanceTable, row.label, shortIdNode(row.value, row.label.toLowerCase()));
    } else {
      addRow(provenanceTable, row.label, displayValue(row.label, row.value));
    }
  }
  for (const evaluator of run.evaluators || []) {
    if (evaluator && typeof evaluator.id === "string") {
      addRow(provenanceTable, "Evaluator", storedId(evaluator.id + (evaluator.version ? " " + evaluator.version : "")));
    }
  }
  // The predecessor revision's run.json digest is a hash, so it shows here only.
  const predecessor = predecessorDigest(run);
  if (predecessor !== null) {
    addRow(provenanceTable, "Predecessor Digest", shortIdNode(predecessor, "predecessor digest"));
  }
  const trialsLoad = renderTrials(entry, run);
  provenance.body.appendChild(provenanceTable);
  pending.push(
    trialsLoad
      .then(function (trials) {
        // Every stored file digest lives here: eight characters, the whole value
        // behind the copy button and in the tooltip.
        // Labels are unique within the run, and numbered again here in case a
        // trial-record digest shares a label with a listed file.
        const seenDigests = new Set<string>();
        const digestRows: { label: string; value: string; path: string | null }[] = [];
        for (const artifact of files.findArtifacts(run)) {
          if (typeof artifact.sha256 === "string" && artifact.sha256 !== "") {
            seenDigests.add(artifact.sha256);
            digestRows.push({ label: artifactLabel(run, artifact), value: artifact.sha256, path: artifact.path });
          }
        }
        for (const extra of trials.digests) {
          if (!seenDigests.has(extra.value)) {
            seenDigests.add(extra.value);
            digestRows.push({ label: extra.label, value: extra.value, path: null });
          }
        }
        const digestLabels = numberRepeats(digestRows.map((row) => row.label + " digest"));
        digestRows.forEach(function (row, index) {
          const node = shortIdNode(row.value, digestLabels[index]);
          if (row.path !== null) {
            node.title = row.path;
          }
          addRow(provenanceTable, digestLabels[index], node);
        });
      })
      .catch(function () {
        // Handled by the Run details loading slot.
      }),
  );

  const scenarioArtifact = files.findArtifacts(run, { role: EXT_SCENARIO_DESCRIPTION })[0] ?? null;
  const worldArtifact = files.findArtifacts(run, { role: EXT_WORLD })[0] ?? null;
  const reviewInstructionLinks = reviewInstructions(
    files.findArtifacts(run, { role: ROLE_REVIEW_INSTRUCTIONS }),
  );
  // Always drawn: when a part was not recorded, the section says so.
  const descriptionCard: HTMLElement = loadingSlot("Loading how to review this run…", "description-loading");
  pending.push(
    fillSlot(
      descriptionCard,
      async function () {
        const [scenarioLoaded, worldLoaded, instructionTexts] = await Promise.all([
          scenarioArtifact === null
            ? Promise.resolve({ doc: null, problem: null })
            : loadDescriptionJson(entry, scenarioArtifact),
          worldArtifact === null
            ? Promise.resolve({ doc: null, problem: null })
            : loadDescriptionJson(entry, worldArtifact),
          Promise.all(
            reviewInstructionLinks.map(async function (item) {
              const loaded = await loadInstructionText(entry, item.artifact);
              return { item: item, text: loaded.text, problem: loaded.problem };
            }),
          ),
        ]);
        const problems: string[] = [];
        if (scenarioLoaded.problem !== null) {
          problems.push("Could not load the scenario description: " + scenarioLoaded.problem);
        }
        if (worldLoaded.problem !== null) {
          problems.push("Could not load the world document: " + worldLoaded.problem);
        }
        return [
          renderReviewGuide(
            entry,
            run,
            runDescription(run, scenarioLoaded.doc, worldLoaded.doc),
            problems,
            scenarioArtifact,
            worldArtifact,
            instructionTexts,
          ),
        ];
      },
      "Could not load how to review this run",
    ),
  );

  const detailsSlot = loadingSlot("Loading run details…", "run-details-loading");
  pending.push(
    fillSlot(
      detailsSlot,
      async function () {
        const trials = await trialsLoad;
        return trials.trials === null ? trials.details : [...trials.details, trials.trials];
      },
      "Could not load run details",
    ),
  );
  const similarSlot =
    historyEntries.length >= 2 && trialName !== null ? loadingSlot("Loading similar runs…", "similar-loading") : null;
  if (similarSlot !== null) {
    pending.push(
      fillSlot(
        similarSlot,
        async function () {
          const similar = await renderSimilarRuns(entry, run);
          return similar === null ? [] : [similar];
        },
        "Could not load similar runs",
      ),
    );
  }

  // One Files list for every saved file: a label in words and a type. The
  // stored path is the tooltip; digests are under Provenance.
  // Collapsed until opened: the screencast and the result come first, and
  // the list is there for whoever wants to dig in. Print and the printable
  // page open it, and the Run details note or a link to #evidence opens it.
  const fileCount = files.findArtifacts(run).length;
  const filesDetails = collapsedCard("Files", "files-card");
  const filesCard = filesDetails.card;
  filesCard.id = "evidence";
  const countNode = document.createElement("span");
  countNode.className = "file-count";
  countNode.textContent = " (" + String(fileCount) + ")";
  filesCard.querySelector("summary")!.appendChild(countNode);
  filesCard.querySelector("summary")!.setAttribute("aria-label", fileCount === 1 ? "Files, 1 file" : "Files, " + String(fileCount) + " files");
  const list = document.createElement("ul");
  list.className = "file-list";
  for (const artifact of files.findArtifacts(run)) {
    const item = document.createElement("li");
    item.className = "file-item";
    const link = artifactLink(entry, artifact);
    link.textContent = artifactLabel(run, artifact);
    link.title = artifact.path;
    item.appendChild(link);
    const kind = fileKind(typeof artifact.media_type === "string" ? artifact.media_type : null, artifact.path);
    if (kind !== null) {
      const chip = document.createElement("span");
      chip.className = "type-chip";
      chip.textContent = kind;
      if (typeof artifact.media_type === "string") {
        chip.title = artifact.media_type;
      }
      item.appendChild(chip);
    }
    list.appendChild(item);
  }
  filesDetails.body.appendChild(list);
  const manifestPath = typeof entry.manifest === "string" ? entry.manifest : "";

  const cards: Record<RunPageCard, HTMLElement[]> = {
    summary: [summary],
    "what-this-run-does": [descriptionCard],
    "review-instructions": [],
    "run-details": [detailsSlot],
    trials: [],
    similar: similarSlot === null ? [] : [similarSlot],
    evidence: [],
    files: [filesCard],
    "stored-report": [renderStoredReport(manifestPath, stored)],
    provenance: [provenance.card],
  };
  if (canReuseSummary && bootRun !== null) {
    for (const stale of bootRun.tailSlots) {
      stale.remove();
    }
  }
  for (const key of RUN_PAGE_ORDER) {
    for (const card of cards[key]) {
      if (canReuseSummary && key === "summary") {
        continue;
      }
      detailEl.appendChild(card);
    }
    if (key === "summary" && !switchEl.hidden) {
      detailEl.appendChild(switchEl);
    }
  }
  await Promise.all(pending);
}

// Print layout: nobody will click, so everything collapsed opens, the
// evaluator panels all show, and what only a tooltip says (file paths, whole
// digests) is written out as print-only text. Print CSS hides the controls.
// The build-time prerender runs this too, so the saved page holds the text.
function expandForPrint(): void {
  // Safe to run again (a view that reports late closes its fields).
  document.documentElement.dataset.printExpanded = "true";
  for (const details of detailEl.querySelectorAll("details")) {
    details.removeAttribute("name");
    details.open = true;
  }
  for (const panel of detailEl.querySelectorAll<HTMLElement>(".eval-tabpanel")) {
    panel.hidden = false;
  }
  for (const el of detailEl.querySelectorAll<HTMLElement>(".file-item > a[title], .evaluator-evidence li > [title], .meta-table td > :is(a, span)[title]:not(.short-id), .lossless-path[title], .review-instructions-title > a[title], .evaluator-output-link[title]")) {
    if (el.nextElementSibling?.classList.contains("print-path")) {
      continue;
    }
    const path = document.createElement("span");
    path.className = "print-only print-path";
    path.textContent = el.title.split("\n")[0];
    el.after(path);
  }
  for (const el of detailEl.querySelectorAll<HTMLElement>(".short-id .stored-id[title]:not(.print-full)")) {
    if (el.nextElementSibling?.classList.contains("print-full")) {
      continue;
    }
    const full = document.createElement("span");
    full.className = "print-only stored-id print-full";
    full.textContent = el.title;
    el.after(full);
  }
  for (const link of detailEl.querySelectorAll<HTMLAnchorElement>("a[href]")) {
    const href = link.getAttribute("href") || "";
    // In-report files already print their stored path; external links print their URL.
    if (!href.startsWith("#") && !link.nextElementSibling?.classList.contains("print-path")) {
      link.dataset.printUrl = link.href;
    }
  }
}

window.addEventListener("beforeprint", expandForPrint);

// The label rules, for the CI step that writes print/index.html in this page
// (tools/printable/index-page.mjs), so that page uses the viewer's words.
(window as unknown as { livingproofLabels: unknown }).livingproofLabels = Object.freeze({
  scenarioLabel,
  scenarioText,
  runDates,
});

let currentRouteToken = 0;

function consumeBootResult(): BootResult | null {
  const win = window as unknown as { __lpBootResult?: BootResult };
  const result = win.__lpBootResult ?? null;
  win.__lpBootResult = undefined;
  return result;
}

async function loadRun(entry: any, button: HTMLButtonElement | null, routeToken?: number): Promise<void> {
  const stale = (): boolean => routeToken !== undefined && routeToken !== currentRouteToken;
  activeEvaluators = null;
  delete document.documentElement.dataset.runReady;
  delete document.documentElement.dataset.runFailed;
  for (const btn of listEl.querySelectorAll<HTMLButtonElement>(".run-button")) {
    btn.removeAttribute("aria-current");
  }
  if (button !== null) {
    button.setAttribute("aria-current", "true");
  }
  const entryProblem = files.entryProblem(entry);
  if (entryProblem) {
    showDetailMessage("Cannot show run: " + entryProblem);
    document.documentElement.dataset.runFailed = String(entry.id);
    return;
  }
  const url = files.manifestUrl(entry);
  const boot = consumeBootResult();
  const bootRun =
    boot &&
    boot.route === "run" &&
    boot.entryId === entry.id &&
    boot.hash === window.location.hash &&
    detailEl.contains(boot.summaryCard)
      ? boot
      : null;
  if (bootRun === null) {
    showDetailMessage("Loading " + entry.manifest + "…");
  }
  try {
    let stored: string;
    let run: any;
    if (bootRun !== null) {
      stored = bootRun.stored;
      run = bootRun.run;
    } else {
      stored = await fetchRunText(url);
      if (stale()) {
        return;
      }
      run = JSON.parse(stored);
    }
    const cacheCandidate = run !== null && typeof run === "object" && !Array.isArray(run);
    if (cacheCandidate) {
      runJsonCache.set(url, run);
    }
    const schemaCheck = loadSchema();
    await renderRunDetail(entry, run, stored, bootRun, routeToken);
    if (stale()) {
      return;
    }
    const problem = files.formatProblem(await schemaCheck, run);
    if (stale()) {
      return;
    }
    if (problem) {
      if (cacheCandidate) {
        runJsonCache.delete(url);
      }
      throw new Error(problem);
    }
    if (window.matchMedia("print").matches) {
      expandForPrint();
    }
    // A signal for the build-time prerender: this run's page is drawn.
    document.documentElement.dataset.runReady = String(entry.id);
  } catch (err) {
    if (stale()) {
      return;
    }
    activeEvaluators = null;
    showDetailMessage("Failed to load run: " + (err as Error).message);
    document.documentElement.dataset.runFailed = String(entry.id);
  }
}

// Run history page. It shows when index.json lists more than one run and the
// page fragment does not name a run. The rows use the index entry and each
// run's stored evaluator verdicts. No verdict is worked out here.
const headerTitleEl = document.querySelector(".page-header h1") as HTMLElement | null;
const headerSubtitleEl = document.querySelector(".page-header .subtitle") as HTMLElement | null;
const siteNavEl = document.querySelector(".site-nav") as HTMLElement | null;
const origHeader = (window as unknown as { __lpOrigHeader?: { title: string; subtitle: string } }).__lpOrigHeader;
const reportTitle = origHeader ? origHeader.title : headerTitleEl ? headerTitleEl.textContent || "" : "";
const reportSubtitle = origHeader ? origHeader.subtitle : headerSubtitleEl ? headerSubtitleEl.textContent || "" : "";
const HISTORY_TITLE = "Run history";
const HISTORY_SUBTITLE =
  "Every run these results hold, newest first, across scenarios. Find a run here, or pick a scenario to compare its runs.";

const COMPARE_TITLE = "Compare runs";
const COMPARE_SUBTITLE =
  "Past runs of one scenario, side by side. Runs of the same scenario are similar runs; a \u00d710 or \u00d720 chip tells repeat variants apart.";

let historyEntries: any[] = [];
// The history's limit when index.json says more runs exist beyond it, else null.
let historyLimit: number | null = null;

// Under a cut-off history, a count drawn from it says where it comes from.
function cappedNote(): HTMLElement | null {
  if (historyLimit === null) {
    return null;
  }
  const note = document.createElement("p");
  note.className = "history-cap-note";
  note.textContent = "Counted from the latest " + runCountText(historyEntries.length) + "; more runs are available.";
  return note;
}
let historyItems: { id: string; entry: any; run: any }[] = [];
let historyPromise: Promise<HistoryData> | null = null;

interface HistoryData {
  runs: HistoryRun[];
  titles: Map<string, string>;
  worldTitles: Map<string, string>;
  // True while only index.json is read: the rows show, the marks are pending.
  loading?: boolean;
  loadError?: string | null;
}

function navCrumb(text: string, href: string | null): void {
  if (!siteNavEl) {
    return;
  }
  const sep = document.createElement("span");
  sep.className = "site-nav-sep history-crumb";
  sep.setAttribute("aria-hidden", "true");
  sep.textContent = "/";
  siteNavEl.appendChild(sep);
  if (href === null) {
    const here = document.createElement("span");
    here.className = "site-nav-here history-crumb";
    here.setAttribute("aria-current", "page");
    here.textContent = text;
    siteNavEl.appendChild(here);
    return;
  }
  const link = document.createElement("a");
  link.className = "history-crumb";
  link.href = href;
  link.textContent = text;
  siteNavEl.appendChild(link);
}

function setHeader(view: "history" | "run" | "compare"): void {
  const heading = view === "history" ? HISTORY_TITLE : view === "compare" ? COMPARE_TITLE : reportTitle;
  const subtitle = view === "history" ? HISTORY_SUBTITLE : view === "compare" ? COMPARE_SUBTITLE : reportSubtitle;
  if (headerTitleEl) {
    headerTitleEl.textContent = heading;
  }
  if (headerSubtitleEl) {
    headerSubtitleEl.textContent = subtitle;
  }
  document.title = view === "run" ? reportTitle : heading + " · Living Proof Labs";
  if (!siteNavEl) {
    return;
  }
  for (const added of siteNavEl.querySelectorAll(".history-crumb")) {
    added.remove();
  }
  if (view === "history") {
    navCrumb(HISTORY_TITLE, null);
    return;
  }
  navCrumb(HISTORY_TITLE, "#history");
  if (view === "compare") {
    navCrumb("Compare", null);
  }
}

async function fetchStoredRun(entry: any): Promise<{ run: any | null; error: string | null; skipped?: boolean; cached?: boolean }> {
  if (files.entryProblem(entry)) {
    return { run: null, error: null, skipped: true };
  }
  const url = files.manifestUrl(entry);
  if (runJsonCache.has(url)) {
    return { run: runJsonCache.get(url), error: null, cached: true };
  }
  try {
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) {
      return { run: null, error: "HTTP " + response.status };
    }
    const run = await response.json();
    if (run === null || typeof run !== "object" || Array.isArray(run)) {
      return { run: null, error: "Invalid run file" };
    }
    runJsonCache.set(url, run);
    return { run: run, error: null };
  } catch (err) {
    return { run: null, error: (err as Error)?.message || "Failed to fetch" };
  }
}

// The evaluator's stored title for the legend, read from its newest result.
async function evaluatorTitle(id: string, ordered: { entry: any; run: any }[]): Promise<string> {
  for (const { entry, run } of ordered) {
    if (run === null) {
      continue;
    }
    const evaluator = (run.evaluators || []).find((item: any) => item && item.id === id);
    if (!evaluator) {
      continue;
    }
    for (const artifact of files.evaluatorResults(run, evaluator.id)) {
      try {
        const result = await fetchJsonCached(files.artifactUrl(entry, artifact));
        return evaluatorCard(evaluator, result).title;
      } catch {
        // The id below stands in for a title that cannot be read.
      }
    }
    return evaluatorCard(evaluator, null).title;
  }
  return id;
}

// The world's stored human title: prefer world.title already on index.json or
// run.json, otherwise one cached fetch of the stored x-world document per
// distinct world.id, falling back to deterministic humanization of world.id.
async function worldTitleFor(
  worldId: string,
  runs: readonly HistoryRun[],
  ordered: { entry: any; run: any }[],
): Promise<string> {
  for (const run of runs) {
    if (run.worldId === worldId && run.worldTitle !== null) {
      return run.worldTitle;
    }
  }
  for (let index = 0; index < ordered.length; index += 1) {
    const historyItem = runs[index];
    const { entry, run } = ordered[index];
    if (historyItem?.worldId !== worldId || run === null) {
      continue;
    }
    const artifact = files.findArtifacts(run, { role: EXT_WORLD })[0] ?? null;
    if (artifact === null) {
      continue;
    }
    try {
      const doc = await fetchJsonCached(files.artifactUrl(entry, artifact));
      const rawTitle = doc !== null && typeof doc === "object" ? (doc as { title?: unknown }).title : null;
      if (typeof rawTitle === "string" && rawTitle.trim() !== "") {
        return rawTitle.trim();
      }
    } catch {
      // Fall back to deterministic humanization below.
    }
    break;
  }
  return humanWorldTitle(worldId);
}

function loadHistory(): Promise<HistoryData> {
  if (historyPromise === null) {
    historyPromise = (async function () {
      const loaded = await Promise.all(
        historyEntries.map(async function (entry) {
          const fetched = await fetchStoredRun(entry);
          return {
            entry: entry,
            run: fetched.run,
            error: fetched.error,
            skipped: Boolean(fetched.skipped),
            cached: Boolean(fetched.cached),
          };
        }),
      );
      const network = loaded.filter((item) => !item.skipped && !item.cached);
      const networkFailed = network.filter((item) => item.run === null);
      const loadError =
        network.length > 0 && networkFailed.length === network.length
          ? networkFailed[0].error || "Failed to fetch"
          : null;
      if (loadError !== null) {
        historyPromise = null;
      }
      const ordered = newestFirst(
        loaded.map(function (item) {
          return { id: typeof item.entry.id === "string" ? item.entry.id : "", entry: item.entry, run: item.run };
        }),
      );
      historyItems = ordered;
      const runs = ordered.map((item) => historyRun(item.entry, item.run));
      const ids = markOrder(runs);
      const distinctWorldIds: string[] = [];
      for (const item of trialNames(runs)) {
        const worldId = item.latest.worldId;
        if (worldId !== null && !distinctWorldIds.includes(worldId)) {
          distinctWorldIds.push(worldId);
        }
      }
      const [titlePairs, worldTitlePairs] = await Promise.all([
        Promise.all(
          ids.map(async function (id): Promise<[string, string]> {
            return [id, await evaluatorTitle(id, ordered)];
          }),
        ),
        Promise.all(
          distinctWorldIds.map(async function (worldId): Promise<[string, string]> {
            return [worldId, await worldTitleFor(worldId, runs, ordered)];
          }),
        ),
      ]);
      const titles = new Map<string, string>(titlePairs);
      const worldTitles = new Map<string, string>(worldTitlePairs);
      return { runs: runs, titles: titles, worldTitles: worldTitles, loadError: loadError };
    })();
  }
  return historyPromise;
}

function trialNameNode(name: string | null, fallback: string): HTMLSpanElement {
  const span = document.createElement("span");
  span.className = "trial-name";
  if (name === null) {
    span.appendChild(storedId(fallback));
    return span;
  }
  const parts = trialNameParts(name);
  span.appendChild(document.createTextNode(parts.stem));
  if (parts.suffix !== null) {
    const suffix = document.createElement("span");
    suffix.className = "trial-suffix";
    suffix.textContent = parts.suffix;
    span.appendChild(suffix);
  }
  return span;
}

// A trial name for a reader: the scenario in words, the repeat chip, and the
// stored name in the tooltip.
function scenarioNode(name: string): HTMLSpanElement {
  const label = scenarioLabel(name);
  const span = document.createElement("span");
  span.className = "trial-name scenario-name";
  span.title = name;
  span.appendChild(document.createTextNode(label.words));
  if (label.chip !== null) {
    const chip = document.createElement("span");
    chip.className = "repeat-chip";
    chip.textContent = label.chip;
    span.appendChild(document.createTextNode(" "));
    span.appendChild(chip);
  }
  return span;
}

function historyMark(verdict: string | null, label: string): HTMLSpanElement {
  const mark = document.createElement("span");
  mark.className = "history-mark eval-pip " + verdictPipClass(verdict);
  mark.setAttribute("role", "img");
  mark.setAttribute("aria-label", label);
  mark.title = label;
  mark.appendChild(pipGlyph(verdict));
  return mark;
}

function marksNode(run: HistoryRun, titles: Map<string, string>, loading = false): HTMLSpanElement {
  const marks = document.createElement("span");
  marks.className = "history-marks";
  if (loading) {
    marks.classList.add("is-loading");
    const skeleton = document.createElement("span");
    skeleton.className = "mark-skeleton";
    skeleton.setAttribute("aria-hidden", "true");
    marks.appendChild(skeleton);
    return marks;
  }
  if (run.marks === null) {
    marks.classList.add("is-missing");
    marks.textContent = "Run file not read";
    return marks;
  }
  for (const mark of run.marks) {
    if (!showsVerdictMark(mark.verdict, mark.participation)) {
      continue;
    }
    const title = titles.get(mark.id) || mark.id;
    marks.appendChild(historyMark(mark.verdict, title + ": " + (mark.verdict || "UNKNOWN")));
  }
  return marks;
}

function storedTimeNode(className: string, iso: string | null, shown: string | null): HTMLElement {
  if (iso === null || shown === null) {
    const missing = document.createElement("span");
    missing.className = className + " is-missing";
    missing.textContent = iso === null ? "Time not recorded" : iso;
    return missing;
  }
  const time = document.createElement("time");
  time.className = className;
  time.dateTime = iso;
  time.title = iso;
  time.textContent = shown;
  return time;
}

function openWorldsStorageKey(): string {
  try {
    return "livingproof.history.openWorlds:" + window.location.pathname;
  } catch {
    return "livingproof.history.openWorlds";
  }
}

function readOpenWorlds(): Set<string> {
  try {
    const raw = window.sessionStorage.getItem(openWorldsStorageKey());
    if (!raw) {
      return new Set();
    }
    const open = new Set<string>();
    for (const part of raw.split("\n")) {
      if (part !== "") {
        open.add(decodeURIComponent(part));
      }
    }
    return open;
  } catch {
    // sessionStorage may be unavailable in private or sandboxed contexts.
  }
  return new Set();
}

function writeOpenWorlds(openKeys: Set<string>): void {
  try {
    const encoded = [...openKeys].map((key) => encodeURIComponent(key)).join("\n");
    window.sessionStorage.setItem(openWorldsStorageKey(), encoded);
  } catch {
    // Fail gracefully when sessionStorage is unavailable.
  }
}

function worldChevron(): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "world-chevron");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "2");
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("stroke-linejoin", "round");
  path.setAttribute("d", "M6 3.5 10.5 8 6 12.5");
  svg.appendChild(path);
  return svg;
}

function renderRollupItem(entry: VerdictCount): HTMLSpanElement {
  const item = document.createElement("span");
  item.className = "world-rollup-item" + (entry.count === 0 ? " is-zero" : "");
  const pip = document.createElement("span");
  pip.className = "eval-pip " + verdictPipClass(entry.verdict);
  pip.setAttribute("aria-hidden", "true");
  pip.appendChild(pipGlyph(entry.verdict));
  item.appendChild(pip);
  const text = document.createElement("span");
  text.textContent = String(entry.count) + " " + entry.label;
  item.appendChild(text);
  return item;
}

function renderTrialRow(item: TrialName, data: HistoryData): HTMLLIElement {
  const row = document.createElement("li");
  row.className = "trial-name-row";
  const cell = document.createElement("div");
  cell.className = "trial-name-cell";
  cell.appendChild(scenarioNode(item.name));
  const meta = document.createElement("span");
  meta.className = "trial-meta";
  const latestDay = storedDayText(item.latest.startedAt);
  meta.textContent = runCountText(item.count) + (latestDay ? " · latest " + latestDay : "");
  cell.appendChild(meta);
  row.appendChild(cell);
  const marks = marksNode(item.latest, data.titles, data.loading === true);
  marks.setAttribute("aria-label", "Latest run");
  marks.setAttribute("role", "group");
  row.appendChild(marks);
  const link = document.createElement("a");
  link.className = "compare-link";
  link.href = compareHref(item.name);
  link.textContent = "Compare runs";
  link.title = item.name;
  link.setAttribute("aria-label", "Compare runs of " + scenarioText(item.name));
  row.appendChild(link);
  return row;
}

function renderTrialNames(data: HistoryData): HTMLElement {
  const names = trialNames(data.runs);
  const groups = worldGroups(names, data.worldTitles);
  const grouped = shouldGroupByWorld(groups);

  const section = document.createElement("section");
  section.className = "card history-names";
  const heading = document.createElement("h2");
  heading.textContent = "Scenarios";

  const detailsList: { key: string; details: HTMLDetailsElement }[] = [];
  const openWorlds = grouped ? readOpenWorlds() : new Set<string>();

  if (grouped) {
    const head = document.createElement("div");
    head.className = "scenarios-head";
    head.appendChild(heading);
    const controls = document.createElement("div");
    controls.className = "world-controls";
    const expandBtn = document.createElement("button");
    expandBtn.type = "button";
    expandBtn.className = "world-control-btn";
    expandBtn.textContent = "Expand all";
    expandBtn.addEventListener("click", function () {
      for (const entry of detailsList) {
        entry.details.open = true;
        openWorlds.add(entry.key);
      }
      writeOpenWorlds(openWorlds);
    });
    const collapseBtn = document.createElement("button");
    collapseBtn.type = "button";
    collapseBtn.className = "world-control-btn";
    collapseBtn.textContent = "Collapse all";
    collapseBtn.addEventListener("click", function () {
      for (const entry of detailsList) {
        entry.details.open = false;
        openWorlds.delete(entry.key);
      }
      writeOpenWorlds(openWorlds);
    });
    controls.appendChild(expandBtn);
    controls.appendChild(collapseBtn);
    head.appendChild(controls);
    section.appendChild(head);
  } else {
    section.appendChild(heading);
  }

  const days = data.runs.map((run) => storedDayText(run.startedAt)).filter((day) => day !== null);
  const span = document.createElement("p");
  span.className = "history-span";
  let spanText = historyCountText(data.runs.length, historyLimit);
  if (grouped) {
    spanText += ", " + scenarioCountText(names.length) + " in " + String(groups.length) + " worlds";
  }
  if (days.length > 0) {
    const newest = days[0] as string;
    const oldest = days[days.length - 1] as string;
    spanText += newest === oldest ? ", " + newest : ", " + oldest + " to " + newest;
  }
  span.textContent = spanText;
  section.appendChild(span);

  if (!grouped) {
    const list = document.createElement("ul");
    list.className = "trial-names";
    for (const item of names) {
      list.appendChild(renderTrialRow(item, data));
    }
    section.appendChild(list);
    return section;
  }

  const container = document.createElement("div");
  container.className = "world-groups";
  for (const group of groups) {
    const key = worldStorageKey(group.worldId);
    const details = document.createElement("details");
    details.className = "world-group";
    details.dataset.worldId = key;
    if (openWorlds.has(key)) {
      details.open = true;
    }

    const summary = document.createElement("summary");
    summary.className = "world-summary";
    summary.appendChild(worldChevron());

    const main = document.createElement("span");
    main.className = "world-summary-main";
    const title = document.createElement("span");
    title.className = "world-title";
    title.textContent = group.title;
    if (group.worldId !== null) {
      title.title = group.worldId;
    }
    main.appendChild(title);
    const counts = document.createElement("span");
    counts.className = "world-counts";
    counts.textContent = scenarioCountText(group.trials.length) + " · " + runCountText(group.runCount);
    main.appendChild(counts);
    summary.appendChild(main);

    const rollup = document.createElement("span");
    rollup.className = "world-rollup";
    const rollupLabel = document.createElement("span");
    rollupLabel.className = "world-rollup-label";
    rollupLabel.textContent = "Latest run per scenario";
    rollup.appendChild(rollupLabel);
    const rollupCounts = document.createElement("span");
    rollupCounts.className = "world-rollup-counts";
    for (const entry of group.rollup) {
      rollupCounts.appendChild(renderRollupItem(entry));
    }
    rollup.appendChild(rollupCounts);
    summary.appendChild(rollup);

    details.appendChild(summary);

    const list = document.createElement("ul");
    list.className = "trial-names world-trial-names";
    for (const item of group.trials) {
      list.appendChild(renderTrialRow(item, data));
    }
    details.appendChild(list);

    details.addEventListener("toggle", function () {
      if (details.open) {
        openWorlds.add(key);
      } else {
        openWorlds.delete(key);
      }
      writeOpenWorlds(openWorlds);
    });

    detailsList.push({ key: key, details: details });
    container.appendChild(details);
  }
  section.appendChild(container);
  return section;
}

function renderLegend(data: HistoryData): HTMLElement {
  const legend = document.createElement("p");
  legend.className = "history-legend";
  const states: [string, string][] = [
    ["PASS", "passed"],
    ["FAIL", "failed"],
    ["INCONCLUSIVE", "inconclusive"],
  ];
  for (const [verdict, label] of states) {
    const item = document.createElement("span");
    item.className = "legend-item";
    const mark = historyMark(verdict, label);
    mark.removeAttribute("role");
    mark.removeAttribute("aria-label");
    mark.removeAttribute("title");
    mark.setAttribute("aria-hidden", "true");
    item.appendChild(mark);
    item.appendChild(document.createTextNode(" " + label));
    legend.appendChild(item);
  }
  const order = markOrder(data.runs).map((id) => data.titles.get(id) || id);
  if (order.length > 0) {
    const note = document.createElement("span");
    note.className = "legend-note";
    note.textContent =
      order.length === 1
        ? "One mark per evaluator: " + order[0] + "."
        : "One mark per evaluator: " + order.slice(0, -1).join(", ") + ", then " + order[order.length - 1] + ".";
    legend.appendChild(note);
  }
  return legend;
}

function renderRunRows(container: HTMLElement, runs: HistoryRun[], data: HistoryData, query: string): void {
  while (container.firstChild) {
    container.removeChild(container.firstChild);
  }
  if (runs.length === 0) {
    addText(container, "history-empty", "No runs match \u201c" + query.trim() + "\u201d.");
    return;
  }
  const datesCache = new Map<string, Map<string, RunDate>>();
  // Dates are named among ALL stored runs of the same trial name, so a run
  // that shares its date with another run is told apart by time even when a
  // filter hides the other one.
  const datesFor = (name: string): Map<string, RunDate> => {
    let found = datesCache.get(name);
    if (found === undefined) {
      found = runDates(data.runs.filter((item) => item.trial === name));
      datesCache.set(name, found);
    }
    return found;
  };
  for (const group of dayGroups(runs, storedDayText)) {
    const heading = document.createElement("h3");
    heading.className = "history-day";
    heading.textContent = group.day === null ? "Time not recorded" : group.day;
    container.appendChild(heading);
    const list = document.createElement("ul");
    list.className = "history-list";
    for (const run of group.runs) {
      const row = document.createElement("li");
      row.className = "history-row";
      row.appendChild(storedTimeNode("history-time", run.startedAt, storedClockText(run.startedAt)));
      row.appendChild(run.trial === null ? trialNameNode(null, run.id) : scenarioNode(run.trial));
      row.appendChild(marksNode(run, data.titles, data.loading === true));
      const verdict = badge(run.verdict);
      verdict.classList.add("history-verdict");
      row.appendChild(verdict);
      const link = document.createElement("a");
      link.className = "view-report";
      link.href = runHref(run.id);
      link.textContent = "View report";
      const printable = printableIds.has(run.id) ? document.createElement("a") : null;
      if (printable !== null) {
        printable.className = "printable-link history-printable";
        printable.href = "print/" + encodeURIComponent(run.id) + "/";
        printable.textContent = "Printable";
      }
      const dated = run.trial === null ? undefined : datesFor(run.trial).get(run.id);
      link.setAttribute(
        "aria-label",
        "View report: " + (run.trial === null ? run.id : scenarioText(run.trial)) + (dated ? ", " + dated.label : ""),
      );
      row.appendChild(link);
      if (printable !== null) {
        printable.setAttribute("aria-label", "Printable version: " + (run.trial === null ? run.id : scenarioText(run.trial)) + (dated ? ", " + dated.label : ""));
        row.appendChild(printable);
      }
      list.appendChild(row);
    }
    container.appendChild(list);
  }
}

function renderAllRuns(data: HistoryData): HTMLElement {
  const section = sectionCard("All runs, newest first");
  section.classList.add("history-runs");
  const find = document.createElement("div");
  find.className = "history-find";
  const label = document.createElement("label");
  label.htmlFor = "history-filter";
  label.textContent = "Find a run";
  const input = document.createElement("input");
  input.type = "search";
  input.id = "history-filter";
  const sample = trialNames(data.runs).slice(-1)[0];
  input.placeholder = "Scenario, e.g. " + (sample === undefined ? "out and back" : scenarioLabel(sample.name).words.toLowerCase());
  input.autocomplete = "off";
  const count = document.createElement("output");
  count.className = "history-count";
  count.htmlFor.add("history-filter");
  count.setAttribute("aria-live", "polite");
  find.appendChild(label);
  find.appendChild(input);
  find.appendChild(count);
  section.appendChild(find);
  section.appendChild(renderLegend(data));
  const days = document.createElement("div");
  days.className = "history-days";
  section.appendChild(days);
  function update(): void {
    const shown = filterRuns(data.runs, input.value);
    // Unfiltered, the count is the whole list, so it says when the list is cut off.
    count.textContent = input.value.trim() === "" ? historyCountText(shown.length, historyLimit) : runCountText(shown.length);
    renderRunRows(days, shown, data, input.value);
  }
  input.addEventListener("input", update);
  update();
  return section;
}

// Printable pages (print/<run-id>/index.html) are written by an optional CI
// step after assembly, which lists them last in print/index.json and adds a
// rel="alternate" link to index.html only after writing print/. A report
// assembled without that step has neither, so the viewer skips fetching
// print/index.json and shows no Printable links rather than sending a 404 or
// showing links that lead nowhere.
let printableIds = new Set<string>();
let printablePromise: Promise<Set<string>> | null = null;

function printableRuns(): Promise<Set<string>> {
  if (printablePromise === null) {
    printablePromise = (async function (): Promise<Set<string>> {
      if (
        document.querySelector(
          'link[rel="alternate"][type="text/html"][href="print/"][data-printable-step]',
        ) === null
      ) {
        return printableIds;
      }
      try {
        const response = await fetch("print/index.json", { cache: "no-store" });
        if (response.ok) {
          const listed = await response.json();
          if (listed && Array.isArray(listed.runs)) {
            printableIds = new Set(listed.runs.filter((id: unknown) => typeof id === "string"));
          }
        }
      } catch {
        // No list: no links.
      }
      return printableIds;
    })();
  }
  return printablePromise;
}

// The rows come from index.json alone, so they show at once. The evaluator
// marks need each run's run.json: they hold a place until those are read,
// then both cards are drawn again, keeping what the reader typed.
async function renderHistory(): Promise<void> {
  delete document.documentElement.dataset.historyReady;
  delete document.documentElement.dataset.historyFailed;
  enableWebFont();
  const boot = consumeBootResult();
  const bootHistory =
    boot &&
    boot.route === "history" &&
    boot.hash === window.location.hash &&
    detailEl.contains(boot.namesCard) &&
    detailEl.contains(boot.allCard)
      ? boot
      : null;
  let names: HTMLElement;
  let all: HTMLElement;
  let early: HistoryData | null = null;
  if (bootHistory !== null) {
    names = bootHistory.namesCard;
    all = bootHistory.allCard;
  } else {
    clear(detailEl);
    early = {
      runs: newestFirst(historyEntries.map((entry) => historyRun(entry, null))),
      titles: new Map(),
      worldTitles: new Map(),
      loading: true,
    };
    names = renderTrialNames(early);
    all = renderAllRuns(early);
    names.setAttribute("aria-busy", "true");
    all.setAttribute("aria-busy", "true");
    all.insertBefore(loadingSlot("Loading evaluator marks…", "history-loading", false), all.children[1] || null);
    detailEl.appendChild(names);
    detailEl.appendChild(all);
  }
  try {
    const data = await loadHistory();
    await printableRuns();
    if (!names.isConnected || !all.isConnected) {
      return;
    }
    if (data.loadError) {
      throw new Error(data.loadError);
    }
    const oldInput = all.querySelector<HTMLInputElement>("input[type=search]");
    const query = oldInput === null ? "" : oldInput.value;
    const focused = oldInput !== null && document.activeElement === oldInput;
    const selStart = focused && oldInput !== null ? oldInput.selectionStart : null;
    const selEnd = focused && oldInput !== null ? oldInput.selectionEnd : null;
    const fullNames = renderTrialNames(data);
    const fullAll = renderAllRuns(data);
    names.replaceWith(fullNames);
    all.replaceWith(fullAll);
    const input = fullAll.querySelector<HTMLInputElement>("input[type=search]");
    if (input !== null && query !== "") {
      input.value = query;
      input.dispatchEvent(new Event("input"));
    }
    if (input !== null && focused) {
      input.focus();
      if (selStart !== null && selEnd !== null) {
        try {
          input.setSelectionRange(selStart, selEnd);
        } catch {
          // Input types that disallow setSelectionRange keep end focus.
        }
      }
    }
    // A signal for tests and tools: the history is drawn with its marks.
    document.documentElement.dataset.historyReady = "true";
  } catch (err) {
    if (!names.isConnected || !all.isConnected) {
      return;
    }
    if (bootHistory !== null) {
      bootHistory.historyState.failed = true;
    }
    if (early !== null) {
      early.loading = false;
    }
    names.removeAttribute("aria-busy");
    all.removeAttribute("aria-busy");
    for (const card of [names, all]) {
      for (const marks of card.querySelectorAll<HTMLElement>(".history-marks.is-loading")) {
        marks.classList.remove("is-loading");
        marks.classList.add("is-missing");
        marks.removeAttribute("aria-hidden");
        marks.textContent = "Run file not read";
      }
    }
    const msg = "Could not load evaluator marks: " + ((err as Error)?.message || "Unexpected error");
    const errEl = document.createElement("p");
    errEl.className = "evaluator-error";
    errEl.textContent = msg;
    const slot = all.querySelector(".history-loading");
    if (slot) {
      slot.replaceWith(errEl);
    } else {
      all.insertBefore(errEl, all.children[1] || null);
    }
    document.documentElement.dataset.historyFailed = "true";
  }
}

// Compare runs: one trial name's runs. Findings come from each run's stored
// evaluator results, read once and kept for the page's life.
const findingsCache = new Map<string, Promise<number | null>>();

async function storedFindings(entry: any, run: any): Promise<number | null> {
  if (run === null) {
    return null;
  }
  const artifacts: { evaluator: any; artifact: any }[] = [];
  for (const evaluator of run.evaluators || []) {
    for (const artifact of files.evaluatorResults(run, evaluator && evaluator.id)) {
      artifacts.push({ evaluator, artifact });
    }
  }
  if (artifacts.length === 0) {
    return 0;
  }
  const loads = await Promise.all(
    artifacts.map(async function ({ evaluator, artifact }): Promise<{ findings: number; loaded: boolean }> {
      try {
        const result = await fetchJsonCached(files.artifactUrl(entry, artifact));
        return { findings: evaluatorCard(evaluator, result).findings.length, loaded: true };
      } catch {
        return { findings: 0, loaded: false };
      }
    }),
  );
  const counted = countedFindings(loads);
  return counted.loaded ? counted.findings : null;
}

function findingsFor(id: string): Promise<number | null> {
  let cached = findingsCache.get(id);
  if (!cached) {
    const item = historyItems.find((candidate) => candidate.id === id);
    cached = item ? storedFindings(item.entry, item.run) : Promise.resolve(null);
    findingsCache.set(id, cached);
  }
  return cached;
}

function findingsText(count: number): string {
  return count === 1 ? "1 finding" : String(count) + " findings";
}

function compareStat(label: string, value: Node | string, sub: string | null): HTMLElement {
  const stat = document.createElement("div");
  stat.className = "compare-stat";
  addText(stat, "compare-stat-label", label);
  const shown = document.createElement("p");
  shown.className = "compare-stat-value";
  if (typeof value === "string") {
    shown.textContent = value;
  } else {
    shown.appendChild(value);
  }
  stat.appendChild(shown);
  if (sub !== null) {
    addText(stat, "compare-stat-sub", sub);
  }
  return stat;
}

function subHeading(text: string): HTMLHeadingElement {
  const heading = document.createElement("h3");
  heading.className = "compare-subhead";
  heading.textContent = text;
  return heading;
}

function trendSvg(points: TrendPoint[], measure: "trial-time" | "findings"): SVGSVGElement {
  const width = 320;
  const height = 96;
  const pad = 8;
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 " + width + " " + height);
  svg.setAttribute("class", "trend-svg");
  svg.setAttribute("role", "img");
  const values = points.map((point) => point.value).filter((value): value is number => value !== null);
  const label = measure === "trial-time" ? "Trial time" : "Findings";
  const described = points.map((point) =>
    point.value === null
      ? "not recorded"
      : measure === "trial-time"
        ? (durationText(point.value) as string)
        : String(point.value),
  );
  svg.setAttribute("aria-label", label + " per run, oldest to latest: " + described.join(", ") + ".");
  if (values.length === 0) {
    return svg;
  }
  const low = Math.min(...values);
  const high = Math.max(...values);
  const step = points.length > 1 ? (width - pad * 2) / (points.length - 1) : 0;
  const x = (index: number): number => (points.length > 1 ? pad + index * step : width / 2);
  const y = (value: number): number =>
    high === low ? height / 2 : height - pad - ((value - low) / (high - low)) * (height - pad * 2);
  let segment: string[] = [];
  const flush = (): void => {
    if (segment.length > 1) {
      const line = document.createElementNS(SVG_NS, "polyline");
      line.setAttribute("points", segment.join(" "));
      line.setAttribute("class", "trend-line");
      svg.appendChild(line);
    }
    segment = [];
  };
  points.forEach((point, index) => {
    if (point.value === null) {
      flush();
      return;
    }
    segment.push(x(index).toFixed(1) + "," + y(point.value).toFixed(1));
  });
  flush();
  points.forEach((point, index) => {
    if (point.value === null) {
      return;
    }
    const dot = document.createElementNS(SVG_NS, "circle");
    dot.setAttribute("cx", x(index).toFixed(1));
    dot.setAttribute("cy", y(point.value).toFixed(1));
    dot.setAttribute("r", index === points.length - 1 ? "4" : "3");
    const kind = point.failed ? "trend-dot is-failed" : index === points.length - 1 ? "trend-dot is-latest" : "trend-dot";
    dot.setAttribute("class", kind);
    svg.appendChild(dot);
  });
  return svg;
}

function renderTrend(
  rows: CompareRow[],
  loading: "runs" | "findings" | false = false,
  trendState: { measure: "trial-time" | "findings" } = { measure: "trial-time" },
): HTMLElement {
  const block = document.createElement("div");
  block.className = "compare-trend";
  const top = document.createElement("div");
  top.className = "compare-trend-top";
  top.appendChild(subHeading("Trend"));
  const toggle = document.createElement("div");
  toggle.className = "trend-toggle";
  toggle.setAttribute("role", "group");
  toggle.setAttribute("aria-label", "Trend measure");
  top.appendChild(toggle);
  block.appendChild(top);
  const chart = document.createElement("div");
  chart.className = "trend-chart";
  block.appendChild(chart);
  const caption = document.createElement("p");
  caption.className = "trend-caption";
  block.appendChild(caption);
  const buttons: HTMLButtonElement[] = [];
  const measures: ["trial-time" | "findings", string][] = [
    ["trial-time", "Trial time"],
    ["findings", "Findings"],
  ];
  function show(measure: "trial-time" | "findings"): void {
    trendState.measure = measure;
    for (const button of buttons) {
      button.setAttribute("aria-pressed", button.dataset.measure === measure ? "true" : "false");
    }
    while (chart.firstChild) {
      chart.removeChild(chart.firstChild);
    }
    if (loading === "runs" || (loading === "findings" && measure === "findings")) {
      chart.appendChild(loadingSlot("Loading trend…", "trend-loading", false));
      caption.textContent = "";
      return;
    }
    const points = trendPoints(rows, measure);
    chart.appendChild(trendSvg(points, measure));
    const what = measure === "trial-time" ? "Trial time" : "Findings";
    caption.textContent =
      what + " per run, oldest \u2192 latest. Red dots are runs whose stored verdict is FAIL.";
  }
  for (const [measure, label] of measures) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "trend-option";
    button.dataset.measure = measure;
    button.textContent = label;
    button.addEventListener("click", () => show(measure));
    buttons.push(button);
    toggle.appendChild(button);
  }
  show(trendState.measure);
  return block;
}

function renderFailureReasons(): HTMLElement {
  const block = document.createElement("div");
  block.className = "compare-reasons";
  block.appendChild(subHeading("Most common failure reasons"));
  addText(
    block,
    "compare-empty",
    "Not stored yet. The results have no failure-reason field, so there is nothing to count.",
  );
  return block;
}

function variantLine(rows: CompareRow[], loading: "runs" | "findings" | false = false): string {
  const summary = compareSummary(rows, storedDayText);
  const parts: string[] = [];
  if (summary.passPercent !== null) {
    parts.push(String(summary.passPercent) + "% PASS");
  }
  if (loading !== "runs") {
    const medianText = durationText(summary.medianSeconds);
    if (medianText !== null) {
      parts.push("median " + medianText);
    }
  }
  return parts.join(" · ");
}

function renderVariants(
  trial: string,
  allRows: Map<string, CompareRow[]>,
  loading: "runs" | "findings" | false = false,
): HTMLElement | null {
  const variants = repeatVariants(trial, [...allRows.keys()]);
  if (variants.length === 0) {
    return null;
  }
  const row = document.createElement("div");
  row.className = "compare-variants";
  addText(row, "compare-subhead", "Repeat variants");
  const list = document.createElement("ul");
  list.className = "variant-list";
  for (const name of [...variants, trial].sort()) {
    const item = document.createElement("li");
    const rows = allRows.get(name) || [];
    const chip = scenarioLabel(name).chip || scenarioLabel(name).words;
    const summaryText = variantLine(rows, loading);
    if (name === trial) {
      const here = document.createElement("strong");
      here.textContent = chip;
      here.title = name;
      item.appendChild(here);
      item.appendChild(document.createTextNode((summaryText ? " · " + summaryText : "") + " · this page"));
    } else {
      const link = document.createElement("a");
      link.href = compareHref(name);
      link.textContent = "Compare " + chip + " runs";
      link.title = name;
      link.setAttribute("aria-label", "Compare runs of " + scenarioText(name));
      item.appendChild(link);
      if (summaryText) {
        item.appendChild(document.createTextNode(" · " + summaryText));
      }
    }
    list.appendChild(item);
  }
  row.appendChild(list);
  return row;
}

function renderCompareSummary(
  trial: string,
  rows: CompareRow[],
  allRows: Map<string, CompareRow[]>,
  loading: "runs" | "findings" | false = false,
  trendState: { measure: "trial-time" | "findings" } = { measure: "trial-time" },
): HTMLElement {
  const summary = compareSummary(rows, storedDayText);
  const section = sectionCard("Summary of " + runCountText(summary.runs));
  section.classList.add("compare-summary");
  if (loading !== false) {
    section.setAttribute("aria-busy", "true");
  }
  const name = document.createElement("p");
  name.className = "compare-name";
  name.appendChild(scenarioNode(trial));
  section.appendChild(name);
  const capped = cappedNote();
  if (capped !== null) {
    section.appendChild(capped);
  }
  const span =
    summary.firstDay === null
      ? ""
      : summary.firstDay === summary.lastDay
        ? summary.firstDay + " · "
        : summary.firstDay + " to " + summary.lastDay + " · ";
  addText(section, "compare-span", span + "runs ordered by start time");

  const stats = document.createElement("div");
  stats.className = "compare-stats";
  stats.appendChild(
    compareStat(
      "Pass rate",
      summary.passPercent === null ? "—" : String(summary.passPercent) + "%",
      String(summary.passed) + " of " + runCountText(summary.runs) + " stored PASS",
    ),
  );
  if (loading === "runs") {
    const timeStat = compareStat("Trial time, median", "Loading…", "Reading run times…");
    timeStat.querySelector(".compare-stat-value")?.classList.add("is-loading");
    timeStat.querySelector(".compare-stat-sub")?.classList.add("is-loading");
    stats.appendChild(timeStat);
  } else {
    const medianText = durationText(summary.medianSeconds);
    let rangeText: string | null = null;
    if (summary.minSeconds !== null && summary.maxSeconds !== null) {
      rangeText = "range " + durationText(summary.minSeconds) + " to " + durationText(summary.maxSeconds);
      if (summary.timed < summary.runs) {
        rangeText += " · " + String(summary.timed) + " of " + String(summary.runs) + " runs timed";
      }
    }
    stats.appendChild(
      compareStat("Trial time, median", medianText ?? "Not recorded", rangeText ?? "No run stores both times"),
    );
  }
  if (summary.latest !== null) {
    const latest = summary.latest;
    const value = document.createElement("a");
    value.href = runHref(latest.id);
    value.setAttribute("aria-label", "Latest run report, stored verdict " + (latest.verdict || "UNKNOWN"));
    value.appendChild(badge(latest.verdict));
    const dateLabel = runDates(allRows.get(trial) || []).get(latest.id)?.label ?? null;
    if (loading !== false) {
      const latestStat = compareStat("Latest run", value, "");
      const subEl = latestStat.querySelector(".compare-stat-sub");
      if (subEl) {
        if (dateLabel !== null) {
          subEl.appendChild(document.createTextNode(dateLabel + " · "));
        }
        const status = document.createElement("span");
        status.className = "compare-findings-status is-loading";
        status.textContent = "Loading findings…";
        subEl.appendChild(status);
      }
      stats.appendChild(latestStat);
    } else {
      const bits = [dateLabel, latest.findings === null ? "findings not read" : findingsText(latest.findings)];
      stats.appendChild(compareStat("Latest run", value, bits.filter(Boolean).join(" · ")));
    }
  }
  if (loading !== false) {
    const findingsStat = compareStat("Findings, all runs", "Loading…", "Reading evaluator results…");
    findingsStat.querySelector(".compare-stat-value")?.classList.add("is-loading");
    findingsStat.querySelector(".compare-stat-sub")?.classList.add("is-loading");
    stats.appendChild(findingsStat);
  } else {
    let findingsSub = "in " + runCountText(summary.runsWithFindings);
    if (summary.findingsRuns < summary.runs) {
      findingsSub += " · " + String(summary.runs - summary.findingsRuns) + " not read";
    }
    stats.appendChild(compareStat("Findings, all runs", String(summary.findings), findingsSub));
  }
  section.appendChild(stats);

  const middle = document.createElement("div");
  middle.className = "compare-middle";
  middle.appendChild(renderFailureReasons());
  middle.appendChild(renderTrend(rows, loading, trendState));
  section.appendChild(middle);
  const variants = renderVariants(trial, allRows, loading);
  if (variants !== null) {
    section.appendChild(variants);
  }
  return section;
}

interface CompareColumn {
  label: string;
  key: SortKey | null;
  className: string;
}

function renderCompareTable(
  rows: CompareRow[],
  titles: Map<string, string>,
  loading: "runs" | "findings" | false = false,
  sortState: { key: SortKey; direction: SortDirection } = { key: "run", direction: "descending" },
  tableState: { failed: boolean } = { failed: false },
): HTMLElement {
  const dates = runDates(rows);
  const section = sectionCard("Results, one row per run");
  section.classList.add("compare-results");
  if (loading !== false) {
    section.setAttribute("aria-busy", "true");
    section.appendChild(
      loadingSlot(
        loading === "runs" ? "Loading run details…" : "Loading evaluator results…",
        "compare-loading",
        false,
      ),
    );
  }
  const heading = section.querySelector("h2") as HTMLElement;
  heading.id = "compare-results-heading";
  const evaluatorIds = loading === "runs" ? [] : markOrder(rows.map((row) => ({ ...row, completedAt: null })));
  const columns: CompareColumn[] = [
    { label: "Run", key: "run", className: "col-run" },
    { label: "Started", key: "started", className: "col-started" },
    { label: "Trial time", key: "trial-time", className: "col-num" },
    ...evaluatorIds.map((id) => ({
      label: titles.get(id) || id,
      key: ("evaluator:" + id) as SortKey,
      className: "col-mark",
    })),
    { label: "Findings", key: "findings", className: "col-num" },
    { label: "Failure reason", key: null, className: "col-reason" },
  ];
  const scroll = document.createElement("div");
  scroll.className = "table-scroll";
  scroll.tabIndex = 0;
  scroll.setAttribute("role", "region");
  // Its own name, so a screen reader announces what the focusable scroll
  // area holds even where a heading reference is not followed.
  scroll.setAttribute("aria-label", "Results table, one row per run. Scrolls sideways on narrow screens.");
  const table = document.createElement("table");
  table.className = "compare-table";
  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  const headCells: { th: HTMLTableCellElement; column: CompareColumn }[] = [];
  head.appendChild(headRow);
  table.appendChild(head);
  const body = document.createElement("tbody");
  table.appendChild(body);
  scroll.appendChild(table);
  section.appendChild(scroll);
  const note = document.createElement("p");
  note.className = "compare-note";
  section.appendChild(note);

  function addSkeletonCell(tr: HTMLTableRowElement): void {
    const cell = document.createElement("td");
    cell.className = "col-num is-loading";
    const skeleton = document.createElement("span");
    skeleton.className = "mark-skeleton";
    skeleton.setAttribute("aria-hidden", "true");
    cell.appendChild(skeleton);
    tr.appendChild(cell);
  }

  function fill(): void {
    for (const { th, column } of headCells) {
      if (column.key === sortState.key) {
        th.setAttribute("aria-sort", sortState.direction);
      } else {
        th.removeAttribute("aria-sort");
      }
      const arrow = th.querySelector(".sort-arrow");
      if (arrow) {
        arrow.textContent = column.key === sortState.key ? (sortState.direction === "ascending" ? "\u2191" : "\u2193") : "";
      }
    }
    while (body.firstChild) {
      body.removeChild(body.firstChild);
    }
    for (const row of sortRows(rows, sortState.key, sortState.direction)) {
      const tr = document.createElement("tr");
      if (row.verdict === "FAIL") {
        tr.className = "is-failed";
      }
      const run = document.createElement("td");
      run.className = "col-run";
      const link = document.createElement("a");
      link.href = runHref(row.id);
      const dated = dates.get(row.id);
      link.title = row.id;
      link.textContent = dated === undefined ? "Run (time not recorded)" : dated.label;
      run.appendChild(link);
      tr.appendChild(run);
      const started = document.createElement("td");
      started.className = "col-started";
      const shown = storedTimeText(row.startedAt);
      if (shown === null) {
        started.textContent = "Not recorded";
        started.classList.add("is-missing");
      } else {
        appendStoredTime(started, shown.text, shown.datetime);
      }
      tr.appendChild(started);
      if (loading === "runs" && !tableState.failed) {
        addSkeletonCell(tr);
      } else {
        const time = document.createElement("td");
        time.className = "col-num";
        const timeText = durationText(row.trialSeconds);
        time.textContent = tableState.failed && timeText === null ? "Not read" : (timeText ?? "Not recorded");
        if (timeText === null) {
          time.classList.add("is-missing");
        }
        tr.appendChild(time);
      }
      for (const id of evaluatorIds) {
        const cell = document.createElement("td");
        cell.className = "col-mark";
        const mark = (row.marks || []).find((item) => item.id === id);
        if (mark && showsVerdictMark(mark.verdict, mark.participation)) {
          cell.appendChild(historyMark(mark.verdict, (titles.get(id) || id) + ": " + (mark.verdict || "UNKNOWN")));
        } else if (mark) {
          // Stored on this run, but with no verdict to show.
          cell.textContent = "";
        } else {
          cell.textContent = "—";
          cell.classList.add("is-missing");
        }
        tr.appendChild(cell);
      }
      if (loading !== false && !tableState.failed) {
        addSkeletonCell(tr);
      } else {
        const findings = document.createElement("td");
        findings.className = "col-num";
        if (row.findings === null) {
          findings.textContent = "Not read";
          findings.classList.add("is-missing");
        } else {
          findings.textContent = String(row.findings);
          if (row.findings > 0) {
            findings.classList.add("has-findings");
          }
        }
        tr.appendChild(findings);
      }
      const reason = document.createElement("td");
      reason.className = "col-reason is-missing";
      reason.textContent = "Not stored";
      tr.appendChild(reason);
      body.appendChild(tr);
    }
    const column = columns.find((item) => item.key === sortState.key);
    const order =
      sortState.key === "run"
        ? sortState.direction === "descending"
          ? "Sorted by run, newest first."
          : "Sorted by run, oldest first."
        : "Sorted by " + (column ? column.label.toLowerCase() : sortState.key) + ", " + sortState.direction + ".";
    note.textContent =
      order +
      " Choose a heading to sort. Hover a run for its id. The results store no failure reason, so that column is empty.";
  }

  for (const column of columns) {
    const th = document.createElement("th");
    th.scope = "col";
    th.className = column.className;
    if (column.key === null) {
      th.textContent = column.label;
    } else {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "sort-button";
      button.dataset.sortKey = column.key;
      button.textContent = column.label;
      const arrow = document.createElement("span");
      arrow.className = "sort-arrow";
      arrow.setAttribute("aria-hidden", "true");
      button.appendChild(arrow);
      const key = column.key;
      button.addEventListener("click", () => {
        if (sortState.key === key) {
          sortState.direction = sortState.direction === "ascending" ? "descending" : "ascending";
        } else {
          sortState.key = key;
          sortState.direction = key === "run" || key === "started" ? "descending" : "ascending";
        }
        fill();
      });
      th.appendChild(button);
    }
    headRow.appendChild(th);
    headCells.push({ th, column });
  }
  fill();
  return section;
}

function showEmptyCompare(trial: string): void {
  clear(detailEl);
  const note = document.createElement("p");
  note.className = "card card-note";
  note.appendChild(document.createTextNode("index.json lists no runs with the trial name " + trial + ". "));
  const back = document.createElement("a");
  back.href = "#history";
  back.textContent = "Back to run history";
  note.appendChild(back);
  detailEl.appendChild(note);
}

async function renderCompare(trial: string): Promise<void> {
  delete document.documentElement.dataset.compareReady;
  delete document.documentElement.dataset.compareFailed;
  enableWebFont();

  const boot = consumeBootResult();
  const bootCompare =
    boot &&
    boot.route === "compare" &&
    boot.trial === trial &&
    boot.hash === window.location.hash &&
    detailEl.contains(boot.summaryCard) &&
    detailEl.contains(boot.tableCard)
      ? boot
      : null;

  const sortState: { key: SortKey; direction: SortDirection } = bootCompare
    ? bootCompare.sortState
    : { key: "run", direction: "descending" };
  const trendState: { measure: "trial-time" | "findings" } = bootCompare
    ? bootCompare.trendState
    : { measure: "trial-time" };
  const tableState = { failed: false };

  const earlyRuns = newestFirst(historyEntries.map((entry) => historyRun(entry, null)));
  const earlyByName = new Map<string, HistoryRun[]>();
  for (const run of earlyRuns) {
    if (run.trial === null) {
      continue;
    }
    const list = earlyByName.get(run.trial) || [];
    list.push(run);
    earlyByName.set(run.trial, list);
  }
  const earlyOwn = earlyByName.get(trial);
  if (!earlyOwn && earlyRuns.every((run) => run.trial !== null)) {
    showEmptyCompare(trial);
    return;
  }

  let summaryCard: HTMLElement;
  let tableCard: HTMLElement | null = null;
  if (bootCompare !== null) {
    summaryCard = bootCompare.summaryCard;
    tableCard = bootCompare.tableCard;
  } else if (earlyOwn) {
    const earlyVariants = repeatVariants(trial, [...earlyByName.keys()]);
    const earlyAllRows = new Map<string, CompareRow[]>();
    for (const name of [trial, ...earlyVariants]) {
      const runs = earlyByName.get(name) || [];
      earlyAllRows.set(name, runs.map((run) => compareRow(run, null)));
    }
    const earlyRows = earlyAllRows.get(trial) as CompareRow[];
    summaryCard = renderCompareSummary(trial, earlyRows, earlyAllRows, "runs", trendState);
    tableCard = renderCompareTable(earlyRows, new Map(), "runs", sortState, tableState);
    clear(detailEl);
    detailEl.appendChild(summaryCard);
    detailEl.appendChild(tableCard);
  } else {
    summaryCard = loadingSlot("Loading runs…", "compare-loading");
    clear(detailEl);
    detailEl.appendChild(summaryCard);
  }

  const swapCards = (nextSummary: HTMLElement, nextTable: HTMLElement): void => {
    const active = document.activeElement;
    const focusedSort =
      tableCard && active instanceof HTMLElement && tableCard.contains(active)
        ? active.dataset.sortKey || null
        : null;
    const focusedTrend =
      summaryCard && active instanceof HTMLElement && summaryCard.contains(active)
        ? active.dataset.measure || null
        : null;
    summaryCard.replaceWith(nextSummary);
    summaryCard = nextSummary;
    if (tableCard !== null) {
      tableCard.replaceWith(nextTable);
    } else {
      summaryCard.after(nextTable);
    }
    tableCard = nextTable;
    if (focusedSort !== null) {
      const btn = [...tableCard.querySelectorAll<HTMLElement>(".sort-button")].find(
        (el) => el.dataset.sortKey === focusedSort,
      );
      btn?.focus();
    } else if (focusedTrend !== null) {
      const btn = [...summaryCard.querySelectorAll<HTMLElement>(".trend-option")].find(
        (el) => el.dataset.measure === focusedTrend,
      );
      btn?.focus();
    }
  };

  try {
    const data = await loadHistory();
    if (!summaryCard.isConnected || (tableCard !== null && !tableCard.isConnected)) {
      return;
    }
    if (data.loadError) {
      throw new Error(data.loadError);
    }
    const byName = new Map<string, HistoryRun[]>();
    for (const run of data.runs) {
      if (run.trial === null) {
        continue;
      }
      const list = byName.get(run.trial) || [];
      list.push(run);
      byName.set(run.trial, list);
    }
    const own = byName.get(trial);
    if (!own) {
      showEmptyCompare(trial);
      return;
    }
    const variants = repeatVariants(trial, [...byName.keys()]);
    const phase1AllRows = new Map<string, CompareRow[]>();
    for (const name of [trial, ...variants]) {
      const runs = byName.get(name) || [];
      phase1AllRows.set(name, runs.map((run) => compareRow(run, null)));
    }
    const phase1Rows = phase1AllRows.get(trial) as CompareRow[];
    swapCards(
      renderCompareSummary(trial, phase1Rows, phase1AllRows, "findings", trendState),
      renderCompareTable(phase1Rows, data.titles, "findings", sortState, tableState),
    );

    const allRows = new Map<string, CompareRow[]>();
    const builtGroups = await Promise.all(
      [trial, ...variants].map(async function (name): Promise<[string, CompareRow[]]> {
        const runs = byName.get(name) || [];
        const rows = await Promise.all(runs.map(async (run) => compareRow(run, await findingsFor(run.id))));
        return [name, rows];
      }),
    );
    for (const [name, groupRows] of builtGroups) {
      allRows.set(name, groupRows);
    }
    if (!summaryCard.isConnected || (tableCard !== null && !tableCard.isConnected)) {
      return;
    }
    const rows = allRows.get(trial) as CompareRow[];
    swapCards(
      renderCompareSummary(trial, rows, allRows, false, trendState),
      renderCompareTable(rows, data.titles, false, sortState, tableState),
    );
    document.documentElement.dataset.compareReady = trial;
  } catch (err) {
    if (!summaryCard.isConnected) {
      return;
    }
    tableState.failed = true;
    if (bootCompare !== null) {
      bootCompare.compareState.failed = true;
    }
    summaryCard.removeAttribute("aria-busy");
    const msg = "Could not load run details: " + ((err as Error)?.message || "Unexpected error");
    const errEl = document.createElement("p");
    errEl.className = "evaluator-error";
    errEl.textContent = msg;
    if (tableCard === null) {
      const wrap = document.createElement("section");
      wrap.className = "card";
      wrap.appendChild(errEl);
      summaryCard.replaceWith(wrap);
      document.documentElement.dataset.compareFailed = trial;
      return;
    }
    tableCard.removeAttribute("aria-busy");
    for (const el of summaryCard.querySelectorAll(".compare-stat-value.is-loading")) {
      el.textContent = "Not read";
      el.classList.remove("is-loading");
    }
    for (const el of summaryCard.querySelectorAll(".compare-stat-sub.is-loading")) {
      el.textContent = "Failed to load";
      el.classList.remove("is-loading");
    }
    for (const el of summaryCard.querySelectorAll(".compare-findings-status.is-loading")) {
      el.textContent = "findings not read";
      el.classList.remove("is-loading");
    }
    const trendSlot = summaryCard.querySelector(".trend-loading");
    if (trendSlot) {
      const trendErr = document.createElement("p");
      trendErr.className = "evaluator-error";
      trendErr.textContent = msg;
      trendSlot.replaceWith(trendErr);
    }
    const tableSlot = tableCard.querySelector(".compare-loading");
    if (tableSlot) {
      tableSlot.replaceWith(errEl);
    } else {
      tableCard.insertBefore(errEl, tableCard.children[1] || null);
    }
    for (const cell of tableCard.querySelectorAll("td.is-loading")) {
      cell.classList.remove("is-loading");
      cell.classList.add("is-missing");
      cell.textContent = "Not read";
    }
    document.documentElement.dataset.compareFailed = trial;
  }
}

// Similar runs: the other stored runs that share this run's trial name, with
// links to each and to the compare view. Only a results folder that holds more
// than one run, and more than one run of this trial name, gets the card.
async function renderSimilarRuns(entry: any, run: any): Promise<HTMLElement | null> {
  const trial = run && run.trial && typeof run.trial.name === "string" && run.trial.name !== "" ? run.trial.name : null;
  const id = typeof entry.id === "string" && entry.id !== "" ? entry.id : null;
  if (historyEntries.length < 2 || trial === null || id === null) {
    return null;
  }
  const data = await loadHistory();
  if (data.loadError) {
    throw new Error(data.loadError);
  }
  try {
    const byName = new Map<string, HistoryRun[]>();
    for (const item of data.runs) {
      if (item.trial !== null) {
        const group = byName.get(item.trial) || [];
        group.push(item);
        byName.set(item.trial, group);
      }
    }
    const own = byName.get(trial) || [];
    if (own.length < 2) {
      return null;
    }
    const rowsFor = async function (name: string): Promise<CompareRow[]> {
      const group = byName.get(name) || [];
      return Promise.all(group.map(async (item) => compareRow(item, await findingsFor(item.id))));
    };
    const rows = await rowsFor(trial);
    const view = similarView(rows, id);
    if (view === null) {
      return null;
    }
    const datesByName = new Map<string, Map<string, RunDate>>();
    const datesOf = (name: string): Map<string, RunDate> => {
      let found = datesByName.get(name);
      if (found === undefined) {
        found = runDates(byName.get(name) || []);
        datesByName.set(name, found);
      }
      return found;
    };
    const dayOf = (row: CompareRow, name: string = trial): string | null => {
      const found = datesOf(name).get(row.id);
      return found === undefined || found.short === "time not recorded" ? null : found.short;
    };
    const labelOf = (row: CompareRow, name: string = trial): string => {
      const found = datesOf(name).get(row.id);
      return found === undefined ? "Run (time not recorded)" : found.label;
    };
    const runLink = (row: CompareRow, text: string, name: string = trial): HTMLAnchorElement => {
      const link = document.createElement("a");
      link.href = runHref(row.id);
      link.textContent = text;
      link.title = labelOf(row, name);
      return link;
    };
    const dayText = (row: CompareRow, name: string = trial): string => dayOf(row, name) || "time not recorded";
    // The run's date as a lower-case phrase for the middle of a sentence.
    const phrase = (row: CompareRow, name: string = trial): string => {
      const text = labelOf(row, name);
      return text.charAt(0).toLowerCase() + text.slice(1);
    };

    const card = sectionCard("Similar runs");
    card.classList.add("similar-runs");

    const line = document.createElement("p");
    line.className = "sim-line";
    const ownLabel = scenarioLabel(trial);
    line.appendChild(
      document.createTextNode(
        (view.later === null ? "This is the latest of the " : "This is one of the ") + String(view.total) + " runs stored for this scenario" + (ownLabel.chip !== null ? " " : ""),
      ),
    );
    if (ownLabel.chip !== null) {
      const chip = document.createElement("span");
      chip.className = "repeat-chip";
      chip.textContent = ownLabel.chip;
      chip.title = "Repeat suffix " + trialNameParts(trial).suffix + " in the trial name";
      line.appendChild(chip);
    }
    line.appendChild(document.createTextNode("."));
    if (view.later !== null) {
      line.appendChild(
        document.createTextNode(
          " " + (view.later.count === 1 ? "1 later run is stored: the " : String(view.later.count) + " later runs are stored; the latest is the "),
        ),
      );
      line.appendChild(runLink(view.later.latest, phrase(view.later.latest)));
      line.appendChild(document.createTextNode(" "));
      line.appendChild(badge(view.later.latest.verdict));
      line.appendChild(document.createTextNode("."));
    }
    card.appendChild(line);
    const capped = cappedNote();
    if (capped !== null) {
      card.appendChild(capped);
    }

    const table = document.createElement("table");
    table.className = "meta-table sim-table";
    const findings = document.createElement("span");
    if (view.findings.now === null) {
      findings.appendChild(document.createTextNode("Findings not read for this run"));
    } else {
      findings.appendChild(document.createTextNode(findingsText(view.findings.now) + " now"));
      if (view.previous !== null) {
        findings.appendChild(document.createTextNode(", "));
        findings.appendChild(
          document.createTextNode(view.previous.findings === null ? "not read in the " : String(view.previous.findings) + " in the "),
        );
        findings.appendChild(runLink(view.previous, "previous run"));
        findings.appendChild(document.createTextNode(" (" + dayText(view.previous) + ", "));
        findings.appendChild(badge(view.previous.verdict));
        findings.appendChild(document.createTextNode(")"));
        if (view.findings.delta !== null) {
          const delta = document.createElement("strong");
          delta.className = "sim-delta";
          delta.textContent = deltaText(view.findings.delta);
          findings.appendChild(document.createTextNode(": "));
          findings.appendChild(delta);
        }
      }
    }
    addRow(table, "Findings", findings);

    const ownTime = durationText(view.duration.nowSeconds);
    const spent = document.createElement("span");
    spent.appendChild(document.createTextNode(ownTime === null ? "Time not recorded" : ownTime));
    const median = durationText(view.duration.earlierMedianSeconds);
    if (median !== null) {
      const note = document.createElement("span");
      note.className = "sim-muted";
      note.textContent = " · " + earlierTimeText(view.duration.earlierTimed, view.duration.earlierRuns, median);
      spent.appendChild(note);
    }
    addRow(table, "Duration", spent);

    for (const name of repeatVariants(trial, [...byName.keys()])) {
      const sibling = document.createElement("span");
      const link = document.createElement("a");
      link.href = compareHref(name);
      const sib = scenarioLabel(name);
      link.textContent = "Compare the " + (sib.chip || "other") + " variant";
      link.title = name;
      link.setAttribute("aria-label", "Compare runs of " + scenarioText(name));
      sibling.appendChild(link);
      const near = closestEarlier(await rowsFor(name), id);
      if (near === null) {
        sibling.appendChild(document.createTextNode(" · no earlier run"));
      } else {
        sibling.appendChild(document.createTextNode(" · closest earlier is the "));
        sibling.appendChild(runLink(near, phrase(near, name), name));
        sibling.appendChild(document.createTextNode(" "));
        sibling.appendChild(badge(near.verdict));
        sibling.appendChild(
          document.createTextNode(near.findings === null ? " findings not read" : " " + findingsText(near.findings)),
        );
      }
      addRow(table, "Sibling variant", sibling);
    }
    card.appendChild(table);

    const label = document.createElement("p");
    label.className = "sim-label";
    label.textContent = "All " + String(view.total) + " runs, latest first";
    card.appendChild(label);
    const strip = document.createElement("ul");
    strip.className = "sim-strip";
    for (let index = 0; index < view.tiles.length; index += 1) {
      const row = view.tiles[index];
      const here = row.id.toLowerCase() === id.toLowerCase();
      const item = document.createElement("li");
      const tile = document.createElement(here ? "span" : "a");
      tile.className = "sim-tile" + (row.verdict === "FAIL" ? " is-fail" : "") + (here ? " is-this" : "");
      const tag = here ? "This run" : index === 0 ? "Latest" : "";
      if (tile instanceof HTMLAnchorElement) {
        tile.href = runHref(row.id);
      } else {
        tile.setAttribute("aria-current", "true");
      }
      const spoken =
        (tag !== "" ? tag + ", " : "") +
        labelOf(row) +
        ", " +
        (row.verdict || "UNKNOWN") +
        (row.findings === null ? ", findings not read" : ", " + findingsText(row.findings));
      tile.setAttribute("aria-label", spoken);
      const tagEl = document.createElement("span");
      tagEl.className = "sim-tag";
      tagEl.setAttribute("aria-hidden", "true");
      tagEl.textContent = tag;
      const date = document.createElement("span");
      date.className = "sim-date";
      date.setAttribute("aria-hidden", "true");
      date.textContent = dayOf(row) || "No time";
      // One overall verdict per tile: a row of per-evaluator pips overflows a
      // small tile once a run has several reviews.
      const overall = badge(row.verdict);
      overall.classList.add("sim-verdict");
      overall.setAttribute("aria-hidden", "true");
      const count = document.createElement("span");
      count.className = "sim-f";
      count.setAttribute("aria-hidden", "true");
      count.textContent = row.findings === null ? "not read" : row.findings === 0 ? "no findings" : findingsText(row.findings);
      tile.appendChild(tagEl);
      tile.appendChild(date);
      tile.appendChild(overall);
      tile.appendChild(count);
      item.appendChild(tile);
      strip.appendChild(item);
    }
    card.appendChild(strip);
    if (view.tilesHidden > 0) {
      addText(card, "sim-more", String(view.tilesHidden) + " older runs are on the compare page.");
    }

    const more = document.createElement("p");
    more.className = "sim-link";
    const all = document.createElement("a");
    all.href = compareHref(trial);
    all.textContent = "Compare all " + String(view.total) + " runs";
    all.title = trial;
    more.appendChild(all);
    card.appendChild(more);
    return card;
  } catch {
    return null;
  }
}

function applyEvaluatorSelection(runId: string, evaluatorId: string | null): boolean {
  if (window.matchMedia("print").matches) {
    return false;
  }
  if (
    activeEvaluators !== null &&
    activeEvaluators.runId === runId &&
    activeEvaluators.container.isConnected
  ) {
    return activeEvaluators.select(evaluatorId, { focus: true, scroll: true });
  }
  return false;
}

async function showRoute(): Promise<void> {
  let token = currentRouteToken;
  const route = parseRoute(window.location.hash);
  if (route.view === "run") {
    setHeader("run");
    const entry = historyEntries.find((item) => item && item.id === route.id);
    if (!entry) {
      token = ++currentRouteToken;
      activeEvaluators = null;
      showDetailMessage("index.json lists no run with the id " + route.id + ".");
      enableWebFont();
      return;
    }
    if (
      activeEvaluators !== null &&
      activeEvaluators.runId === entry.id &&
      activeEvaluators.container.isConnected
    ) {
      // Same run, and its panels are already drawn: switch panels in place and
      // leave currentRouteToken alone, so a load of this run that is still
      // finishing (for example waiting on the schema check) is not made stale
      // and still sets the ready or failed signal.
      applyEvaluatorSelection(entry.id, route.evaluator ?? null);
      return;
    }
    token = ++currentRouteToken;
    activeEvaluators = null;
    await loadRun(entry, null, token);
    if (currentRouteToken === token) {
      const opened = route.evaluator ? applyEvaluatorSelection(entry.id, route.evaluator) : false;
      if (!opened) {
        window.scrollTo(0, 0);
      }
    }
    return;
  }
  token = ++currentRouteToken;
  activeEvaluators = null;
  if (route.view === "compare") {
    setHeader("compare");
    await renderCompare(route.trial);
    if (currentRouteToken === token) {
      window.scrollTo(0, 0);
    }
    return;
  }
  setHeader("history");
  await renderHistory();
}

async function init(): Promise<void> {
  const win = window as unknown as {
    __lpAppStarted?: boolean;
    __lpIndex?: Promise<any>;
  };
  win.__lpAppStarted = true;
  try {
    let index: any;
    if (win.__lpIndex) {
      const prefetched = win.__lpIndex;
      win.__lpIndex = undefined;
      index = await prefetched;
    } else {
      const response = await fetch("index.json", { cache: "no-store" });
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      index = await response.json();
    }
    const runs = files.listEntries(index);
    if (runs.length === 0) {
      statusEl.hidden = false;
      statusEl.textContent = "No runs listed in index.json.";
      enableWebFont();
      return;
    }
    statusEl.textContent = "";
    statusEl.hidden = true;
    if (runs.length > 1) {
      // More than one run: the run history page replaces the flat run list.
      historyEntries = runs;
      historyLimit = historyCap(index);
      window.addEventListener("hashchange", function (event) {
        // On a run page, #evidence opens Files in place and the run stays
        // open: the address goes back to the run's own route.
        if (window.location.hash === "#evidence" && revealFiles()) {
          history.replaceState(null, "", new URL(event.oldURL).hash || "#");
          return;
        }
        void showRoute();
      });
      await showRoute();
      return;
    }
    switchEl.hidden = runs.length < 2;
    const singleRunId = typeof runs[0].id === "string" ? runs[0].id : "";
    // One run: #evidence opens Files; evaluator links open or close that panel.
    window.addEventListener("hashchange", function () {
      if (window.location.hash === "#evidence") {
        revealFiles();
        return;
      }
      if (singleRunId !== "") {
        applyEvaluatorSelection(singleRunId, singleRunEvaluator(window.location.hash, singleRunId));
      }
    });
    runs.forEach(function (entry: any, idx: number) {
      const li = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "run-button";
      button.appendChild(runButtonLabel(entry));
      button.appendChild(badge(entry.verdict));
      button.addEventListener("click", function () {
        const token = ++currentRouteToken;
        void loadRun(entry, button, token);
      });
      li.appendChild(button);
      listEl.appendChild(li);
      if (idx === 0) {
        const token = ++currentRouteToken;
        void loadRun(entry, button, token).then(function () {
          if (currentRouteToken !== token) {
            return;
          }
          if (window.location.hash === "#evidence") {
            revealFiles();
            return;
          }
          if (singleRunId !== "") {
            const target = singleRunEvaluator(window.location.hash, singleRunId);
            if (target !== null) {
              applyEvaluatorSelection(singleRunId, target);
            }
          }
        });
      }
    });
  } catch (err) {
    statusEl.hidden = false;
    statusEl.textContent = "Cannot load index.json: " + (err as Error).message;
    enableWebFont();
  }
}

void init();
