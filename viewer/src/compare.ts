// SPDX-License-Identifier: Apache-2.0
// Compare runs: the runs of one trial name, side by side. Every number here is
// arithmetic on stored values: the stored run verdicts, the stored start and
// completion times, and the finding counts the evaluator results store. The
// page adds no verdict of its own. No DOM access, so tests can load this file
// under Node.
import { newestFirst, trialNameParts, type EvaluatorMark, type HistoryRun } from "./history.ts";

export interface CompareRow {
  id: string;
  trial: string | null;
  verdict: string | null;
  startedAt: string | null;
  marks: EvaluatorMark[] | null;
  // Seconds from the stored start to the stored completion, or null when
  // either time is missing, does not parse, or runs backwards.
  trialSeconds: number | null;
  // Findings the run's evaluator results store, or null when a result was
  // not read.
  findings: number | null;
}

export interface CompareSummary {
  runs: number;
  passed: number;
  // Whole percent of runs whose stored verdict is PASS, or null with no runs.
  passPercent: number | null;
  timed: number;
  medianSeconds: number | null;
  minSeconds: number | null;
  maxSeconds: number | null;
  latest: CompareRow | null;
  // Sum over runs whose results were read, and how many runs that is.
  findings: number;
  findingsRuns: number;
  runsWithFindings: number;
  firstDay: string | null;
  lastDay: string | null;
}

export type SortKey = "run" | "started" | "trial-time" | "findings" | `evaluator:${string}`;
export type SortDirection = "ascending" | "descending";

export function trialSeconds(startedAt: string | null, completedAt: string | null): number | null {
  if (startedAt === null || completedAt === null) {
    return null;
  }
  const start = Date.parse(startedAt);
  const end = Date.parse(completedAt);
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) {
    return null;
  }
  return Math.round((end - start) / 1000);
}

export function compareRow(run: HistoryRun, findings: number | null): CompareRow {
  return {
    id: run.id,
    trial: run.trial,
    verdict: run.verdict,
    startedAt: run.startedAt,
    marks: run.marks,
    trialSeconds: trialSeconds(run.startedAt, run.completedAt),
    findings: findings,
  };
}

export function median(values: readonly number[]): number | null {
  if (values.length === 0) {
    return null;
  }
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  const value = sorted.length % 2 === 1 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
  return Math.round(value);
}

export function compareSummary(
  rows: readonly CompareRow[],
  dayOf: (startedAt: string | null) => string | null,
): CompareSummary {
  const ordered = newestFirst(rows);
  const passed = ordered.filter((row) => row.verdict === "PASS").length;
  const times = ordered.map((row) => row.trialSeconds).filter((value): value is number => value !== null);
  const read = ordered.filter((row) => row.findings !== null);
  const days = ordered.map((row) => dayOf(row.startedAt)).filter((day): day is string => day !== null);
  return {
    runs: ordered.length,
    passed: passed,
    passPercent: ordered.length === 0 ? null : Math.round((passed / ordered.length) * 100),
    timed: times.length,
    medianSeconds: median(times),
    minSeconds: times.length === 0 ? null : Math.min(...times),
    maxSeconds: times.length === 0 ? null : Math.max(...times),
    latest: ordered.length === 0 ? null : ordered[0],
    findings: read.reduce((sum, row) => sum + (row.findings as number), 0),
    findingsRuns: read.length,
    runsWithFindings: read.filter((row) => (row.findings as number) > 0).length,
    firstDay: days.length === 0 ? null : days[days.length - 1],
    lastDay: days.length === 0 ? null : days[0],
  };
}

// "6 min 40 s", "45 s", "1 h 2 min 5 s".
export function durationText(seconds: number | null): string | null {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0) {
    return null;
  }
  const whole = Math.round(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const rest = whole % 60;
  const parts: string[] = [];
  if (hours > 0) {
    parts.push(String(hours) + " h");
  }
  if (hours > 0 || minutes > 0) {
    parts.push(String(minutes) + " min");
  }
  parts.push(String(rest) + " s");
  return parts.join(" ");
}

// The first eight and last four characters, joined by an ellipsis.
export function shortRunId(id: string): string {
  return id.length <= 14 ? id : id.slice(0, 8) + "\u2026" + id.slice(-4);
}

// Other trial names with the same stem and a repeat suffix, by name.
export function repeatVariants(name: string, names: readonly string[]): string[] {
  const own = trialNameParts(name);
  return names
    .filter((other) => other !== name)
    .filter((other) => {
      const parts = trialNameParts(other);
      return parts.suffix !== null && parts.stem === own.stem;
    })
    .sort();
}

const VERDICT_ORDER: Record<string, number> = { FAIL: 0, INCONCLUSIVE: 1, PASS: 2, NONE: 3 };

function verdictRank(verdict: string | null | undefined): number {
  return verdict != null && verdict in VERDICT_ORDER ? VERDICT_ORDER[verdict] : -1;
}

// Missing values sort last in either direction. Ties keep newest first.
export function sortRows(rows: readonly CompareRow[], key: SortKey, direction: SortDirection): CompareRow[] {
  const base = newestFirst(rows);
  const value = (row: CompareRow): number | string | null => {
    if (key === "run") {
      return row.id.toLowerCase();
    }
    if (key === "started") {
      const ms = row.startedAt === null ? NaN : Date.parse(row.startedAt);
      return Number.isFinite(ms) ? ms : null;
    }
    if (key === "trial-time") {
      return row.trialSeconds;
    }
    if (key === "findings") {
      return row.findings;
    }
    const id = key.slice("evaluator:".length);
    const mark = (row.marks || []).find((item) => item.id === id);
    return mark ? verdictRank(mark.verdict) : null;
  };
  const sign = direction === "ascending" ? 1 : -1;
  return base
    .map((row, index) => ({ row, index, value: value(row) }))
    .sort((a, b) => {
      if (a.value === null && b.value === null) {
        return a.index - b.index;
      }
      if (a.value === null) {
        return 1;
      }
      if (b.value === null) {
        return -1;
      }
      if (a.value === b.value) {
        return a.index - b.index;
      }
      return (a.value < b.value ? -1 : 1) * sign;
    })
    .map((item) => item.row);
}

export interface TrendPoint {
  id: string;
  value: number | null;
  failed: boolean;
}

// Oldest to latest, one point per run. A failed run is one whose stored
// verdict is FAIL.
export function trendPoints(rows: readonly CompareRow[], measure: "trial-time" | "findings"): TrendPoint[] {
  return newestFirst(rows)
    .reverse()
    .map((row) => ({
      id: row.id,
      value: measure === "trial-time" ? row.trialSeconds : row.findings,
      failed: row.verdict === "FAIL",
    }));
}
