// SPDX-License-Identifier: Apache-2.0
// Similar runs: how one run sits among the other runs of its trial name. Every
// value is a stored value or arithmetic on stored values: the stored run
// verdicts, the stored start and completion times, and the finding counts the
// evaluator results store. The card adds no verdict wording of its own. No DOM
// access, so tests can load this file under Node.
import { median, type CompareRow } from "./compare.ts";
import { newestFirst } from "./history.ts";

// The most tiles the strip shows. Older runs stay one link away, on Compare.
export const SIMILAR_TILE_LIMIT = 12;

export interface SimilarView {
  // This run's place among the runs of its trial name, oldest first, from 1.
  position: number;
  total: number;
  // Runs stored after this one, and the newest of them, or null.
  later: { count: number; latest: CompareRow } | null;
  // The closest earlier run of the same trial name, or null for the earliest.
  previous: CompareRow | null;
  findings: {
    now: number | null;
    // Findings now minus the previous run's, or null when either is not read.
    delta: number | null;
  };
  duration: {
    nowSeconds: number | null;
    // Median of the earlier runs' times, and how many earlier runs have one.
    earlierMedianSeconds: number | null;
    earlierTimed: number;
    earlierRuns: number;
  };
  // Latest first, at most SIMILAR_TILE_LIMIT, always including this run.
  tiles: CompareRow[];
  tilesHidden: number;
}

export function similarView(rows: readonly CompareRow[], currentId: string): SimilarView | null {
  const ordered = newestFirst(rows);
  const at = ordered.findIndex((row) => row.id.toLowerCase() === currentId.toLowerCase());
  if (at < 0 || ordered.length < 2) {
    return null;
  }
  const current = ordered[at];
  const later = ordered.slice(0, at);
  const earlier = ordered.slice(at + 1);
  const previous = earlier.length === 0 ? null : earlier[0];
  const times = earlier.map((row) => row.trialSeconds).filter((value): value is number => value !== null);
  const delta =
    previous !== null && current.findings !== null && previous.findings !== null
      ? current.findings - previous.findings
      : null;
  let tiles = ordered.slice(0, SIMILAR_TILE_LIMIT);
  if (at >= SIMILAR_TILE_LIMIT) {
    tiles = [...ordered.slice(0, SIMILAR_TILE_LIMIT - 1), current];
  }
  return {
    position: ordered.length - at,
    total: ordered.length,
    later: later.length === 0 ? null : { count: later.length, latest: later[0] },
    previous: previous,
    findings: { now: current.findings, delta: delta },
    duration: {
      nowSeconds: current.trialSeconds,
      earlierMedianSeconds: median(times),
      earlierTimed: times.length,
      earlierRuns: earlier.length,
    },
    tiles: tiles,
    tilesHidden: ordered.length - tiles.length,
  };
}

// The newest run of a repeat variant that started before this run, or null
// when none did. Run ids sort by start time, so the ids decide.
export function closestEarlier(rows: readonly CompareRow[], currentId: string): CompareRow | null {
  const ordered = newestFirst(rows);
  if (ordered.length === 0) {
    return null;
  }
  const before = ordered.find((row) => row.id.toLowerCase() < currentId.toLowerCase());
  return before === undefined ? null : before;
}

// The earlier runs' time beside this run's. One timed run is its own time,
// not a median: "the 1 earlier run's time" or "1 of the 3 earlier runs has a
// time". Two or more timed runs give their median.
export function earlierTimeText(timed: number, runs: number, time: string): string {
  const all = timed === runs;
  if (timed === 1) {
    return all ? "the 1 earlier run\u2019s time: " + time : "1 of the " + String(runs) + " earlier runs has a time: " + time;
  }
  const of = all ? "the " + String(runs) : String(timed) + " of the " + String(runs);
  return "median of " + of + " earlier runs: " + time;
}

// "+2", "−4", or "no change". A true minus sign, not a hyphen.
export function deltaText(delta: number): string {
  if (delta === 0) {
    return "no change";
  }
  return (delta > 0 ? "+" : "\u2212") + String(Math.abs(delta));
}

// A tile date without the year when every run in the strip shares one year.
export function tileDay(day: string | null, sameYear: boolean): string | null {
  if (day === null) {
    return null;
  }
  return sameYear ? day.replace(/\s+\d{4}$/, "") : day;
}

export function sameYear(days: readonly (string | null)[]): boolean {
  const years = new Set<string>();
  for (const day of days) {
    const match = day === null ? null : /(\d{4})$/.exec(day);
    if (match !== null) {
      years.add(match[1]);
    }
  }
  return years.size <= 1;
}
