// SPDX-License-Identifier: Apache-2.0
// Pure helpers that resolve a run's files from its run.json `artifacts`.
// The viewer never guesses paths: it lists runs from the index `manifest` entries and
// finds files by role, evaluator and trial. No DOM access, so it also runs under Node.
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.LivingProofRun = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function safeRelative(path) {
    if (typeof path !== "string" || path === "") {
      throw new Error("path must be a non-empty string");
    }
    if (path.startsWith("/") || path.includes("\\") || /^[A-Za-z]:/.test(path)) {
      throw new Error("path must be relative with forward slashes: " + path);
    }
    const parts = path.split("/");
    if (parts.some(function (part) { return part === "" || part === "." || part === ".."; })) {
      throw new Error("path must be canonical and stay inside the run folder: " + path);
    }
    return path;
  }

  function encodePath(path) {
    return path.split("/").map(encodeURIComponent).join("/");
  }

  // Index entries are { id, verdict, trial: {name}, started_at, manifest }.
  function listEntries(index) {
    const runs = index && Array.isArray(index.runs) ? index.runs : [];
    return runs.map(function (entry) {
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
  function entryProblem(entry) {
    if (typeof entry.manifest === "string" && entry.manifest !== "") {
      return null;
    }
    if (typeof entry.path === "string" && entry.path !== "") {
      return "This index entry points at a flat run file (" + entry.path + "), which is no " +
        "longer supported; this viewer reads run folders (runs/<id>/run.json).";
    }
    return "This index entry has no run.json manifest.";
  }

  function manifestUrl(entry) {
    return encodePath(safeRelative(entry.manifest));
  }

  function findArtifacts(run, query) {
    const wanted = query || {};
    const artifacts = run && Array.isArray(run.artifacts) ? run.artifacts : [];
    return artifacts.filter(function (artifact) {
      return (
        (wanted.role === undefined || artifact.role === wanted.role) &&
        (wanted.evaluator === undefined || artifact.evaluator === wanted.evaluator) &&
        (wanted.trial === undefined || artifact.trial === wanted.trial)
      );
    });
  }

  function artifactById(run, id) {
    return findArtifacts(run).find(function (artifact) { return artifact.id === id; }) || null;
  }

  // URL of an artifact: the folder of its run.json plus the artifact's own relative path.
  function artifactUrl(entry, artifact) {
    const manifest = safeRelative(entry.manifest);
    const folder = manifest.slice(0, manifest.lastIndexOf("/") + 1);
    return encodePath(folder + safeRelative(artifact.path));
  }

  // The shipped schema pins the run format; refuse to render anything else as a run.
  function formatProblem(schema, run) {
    const expected = schema && schema.properties && schema.properties.format
      ? schema.properties.format.const
      : undefined;
    if (expected === undefined) {
      return "The shipped run schema does not declare a run format.";
    }
    if (!run || run.format !== expected) {
      return "Unsupported run format " + JSON.stringify(run && run.format) +
        "; this viewer reads " + JSON.stringify(expected) + ".";
    }
    return null;
  }

  return {
    listEntries: listEntries,
    entryProblem: entryProblem,
    manifestUrl: manifestUrl,
    findArtifacts: findArtifacts,
    artifactById: artifactById,
    artifactUrl: artifactUrl,
    formatProblem: formatProblem,
  };
});
