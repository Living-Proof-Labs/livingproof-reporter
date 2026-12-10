// SPDX-License-Identifier: Apache-2.0
// Display fields for the trials section. Manifest rows come from the evidence
// manifest: the plan's trial count, the manifest's trial count, and the trial
// result rows. Integrity rows come from an evaluator result that stores an
// integrity.trials list: the trial id and the test-system status. The page
// does not invent a row, a status, or a scenario verdict the file did not
// store. No DOM access, so tests can load this file under Node.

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
  if (section.plannedCount !== null) {
    rows.push({ label: "Planned trials", value: String(section.plannedCount) });
  }
  if (section.storedCount !== null) {
    rows.push({ label: "Stored trial count", value: String(section.storedCount) });
  }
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
