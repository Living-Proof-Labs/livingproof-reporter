// SPDX-License-Identifier: Apache-2.0
// Display fields for the trials section. A section exists when the evidence
// manifest stores a trial plan or a results list. The one-trial record
// (`trial: {name, path, sha256, outcome}`) has its own card, trialCard below. The page shows the stored
// result rows. It does not show a plan count or a stored count. Integrity
// rows come from an evaluator result that stores an integrity.trials list:
// the trial id and the test-system status. The page does not invent a row,
// a status, or a scenario verdict the file did not store. No DOM access, so
// tests can load this file under Node.

import { trialNameParts } from "./history.ts";

export interface TrialResultRow {
  trial: string | null;
  status: string | null;
  evidence: string | null;
  digest: string | null;
}

// `results` is null when the manifest has no trials.results list. An empty
// list means the file stored that list and saved no trial results.
export interface TrialsSection {
  plannedCount: number | null;
  storedCount: number | null;
  results: TrialResultRow[] | null;
  resultEntryCount: number | null;
}

export interface TrialsSummaryRow {
  label: string;
  value: string;
}

// One stored integrity.trials entry. success and percentage stay off this
// row: the page shows the trial id and the test-system status only.
export interface IntegrityTrialRow {
  id: string | null;
  testSystemStatus: string | null;
}

function objectRecord(value: unknown): Record<string, unknown> | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

function textOrNull(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

function countOrNull(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
    return null;
  }
  return value;
}

function trialLabel(record: Record<string, unknown>): string | null {
  const index = countOrNull(record.index);
  if (index !== null) {
    return "trial " + index;
  }
  return textOrNull(record.id);
}

function trialRow(item: unknown): TrialResultRow | null {
  const record = objectRecord(item);
  if (record === null) {
    return null;
  }
  const trial = trialLabel(record);
  const status = textOrNull(record.verdict) ?? textOrNull(record.status);
  const evidence = textOrNull(record.path);
  const digest = textOrNull(record.sha256);
  if (trial === null && status === null && evidence === null && digest === null) {
    return null;
  }
  return { trial: trial, status: status, evidence: evidence, digest: digest };
}

// A section exists only when the manifest stores a trial plan or a results
// list. An empty object, and a manifest that stores neither, stays off the page.
export function trialsSection(manifest: unknown): TrialsSection | null {
  const record = objectRecord(manifest);
  if (record === null) {
    return null;
  }
  const plan = objectRecord(record.plan);
  const planTrials = plan ? objectRecord(plan.trials) : null;
  const plannedCount = planTrials ? countOrNull(planTrials.count) : null;
  const trials = objectRecord(record.trials);
  const storedCount = trials ? countOrNull(trials.count) : null;
  const rawResults = trials && Array.isArray(trials.results) ? trials.results : null;
  if (plannedCount === null && rawResults === null) {
    return null;
  }
  const results: TrialResultRow[] | null = rawResults === null ? null : [];
  if (rawResults !== null && results !== null) {
    for (const item of rawResults) {
      const row = trialRow(item);
      if (row !== null) {
        results.push(row);
      }
    }
  }
  return {
    plannedCount: plannedCount,
    storedCount: storedCount,
    results: results,
    resultEntryCount: rawResults === null ? null : rawResults.length,
  };
}

function resultsNote(section: TrialsSection): string | null {
  if (section.results === null) {
    return "This manifest does not store a trial results list.";
  }
  const stored = section.resultEntryCount;
  if (stored === null) {
    return null;
  }
  if (stored === 0) {
    return "No trial results were saved.";
  }
  const shown = section.results.length;
  if (shown >= stored) {
    return null;
  }
  const omitted = stored - shown;
  if (shown === 0) {
    const noun = stored === 1 ? "trial result" : "trial results";
    return (
      "The manifest stores " +
      stored +
      " " +
      noun +
      ", and none of them store a trial, a status, an evidence path, or a digest."
    );
  }
  const noun = omitted === 1 ? "trial result does" : "trial results do";
  return omitted + " " + noun + " not store a trial, a status, an evidence path, or a digest.";
}

export function trialsSummary(section: TrialsSection): TrialsSummaryRow[] {
  const rows: TrialsSummaryRow[] = [];
  const note = resultsNote(section);
  const shown = section.results === null ? 0 : section.results.length;
  if (note !== null && shown === 0) {
    rows.push({ label: "Trial results", value: note });
  }
  return rows;
}

// A note beside a table, when some stored entries were left off the rows.
export function omittedResultsNote(section: TrialsSection): string | null {
  if (section.results === null || section.results.length === 0) {
    return null;
  }
  return resultsNote(section);
}

// Null when the result does not store an integrity.trials list. An empty
// list is stored, so it returns no rows. Entries that store neither an id
// nor a test-system status are left off. Stored order is kept. The status
// stays the stored text: it is not turned into a scenario verdict.
export function integrityTrials(result: unknown): IntegrityTrialRow[] | null {
  const record = objectRecord(result);
  const integrity = record ? objectRecord(record.integrity) : null;
  const raw = integrity && Array.isArray(integrity.trials) ? integrity.trials : null;
  if (raw === null) {
    return null;
  }
  const rows: IntegrityTrialRow[] = [];
  for (const item of raw) {
    const trial = objectRecord(item);
    if (trial === null) {
      continue;
    }
    const id = textOrNull(trial.id);
    const testSystemStatus = textOrNull(trial.test_system_status);
    if (id === null && testSystemStatus === null) {
      continue;
    }
    rows.push({ id: id, testSystemStatus: testSystemStatus });
  }
  return rows;
}

// The one trial a run drove, as an evidence manifest from verifier 12.0.0
// stores it: `trial: {name, path, sha256, outcome}`. Each field is the stored
// text, or null when it is missing or not text. `outcome` is how the trial
// ended, not a grade, and a missing outcome is common. The name is kept whole:
// `stem` + `suffix` is always the stored name, and `suffix` is only the
// trailing "-<digits>" the page draws as a pill.
export interface TrialCard {
  stem: string | null;
  suffix: string | null;
  outcome: string | null;
  path: string | null;
  // The run-folder path of the trial file when the run lists that file.
  file: string | null;
  sha256: string | null;
}

function runRelative(base: string, path: string): string | null {
  if (path === "" || path.startsWith("/") || path.includes("\\")) {
    return null;
  }
  const parts = base === "" ? [] : base.split("/");
  for (const part of path.split("/")) {
    if (part === "" || part === ".") {
      continue;
    }
    if (part === "..") {
      if (parts.length === 0) {
        return null;
      }
      parts.pop();
    } else {
      parts.push(part);
    }
  }
  return parts.length === 0 ? null : parts.join("/");
}

// `trial.path` is written beside the evidence manifest, so it is read from
// the manifest's folder first, then from the run folder. A path counts only
// when the run lists a file at that place: the page never links a guess.
export function trialFilePath(
  manifestPath: string,
  trialPath: string,
  runFiles: readonly string[],
): string | null {
  const slash = manifestPath.lastIndexOf("/");
  const candidates = [runRelative(slash < 0 ? "" : manifestPath.slice(0, slash), trialPath)];
  candidates.push(runRelative("", trialPath));
  for (const candidate of candidates) {
    if (candidate !== null && runFiles.includes(candidate)) {
      return candidate;
    }
  }
  return null;
}

// Null unless the manifest stores a `trial` object that holds at least one of
// the four keys as text. Other keys inside `trial` stay off the card. The
// older plan and results shapes are read by trialsSection, not here.
export function trialCard(
  manifest: unknown,
  manifestPath: string,
  runFiles: readonly string[],
): TrialCard | null {
  const record = objectRecord(manifest);
  const trial = record ? objectRecord(record.trial) : null;
  if (trial === null) {
    return null;
  }
  const name = textOrNull(trial.name);
  const outcome = textOrNull(trial.outcome);
  const path = textOrNull(trial.path);
  const sha256 = textOrNull(trial.sha256);
  if (name === null && outcome === null && path === null && sha256 === null) {
    return null;
  }
  const parts = name === null ? null : trialNameParts(name);
  return {
    stem: parts === null ? null : parts.stem,
    suffix: parts === null ? null : parts.suffix,
    outcome: outcome,
    path: path,
    file: path === null ? null : trialFilePath(manifestPath, path, runFiles),
    sha256: sha256,
  };
}

// The heading of the card that shows the one trial. One run drives one trial,
// so the block is the details of the run, not a separate "Trial" headline.
export const RUN_DETAILS_HEADING = "Run details";

// One row of the Run details card. `value` is the stored text, or null for
// "Not stored". `kind` tells the page how to draw that text. `note` is a muted
// line under the value; the name row has none, because the pill already
// shows the repeat suffix inside the whole name.
export interface RunDetailsRow {
  label: string;
  kind: "name" | "outcome" | "file" | "stored-id";
  value: string | null;
  note: string | null;
}

export const UNLISTED_TRIAL_FILE_NOTE = "This file is not in this report\u2019s files.";

export function runDetailsRows(card: TrialCard): RunDetailsRow[] {
  const name = card.stem === null ? null : card.stem + (card.suffix ?? "");
  return [
    { label: "Name", kind: "name", value: name, note: null },
    { label: "Outcome", kind: "outcome", value: card.outcome, note: null },
    {
      label: "Trial file",
      kind: "file",
      value: card.path,
      note: card.path !== null && card.file === null ? UNLISTED_TRIAL_FILE_NOTE : null,
    },
    { label: "Digest (SHA-256)", kind: "stored-id", value: card.sha256, note: null },
  ];
}

// The order of the run page's cards. Summary holds the compact evaluator row.
// Run details follows it, then Similar runs, then the evidence cards, the
// collapsed full report, and Provenance last and collapsed. The older Trials
// card (plan and results, and an evaluator's status rows) is the trial detail
// of runs whose manifest has no `trial` record, so it sits with Run details.
export type RunPageCard =
  | "summary"
  | "run-details"
  | "trials"
  | "similar"
  | "evidence"
  | "files"
  | "stored-report"
  | "provenance";

export const RUN_PAGE_ORDER: readonly RunPageCard[] = [
  "summary",
  "run-details",
  "trials",
  "similar",
  "evidence",
  "files",
  "stored-report",
  "provenance",
];

// The Run details note links to the Evidence card. The viewer routes on the
// URL hash, so following "#evidence" would leave the open run for Run
// history in a multi-run report. The click is handled in place instead: the
// default navigation is always cancelled (the hash never changes), the card
// is scrolled into view, and focus moves to its heading so keyboard and
// screen-reader users land there. The element types are the few DOM members
// used, so tests can pass plain objects under Node.
export interface InPageClick {
  preventDefault(): void;
}

export interface InPageCard {
  scrollIntoView(options?: { block?: "start" | "center" | "end" | "nearest" }): void;
}

export interface InPageHeading {
  hasAttribute(name: string): boolean;
  setAttribute(name: string, value: string): void;
  focus(options?: { preventScroll?: boolean }): void;
}

export function goToCardInPlace(
  event: InPageClick,
  card: InPageCard | null,
  heading: InPageHeading | null,
): void {
  event.preventDefault();
  if (card === null) {
    return;
  }
  card.scrollIntoView({ block: "start" });
  if (heading === null) {
    return;
  }
  if (!heading.hasAttribute("tabindex")) {
    heading.setAttribute("tabindex", "-1");
  }
  heading.focus({ preventScroll: true });
}
