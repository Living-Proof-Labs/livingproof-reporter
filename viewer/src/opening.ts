// SPDX-License-Identifier: Apache-2.0
// The opening of one stored run: its name, its stored start time, and whether
// the evaluators are satisfied. The page draws only stored fields. No DOM, so
// tests can load this file under Node.

import { storedTimeText, type StoredTimeText } from "./time.ts";

export interface OpeningTime {
  missing: boolean;
  // Null when no time was stored. A stored string that does not parse stays
  // in `shown` with datetime null, so the page can leave that text unchanged.
  shown: StoredTimeText | null;
}

export interface SatisfactionLine {
  text: string;
  // True when every counted result stored no findings.
  quiet: boolean;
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

function plural(count: number, singular: string, pluralWord: string): string {
  return String(count) + " " + (count === 1 ? singular : pluralWord);
}

// Report chrome, not an evaluator's words. One quiet evaluator reads as
// "The evaluator is satisfied." Two or more use the earlier report's
// "All {n} evaluators are satisfied." A result with findings uses that
// report's problem count, with ordinary English plurals. An empty list
// means the run stored no evaluators.
export interface LoadedFindings {
  findings: number;
  loaded: boolean;
}

// One evaluator may store more than one result. Each result contributes the
// finding count the page already accepted. A result that did not load keeps
// that evaluator off the satisfaction line.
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

// No line when any evaluator did not load. Otherwise the stored finding counts.
export function satisfactionFromLoads(loads: readonly LoadedFindings[]): SatisfactionLine | null {
  const counts: number[] = [];
  for (const load of loads) {
    if (!load.loaded) {
      return null;
    }
    counts.push(load.findings);
  }
  return satisfactionLine(counts);
}

export function satisfactionLine(findingCounts: readonly number[]): SatisfactionLine | null {
  if (findingCounts.length === 0) {
    return null;
  }
  let troubled = 0;
  let problems = 0;
  for (const count of findingCounts) {
    if (count > 0) {
      troubled += 1;
      problems += count;
    }
  }
  if (troubled === 0) {
    return {
      quiet: true,
      text:
        findingCounts.length === 1
          ? "The evaluator is satisfied."
          : "All " + String(findingCounts.length) + " evaluators are satisfied.",
    };
  }
  return {
    quiet: false,
    text:
      plural(troubled, "evaluator", "evaluators") +
      " reported " +
      plural(problems, "problem", "problems") +
      ".",
  };
}
