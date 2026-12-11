// SPDX-License-Identifier: Apache-2.0
// The opening of one stored run: its name and its stored start time. The page
// draws only stored fields and adds no verdict wording of its own. No DOM, so
// tests can load this file under Node.

import { storedTimeText, type StoredTimeText } from "./time.ts";

export interface OpeningTime {
  missing: boolean;
  // Null when no time was stored. A stored string that does not parse stays
  // in `shown` with datetime null, so the page can leave that text unchanged.
  shown: StoredTimeText | null;
}

function textOrNull(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

function objectRecord(value: unknown): Record<string, unknown> | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

// The stored trial name. The run id is the fallback when that name was not
// stored. Empty when the run stored neither, so the page can use the index id.
export function openingTitle(run: unknown): string {
  const record = objectRecord(run);
  if (record === null) {
    return "";
  }
  const trial = objectRecord(record.trial);
  const name = trial ? textOrNull(trial.name) : null;
  if (name !== null) {
    return name;
  }
  return textOrNull(record.id) || "";
}

// started_at is the run's stored time. A missing value is not filled from
// provenance or from an evaluator clock.
export function openingTime(value: unknown): OpeningTime {
  const shown = storedTimeText(value);
  if (shown === null) {
    return { missing: true, shown: null };
  }
  return { missing: false, shown: shown };
}

// One evaluator may store more than one result. Each result contributes the
// finding count the page already accepted. A result that did not load is
// marked not loaded, so the caller knows the count was not read.
export interface LoadedFindings {
  findings: number;
  loaded: boolean;
}

export function countedFindings(results: readonly LoadedFindings[]): LoadedFindings {
  if (results.length === 0) {
    return { findings: 0, loaded: false };
  }
  let findings = 0;
  let loaded = true;
  for (const result of results) {
    if (result.loaded) {
      findings += result.findings;
    } else {
      loaded = false;
    }
  }
  return { findings, loaded };
}
