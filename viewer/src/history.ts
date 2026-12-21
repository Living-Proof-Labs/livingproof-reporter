// SPDX-License-Identifier: Apache-2.0
// Run history: every run the results hold, newest first, and the trial names
// those runs share. One run is one trial, so the trial name is the key that
// groups similar runs. Run ids are UUIDv7, so sorting by id sorts by start
// time. Only stored values are used: the index entry and each run's stored
// evaluator verdicts. No DOM access, so tests can load this file under Node.

import { scenarioText } from "./friendly.ts";
import { storedParticipation, type Participation } from "./participation.ts";

export interface EvaluatorMark {
  id: string;
  verdict: string | null;
  // The stored participation, or null for a legacy entry.
  participation: Participation | null;
}

export interface HistoryRun {
  id: string;
  trial: string | null;
  verdict: string | null;
  startedAt: string | null;
  // The stored provenance.completed_at from run.json, or null.
  completedAt: string | null;
  // Null when the run's run.json could not be read. An empty list is a run
  // that stores no evaluators.
  marks: EvaluatorMark[] | null;
  // Stored world.id (preferring index.json entry.world over run.json world), or null.
  worldId: string | null;
  // Optional stored world.title from index.json or run.json, or null.
  worldTitle: string | null;
}

export interface StoredWorldRef {
  id: string | null;
  title: string | null;
}

export interface VerdictCount {
  verdict: string;
  label: string;
  count: number;
}

export interface WorldGroup {
  // Stored world.id, or null for scenarios whose latest run records no world.
  worldId: string | null;
  // Display title: resolved stored title, humanized worldId, or NO_WORLD_LABEL.
  title: string;
  trials: TrialName[];
  runCount: number;
  // Latest-run-per-scenario verdict roll-up; counts always sum to trials.length.
  rollup: VerdictCount[];
}

export interface TrialName {
  name: string;
  count: number;
  latest: HistoryRun;
}

export interface DayGroup {
  // The readable day, or null for runs whose start time is not recorded.
  day: string | null;
  runs: HistoryRun[];
}

export interface TrialNameParts {
  stem: string;
  // The repeat suffix with its hyphen, such as "-10", or null.
  suffix: string | null;
}

function text(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

// The index stores the trial as { name } in the current format. An older
// index stored the bare name. Either is read; anything else is no name.
export function entryTrialName(trial: unknown): string | null {
  if (typeof trial === "string") {
    return text(trial);
  }
  if (trial !== null && typeof trial === "object") {
    return text((trial as { name?: unknown }).name);
  }
  return null;
}

// The stored evaluator verdicts, in the order run.json lists them.
export function evaluatorMarks(run: unknown): EvaluatorMark[] {
  const evaluators = run && typeof run === "object" ? (run as { evaluators?: unknown }).evaluators : null;
  if (!Array.isArray(evaluators)) {
    return [];
  }
  const marks: EvaluatorMark[] = [];
  for (const evaluator of evaluators) {
    if (evaluator === null || typeof evaluator !== "object") {
      continue;
    }
    const id = text((evaluator as { id?: unknown }).id);
    if (id === null) {
      continue;
    }
    marks.push({
      id: id,
      verdict: text((evaluator as { verdict?: unknown }).verdict),
      participation: storedParticipation(evaluator),
    });
  }
  return marks;
}

function storedCompletedAt(run: unknown): string | null {
  if (run === null || typeof run !== "object") {
    return null;
  }
  const provenance = (run as { provenance?: unknown }).provenance;
  if (provenance === null || typeof provenance !== "object") {
    return null;
  }
  return text((provenance as { completed_at?: unknown }).completed_at);
}

function readWorldRef(value: unknown): StoredWorldRef {
  if (typeof value === "string") {
    return { id: text(value), title: null };
  }
  if (value !== null && typeof value === "object" && !Array.isArray(value)) {
    const record = value as { id?: unknown; title?: unknown };
    return { id: text(record.id), title: text(record.title) };
  }
  return { id: null, title: null };
}

// Prefer entry.world from index.json when present; otherwise fall back to
// run.json's stored world reference.
export function storedWorldRef(entry: unknown, run: unknown | null): StoredWorldRef {
  const entryWorld =
    entry !== null && typeof entry === "object" ? (entry as { world?: unknown }).world : null;
  const runWorld =
    run !== null && typeof run === "object" ? (run as { world?: unknown }).world : null;
  const primary = readWorldRef(entryWorld);
  const secondary = readWorldRef(runWorld);
  const id = primary.id ?? secondary.id;
  const title =
    primary.title ??
    (primary.id === null || secondary.id === null || primary.id === secondary.id
      ? secondary.title
      : null);
  return { id: id, title: title };
}

export function historyRun(entry: unknown, run: unknown | null): HistoryRun {
  const stored = (entry && typeof entry === "object" ? entry : {}) as {
    id?: unknown;
    trial?: unknown;
    verdict?: unknown;
    started_at?: unknown;
    startedAt?: unknown;
  };
  const world = storedWorldRef(entry, run);
  return {
    id: text(stored.id) ?? "",
    trial: entryTrialName(stored.trial),
    verdict: text(stored.verdict),
    startedAt: text(stored.started_at) ?? text(stored.startedAt),
    completedAt: storedCompletedAt(run),
    marks: run === null ? null : evaluatorMarks(run),
    worldId: world.id,
    worldTitle: world.title,
  };
}

// UUIDv7 ids compare as text in time order. Lower case keeps that true for
// ids stored in either case.
export function newestFirst<T extends { id: string }>(runs: readonly T[]): T[] {
  return [...runs].sort(function (a, b) {
    const left = a.id.toLowerCase();
    const right = b.id.toLowerCase();
    if (left === right) {
      return 0;
    }
    return left < right ? 1 : -1;
  });
}

// A trailing "-<digits>" is the repeat suffix that tells variants apart.
export function trialNameParts(name: string): TrialNameParts {
  const match = /^(.*\S)(-\d+)$/.exec(name);
  if (match === null) {
    return { stem: name, suffix: null };
  }
  return { stem: match[1], suffix: match[2] };
}

// Each trial name once, by name, with how many runs it has and its newest
// run. Runs with no trial name are left off this list; they stay on the run
// list.
export function trialNames(runs: readonly HistoryRun[]): TrialName[] {
  const byName = new Map<string, HistoryRun[]>();
  for (const run of runs) {
    if (run.trial === null) {
      continue;
    }
    const list = byName.get(run.trial);
    if (list) {
      list.push(run);
    } else {
      byName.set(run.trial, [run]);
    }
  }
  const names = [...byName.keys()].sort();
  return names.map(function (name) {
    const list = newestFirst(byName.get(name) as HistoryRun[]);
    return { name: name, count: list.length, latest: list[0] };
  });
}

// The short form used in "Compare … runs": the name without the hyphen-
// separated words every listed name starts with. A single name stays whole.
export function shortTrialNames(names: readonly string[]): Map<string, string> {
  const shown = new Map<string, string>();
  if (names.length < 2) {
    for (const name of names) {
      shown.set(name, name);
    }
    return shown;
  }
  const split = names.map(function (name) {
    return name.split("-");
  });
  let shared = 0;
  const shortest = Math.min(...split.map((words) => words.length));
  while (shared < shortest - 1) {
    const word = split[0][shared];
    if (!split.every((words) => words[shared] === word)) {
      break;
    }
    shared += 1;
  }
  names.forEach(function (name, index) {
    shown.set(name, split[index].slice(shared).join("-"));
  });
  return shown;
}

// Consecutive runs that share a readable day form one group. The runs keep
// the order they are given in, so newest-first runs give newest-first days.
export function dayGroups(
  runs: readonly HistoryRun[],
  dayOf: (startedAt: string | null) => string | null,
): DayGroup[] {
  const groups: DayGroup[] = [];
  for (const run of runs) {
    const day = dayOf(run.startedAt);
    const last = groups[groups.length - 1];
    if (last && last.day === day) {
      last.runs.push(run);
    } else {
      groups.push({ day: day, runs: [run] });
    }
  }
  return groups;
}

// "Find a run": a case-insensitive match on the trial name, the scenario in
// words, or the run id.
export function filterRuns(runs: readonly HistoryRun[], query: string): HistoryRun[] {
  const wanted = query.trim().toLowerCase();
  if (wanted === "") {
    return [...runs];
  }
  return runs.filter(function (run) {
    return (
      (run.trial !== null &&
        (run.trial.toLowerCase().includes(wanted) || scenarioText(run.trial).toLowerCase().includes(wanted))) ||
      run.id.toLowerCase().includes(wanted)
    );
  });
}

// Evaluator ids in the order their marks appear, first seen first.
export function markOrder(runs: readonly Pick<HistoryRun, "marks">[]): string[] {
  const order: string[] = [];
  for (const run of runs) {
    for (const mark of run.marks || []) {
      if (!order.includes(mark.id)) {
        order.push(mark.id);
      }
    }
  }
  return order;
}

export function runCountText(count: number): string {
  return count === 1 ? "1 run" : String(count) + " runs";
}

// The history index says, beside `runs`, the limit it was read with and
// whether more runs exist beyond it (livingproof-results 4.4.0). The list is
// cut off only when `more_available` is true and `limit` is a whole number;
// a missing or null limit, or an index from before those fields, is the
// whole list. Returns the limit when cut off, otherwise null.
export function historyCap(index: unknown): number | null {
  if (index === null || typeof index !== "object") {
    return null;
  }
  const { limit, more_available: more } = index as { limit?: unknown; more_available?: unknown };
  if (more !== true || typeof limit !== "number" || !Number.isInteger(limit) || limit < 1) {
    return null;
  }
  return limit;
}

// "Latest 20 runs, more available" for a cut-off history, the plain count otherwise.
export function historyCountText(count: number, cap: number | null): string {
  if (cap === null) {
    return runCountText(count);
  }
  return (count === 1 ? "Latest run" : "Latest " + String(count) + " runs") + ", more available";
}

// Page links stay inside the static page: the fragment names the view.
export function runHref(id: string, evaluatorId?: string | null): string {
  const base = "#run=" + encodeURIComponent(id);
  if (typeof evaluatorId === "string" && evaluatorId !== "") {
    return base + "&evaluator=" + encodeURIComponent(evaluatorId);
  }
  return base;
}

export function compareHref(name: string): string {
  return "#compare=" + encodeURIComponent(name);
}

export type HistoryRoute =
  | { view: "history" }
  | { view: "run"; id: string; evaluator?: string }
  | { view: "compare"; trial: string };

function decodeFragmentValue(raw: string): string | null {
  try {
    return decodeURIComponent(raw);
  } catch {
    return null;
  }
}

function parseFragmentParams(raw: string): {
  runValues: string[];
  evaluatorValues: string[];
  badRun: boolean;
  badEvaluator: boolean;
  hasOtherView: boolean;
} {
  const runValues: string[] = [];
  const evaluatorValues: string[] = [];
  let badRun = false;
  let badEvaluator = false;
  let hasOtherView = false;
  for (const part of raw.split("&")) {
    const at = part.indexOf("=");
    if (at <= 0) {
      continue;
    }
    const key = part.slice(0, at);
    const decoded = decodeFragmentValue(part.slice(at + 1));
    if (key === "run") {
      if (decoded === null) {
        badRun = true;
      } else if (decoded !== "") {
        runValues.push(decoded);
      }
    } else if (key === "evaluator") {
      if (decoded === null) {
        badEvaluator = true;
      } else if (decoded !== "") {
        evaluatorValues.push(decoded);
      }
    } else if (key === "compare") {
      hasOtherView = true;
    }
  }
  return { runValues, evaluatorValues, badRun, badEvaluator, hasOtherView };
}

export function parseRoute(hash: string): HistoryRoute {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  if (raw === "") {
    return { view: "history" };
  }
  const params = parseFragmentParams(raw);
  if (raw.startsWith("compare=") && !params.badRun && params.runValues.length === 0 && !params.badEvaluator && params.evaluatorValues.length === 0) {
    const value = decodeFragmentValue(raw.slice("compare=".length));
    return value !== null && value !== "" ? { view: "compare", trial: value } : { view: "history" };
  }
  if (!params.badRun && !params.hasOtherView && params.runValues.length === 1) {
    if (!params.badEvaluator && params.evaluatorValues.length === 1) {
      return { view: "run", id: params.runValues[0], evaluator: params.evaluatorValues[0] };
    }
    return { view: "run", id: params.runValues[0] };
  }
  return { view: "history" };
}

// On a single-run report, honour #run=<thisId>&evaluator=<eid> and bare
// #evaluator=<eid>, while ignoring a run link that names a different run.
export function singleRunEvaluator(hash: string, runId: string): string | null {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  if (raw === "" || raw.startsWith("compare=")) {
    return null;
  }
  const params = parseFragmentParams(raw);
  if (params.hasOtherView || params.badRun || params.badEvaluator || params.evaluatorValues.length !== 1) {
    return null;
  }
  if (params.runValues.length === 1) {
    return params.runValues[0] === runId ? params.evaluatorValues[0] : null;
  }
  if (params.runValues.length === 0) {
    return params.evaluatorValues[0];
  }
  return null;
}

export const NO_WORLD_LABEL = "No world recorded";
export const NO_WORLD_STORAGE_KEY = "__none__";
export const WORLD_GROUP_MIN_SCENARIOS = 6;

// Deterministic fallback when no stored world title is available. No hardcoded
// world-name map: splits on hyphens/underscores/spaces and capitalizes the first word.
export function humanWorldTitle(worldId: string): string {
  const words = worldId.split(/[-_\s]+/).filter((word) => word !== "");
  if (words.length === 0) {
    return worldId;
  }
  return words
    .map((word, index) => (index === 0 ? word.charAt(0).toUpperCase() + word.slice(1) : word))
    .join(" ");
}

export function worldStorageKey(worldId: string | null): string {
  return worldId === null ? NO_WORLD_STORAGE_KEY : worldId;
}

export function scenarioCountText(count: number): string {
  return count === 1 ? "1 scenario" : String(count) + " scenarios";
}

function verdictLabel(verdict: string): string {
  if (verdict === "PASS") {
    return "passed";
  }
  if (verdict === "FAIL") {
    return "failed";
  }
  return verdict.toLowerCase().replace(/[_-]+/g, " ");
}

// Count stored verdicts from each scenario's latest run (never inventing a
// synthetic world verdict). Always includes PASS and FAIL, plus any other
// verdict bucket whenever its count > 0 so counts always sum to trials.length.
export function latestRunRollup(trials: readonly TrialName[]): VerdictCount[] {
  let passed = 0;
  let failed = 0;
  const other = new Map<string, number>();
  for (const item of trials) {
    const verdict = item.latest.verdict ?? "UNKNOWN";
    if (verdict === "PASS") {
      passed += 1;
    } else if (verdict === "FAIL") {
      failed += 1;
    } else {
      other.set(verdict, (other.get(verdict) ?? 0) + 1);
    }
  }
  const rollup: VerdictCount[] = [
    { verdict: "PASS", label: "passed", count: passed },
    { verdict: "FAIL", label: "failed", count: failed },
  ];
  const extraKeys = [...other.keys()].sort((a, b) => {
    if (a === "INCONCLUSIVE") return -1;
    if (b === "INCONCLUSIVE") return 1;
    return a.localeCompare(b);
  });
  for (const verdict of extraKeys) {
    const count = other.get(verdict) ?? 0;
    if (count > 0) {
      rollup.push({ verdict: verdict, label: verdictLabel(verdict), count: count });
    }
  }
  return rollup;
}

// Group scenarios by their latest run's stored world.id so a scenario that
// spans worlds never duplicates across groups. Worlds sort alphabetically by
// display title, with "No world recorded" always last.
export function worldGroups(
  trials: readonly TrialName[],
  worldTitles?: ReadonlyMap<string, string>,
): WorldGroup[] {
  const byWorld = new Map<string | null, TrialName[]>();
  const inlineTitles = new Map<string, string>();
  for (const item of trials) {
    const key = item.latest.worldId;
    if (key !== null && item.latest.worldTitle !== null && !inlineTitles.has(key)) {
      inlineTitles.set(key, item.latest.worldTitle);
    }
    const list = byWorld.get(key);
    if (list) {
      list.push(item);
    } else {
      byWorld.set(key, [item]);
    }
  }
  const groups: WorldGroup[] = [];
  for (const [worldId, items] of byWorld.entries()) {
    let title: string;
    if (worldId === null) {
      title = NO_WORLD_LABEL;
    } else {
      const storedTitle = inlineTitles.get(worldId) ?? worldTitles?.get(worldId) ?? null;
      title =
        storedTitle !== null && storedTitle.trim() !== ""
          ? storedTitle.trim()
          : humanWorldTitle(worldId);
    }
    const runCount = items.reduce((sum, item) => sum + item.count, 0);
    groups.push({
      worldId: worldId,
      title: title,
      trials: items,
      runCount: runCount,
      rollup: latestRunRollup(items),
    });
  }
  groups.sort(function (a, b) {
    if (a.worldId === null && b.worldId === null) {
      return 0;
    }
    if (a.worldId === null) {
      return 1;
    }
    if (b.worldId === null) {
      return -1;
    }
    const cmp = a.title.localeCompare(b.title, undefined, { sensitivity: "base" });
    return cmp !== 0 ? cmp : a.worldId.localeCompare(b.worldId);
  });
  return groups;
}

// Keep the flat list when no run records a world, when there is <= 1 world
// group, or when there are <= 5 scenarios.
export function shouldGroupByWorld(groups: readonly WorldGroup[]): boolean {
  const hasRecordedWorld = groups.some((group) => group.worldId !== null);
  if (!hasRecordedWorld || groups.length <= 1) {
    return false;
  }
  const totalScenarios = groups.reduce((sum, group) => sum + group.trials.length, 0);
  return totalScenarios >= WORLD_GROUP_MIN_SCENARIOS;
}
