// SPDX-License-Identifier: Apache-2.0
// Pure helpers that resolve a run's files from its run.json `artifacts`.
// The viewer never guesses paths: it lists runs from the index `manifest` entries and
// finds files by role and producer. No DOM access, so the built file also runs under Node.
import type { ArtifactRole, ExtensionRole } from "./roles.ts";

export function listEntries(index: any): any[] {
  const runs = index && Array.isArray(index.runs) ? index.runs : [];
  return runs.map(function (entry: any) {
    const trial = entry.trial && typeof entry.trial === "object" ? entry.trial.name : entry.trial;
    return {
      id: entry.id,
      verdict: entry.verdict,
      trial: trial || null,
      startedAt: entry.started_at || null,
      manifest: entry.manifest,
      path: entry.path,
    };
  });
}

// Runs written before the run-folder layout were single flat files listed by `path`.
// Explain that instead of failing on the missing `manifest`.
export function entryProblem(entry: any): string | null {
  if (typeof entry.manifest === "string" && entry.manifest !== "") {
    return null;
  }
  if (typeof entry.path === "string" && entry.path !== "") {
    return (
      "This index entry points at a flat run file (" +
      entry.path +
      "), which is no " +
      "longer supported; this viewer reads run folders (runs/<id>/run.json)."
    );
  }
  return "This index entry has no run.json manifest.";
}

export function manifestUrl(entry: any): string {
  return encodePath(safeRelative(entry.manifest));
}

export interface ArtifactQuery {
  role?: ArtifactRole | ExtensionRole;
  producer?: unknown;
}

export function findArtifacts(run: any, query?: ArtifactQuery): any[] {
  const wanted: ArtifactQuery = query || {};
  const artifacts = run && Array.isArray(run.artifacts) ? run.artifacts : [];
  return artifacts.filter(function (artifact: any) {
    return (
      (wanted.role === undefined || artifact.role === wanted.role) &&
      (wanted.producer === undefined || artifact.producer === wanted.producer)
    );
  });
}

// The evaluator that produced a file, or null for the verifier's own files.
export function artifactEvaluator(artifact: any): string | null {
  const producer = artifact ? artifact.producer : undefined;
  return typeof producer === "string" && producer !== "" && producer !== "verifier" ? producer : null;
}

// An evaluator's stored results: the evaluator-result files it produced.
export function evaluatorResults(run: any, evaluatorId: unknown): any[] {
  if (typeof evaluatorId !== "string" || evaluatorId === "" || evaluatorId === "verifier") {
    return [];
  }
  return findArtifacts(run, { role: "evaluator-result", producer: evaluatorId });
}

// URL of an artifact: the folder of its run.json plus the artifact's own relative path.
export function artifactUrl(entry: any, artifact: any): string {
  const manifest = safeRelative(entry.manifest);
  const folder = manifest.slice(0, manifest.lastIndexOf("/") + 1);
  return encodePath(folder + safeRelative(artifact.path));
}

// The shipped schema pins the run format; refuse to render anything else as a run.
export function formatProblem(schema: any, run: any): string | null {
  const expected =
    schema && schema.properties && schema.properties.format
      ? schema.properties.format.const
      : undefined;
  if (expected === undefined) {
    return "The shipped run schema does not declare a run format.";
  }
  if (!run || run.format !== expected) {
    return (
      "Unsupported run format " +
      JSON.stringify(run && run.format) +
      "; this viewer reads " +
      JSON.stringify(expected) +
      "."
    );
  }
  return null;
}

export interface RunFiles {
  listEntries: typeof listEntries;
  entryProblem: typeof entryProblem;
  manifestUrl: typeof manifestUrl;
  findArtifacts: typeof findArtifacts;
  artifactEvaluator: typeof artifactEvaluator;
  evaluatorResults: typeof evaluatorResults;
  artifactUrl: typeof artifactUrl;
  formatProblem: typeof formatProblem;
}

function safeRelative(path: unknown): string {
  if (typeof path !== "string" || path === "") {
    throw new Error("path must be a non-empty string");
  }
  if (path.startsWith("/") || path.includes("\\") || /^[A-Za-z]:/.test(path)) {
    throw new Error("path must be relative with forward slashes: " + path);
  }
  const parts = path.split("/");
  if (
    parts.some(function (part) {
      return part === "" || part === "." || part === "..";
    })
  ) {
    throw new Error("path must be canonical and stay inside the run folder: " + path);
  }
  return path;
}

function encodePath(path: string): string {
  return path
    .split("/")
    .map(function (part) {
      return encodeURIComponent(part);
    })
    .join("/");
}
