// SPDX-License-Identifier: Apache-2.0
import {
  EXT_SCENARIO_DESCRIPTION,
  EXT_WORLD,
  ROLE_EVALUATOR_RESULT,
  ROLE_EVIDENCE_MANIFEST,
  ROLE_OBSERVATION,
  ROLE_REVIEW_INSTRUCTIONS,
  ROLE_VIDEO,
} from "./roles.ts";
import { storedClockPlain, storedDayShort, storedDayText } from "./time.ts";

// Kind labels for the run report. Every function here is a pure display rule
// over stored text: it never adds a fact the results did not store, and the
// stored value stays one hover or one copy away. No DOM access, so tests can
// load this file under Node.

// The words a reader sees for a trial name's stem. The stored name is a slug;
// this is the same words with capital letters where a name needs them. It is
// a fallback until a results format stores a human title for the trial.
const PROPER: Record<string, string> = { mujoco: "MuJoCo", unitree: "Unitree" };

export function humanScenario(stem: string): string {
  const words = stem.split("-").filter((word) => word !== "");
  if (words.length === 0) {
    return stem;
  }
  const shown = words.map(function (word, index) {
    const lower = word.toLowerCase();
    if (PROPER[lower] !== undefined) {
      return PROPER[lower];
    }
    // A model word: one letter and digits reads in capitals (g1 -> G1); two
    // or more letters and digits capitalises only the first (go1 -> Go1).
    if (/^[a-z]\d+$/i.test(word)) {
      return word.toUpperCase();
    }
    if (/^[a-z]{2}\d+$/i.test(word)) {
      return word.charAt(0).toUpperCase() + word.slice(1).toLowerCase();
    }
    return index === 0 ? word.charAt(0).toUpperCase() + word.slice(1) : word;
  });
  return shown.join(" ");
}

// "-20" reads as "×20". The stored suffix stays in the stored name.
export function repeatChipText(suffix: string | null): string | null {
  if (suffix === null) {
    return null;
  }
  return "\u00d7" + suffix.replace(/^-/, "");
}

// A trial name split for display: its words, and the repeat chip.
export interface ScenarioLabel {
  words: string;
  chip: string | null;
}

export function scenarioLabel(name: string): ScenarioLabel {
  const match = /^(.*\S)(-\d+)$/.exec(name);
  if (match === null) {
    return { words: humanScenario(name), chip: null };
  }
  return { words: humanScenario(match[1]), chip: repeatChipText(match[2]) };
}

// "Unitree G1 stock MuJoCo out and back x20" as one string, for a tooltip or
// an accessible name.
export function scenarioText(name: string): string {
  const label = scenarioLabel(name);
  return label.chip === null ? label.words : label.words + " " + label.chip;
}

export interface DatedRun {
  id: string;
  startedAt: string | null;
}

export interface RunDate {
  // "11 Dec" or "11 Dec, 09:06": the date, plus the time when another run of
  // the same trial name shares the date.
  short: string;
  // "Run on 11 Dec" or "Run on 11 Dec, 09:06".
  label: string;
}

// How to name each run of ONE trial name outside its own page: by date. The
// year appears only when the runs span more than one year. Two runs on one
// date get the clock time too. A run with no stored time says so.
export interface RunDateOptions {
  // Always include the clock time (HH:MM), even when a single run occurs on a day.
  alwaysTime?: boolean;
}

export function runDates(runs: readonly DatedRun[], options: RunDateOptions = {}): Map<string, RunDate> {
  const days = runs.map((run) => storedDayText(run.startedAt));
  const years = new Set<string>();
  for (const day of days) {
    const match = day === null ? null : /(\d{4})$/.exec(day);
    if (match !== null) {
      years.add(match[1]);
    }
  }
  const withYear = years.size > 1;
  const perDay = new Map<string, number>();
  for (const day of days) {
    if (day !== null) {
      perDay.set(day, (perDay.get(day) ?? 0) + 1);
    }
  }
  const out = new Map<string, RunDate>();
  runs.forEach(function (run, index) {
    const day = days[index];
    if (day === null) {
      out.set(run.id, { short: "time not recorded", label: "Run (time not recorded)" });
      return;
    }
    let short = storedDayShort(run.startedAt, withYear) as string;
    if (options.alwaysTime === true || (perDay.get(day) ?? 0) > 1) {
      const clock = storedClockPlain(run.startedAt);
      if (clock !== null) {
        short += ", " + clock;
      }
    }
    out.set(run.id, { short: short, label: "Run on " + short });
  });
  return out;
}

// The first n characters of a hex id or digest. A value that is already short
// is shown as stored.
export function shortHex(value: string, n = 8): string {
  return value.length <= n + 1 ? value : value.slice(0, n) + "\u2026";
}

// What a reader calls each kind of saved file. The stored path stays in the
// tooltip and behind the copy button.
const ROLE_LABELS: Record<string, string> = {
  trial: "Trial setup",
  [ROLE_OBSERVATION]: "Robot observations",
  [ROLE_EVIDENCE_MANIFEST]: "Evidence index",
  [ROLE_VIDEO]: "Screencast",
  [ROLE_REVIEW_INSTRUCTIONS]: "Review instructions",
  [EXT_SCENARIO_DESCRIPTION]: "Scenario description",
  [EXT_WORLD]: "World document",
};

function titleWords(text: string): string {
  return text
    .split("-")
    .filter((word) => word !== "")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

export function fileLabel(role: string | null, evaluator: string | null): string {
  if (role === ROLE_EVALUATOR_RESULT) {
    return evaluator === null ? "Evaluator result" : titleWords(evaluator) + " result";
  }
  if (role !== null && ROLE_LABELS[role] !== undefined) {
    return ROLE_LABELS[role];
  }
  if (role === null || role === "") {
    return "Saved file";
  }
  const plain = role.replace(/[-_]+/g, " ");
  return plain.charAt(0).toUpperCase() + plain.slice(1);
}

// A short file-type word from the stored media type, or from the extension.
export function fileKind(mediaType: string | null, path: string): string | null {
  if (mediaType === "application/json") {
    return "JSON";
  }
  if (mediaType === "application/x-mcap") {
    return "MCAP";
  }
  const dot = path.lastIndexOf(".");
  return dot < 0 ? null : path.slice(dot + 1).toUpperCase();
}

// Relative time for a stored instant, or null when it is too old to read as
// "ago". The absolute time with its zone stays beside it.
export function relativeTime(iso: string, now: number): string | null {
  const then = Date.parse(iso);
  if (Number.isNaN(then)) {
    return null;
  }
  const seconds = Math.round((now - then) / 1000);
  if (seconds < 0) {
    return null;
  }
  if (seconds < 60) {
    return "just now";
  }
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) {
    return String(minutes) + " min ago";
  }
  const hours = Math.round(minutes / 60);
  if (hours < 24) {
    return hours === 1 ? "1 hour ago" : String(hours) + " hours ago";
  }
  const days = Math.round(hours / 24);
  if (days === 1) {
    return "yesterday";
  }
  return days < 14 ? String(days) + " days ago" : null;
}

export interface LabelledFile {
  role: string | null;
  evaluator: string | null;
  path: string;
}

// Words in a stored file name that say nothing beyond the label itself.
const PLAIN_WORDS = new Set(["observation", "observations", "manifest", "result", "results", "trial", "file", "data"]);

function stemWords(path: string): string[] {
  const base = path.slice(path.lastIndexOf("/") + 1);
  const dot = base.lastIndexOf(".");
  const stem = dot > 0 ? base.slice(0, dot) : base;
  return stem
    .toLowerCase()
    .split(/[-_.\s]+/)
    .filter((word) => word !== "" && !PLAIN_WORDS.has(word));
}

// One label per file, unique within the list. A label that only one file has
// stays as it is. Files that share a label get a word from their own stored
// file name, such as "Robot observations (sim)", leaving words all of them
// share aside; one of them may keep the plain label when its name adds no
// word. If that still leaves two the same, they are numbered in list order:
// "Robot observations 1", "Robot observations 2".
export function uniqueFileLabels(items: readonly LabelledFile[]): string[] {
  const base = items.map((item) => fileLabel(item.role, item.evaluator));
  const out = [...base];
  const groups = new Map<string, number[]>();
  base.forEach((label, index) => groups.set(label, [...(groups.get(label) ?? []), index]));
  for (const [label, indexes] of groups) {
    if (indexes.length < 2) {
      continue;
    }
    const words = indexes.map((index) => stemWords(items[index].path));
    const shared = words.reduce((common, list) => common.filter((word) => list.includes(word)));
    const extra = words.map((list) => list.filter((word) => !shared.includes(word)).join(" "));
    const tried = extra.map((word) => (word === "" ? label : label + " (" + word + ")"));
    const unique = new Set(tried).size === tried.length;
    indexes.forEach((index, at) => {
      out[index] = unique ? tried[at] : label + " " + String(at + 1);
    });
  }
  return out;
}

// Number any repeats in a list of labels, keeping the first of each as it is
// when it is the only one: ["A", "A", "B"] becomes ["A 1", "A 2", "B"].
export function numberRepeats(labels: readonly string[]): string[] {
  const counts = new Map<string, number>();
  for (const label of labels) {
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  const seen = new Map<string, number>();
  return labels.map((label) => {
    if ((counts.get(label) ?? 0) < 2) {
      return label;
    }
    const at = (seen.get(label) ?? 0) + 1;
    seen.set(label, at);
    return label + " " + String(at);
  });
}
