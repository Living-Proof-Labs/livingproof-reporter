// SPDX-License-Identifier: Apache-2.0
/* Built from viewer/src/run-files.ts. Edit that file, then run task viewer:build. */
(function(global, factory) {
	typeof exports === "object" && typeof module !== "undefined" ? factory(exports) : typeof define === "function" && define.amd ? define(["exports"], factory) : (global = typeof globalThis !== "undefined" ? globalThis : global || self, factory(global.LivingProofRun = {}));
})(this, function(exports) {
	Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });
	// src/run-files.ts
	function listEntries(index) {
		return (index && Array.isArray(index.runs) ? index.runs : []).map(function(entry) {
			const trial = entry.trial && typeof entry.trial === "object" ? entry.trial.name : entry.trial;
			return {
				id: entry.id,
				verdict: entry.verdict,
				trial: trial || null,
				startedAt: entry.started_at || null,
				manifest: entry.manifest,
				path: entry.path
			};
		});
	}
	function entryProblem(entry) {
		if (typeof entry.manifest === "string" && entry.manifest !== "") return null;
		if (typeof entry.path === "string" && entry.path !== "") return "This index entry points at a flat run file (" + entry.path + "), which is no longer supported; this viewer reads run folders (runs/<id>/run.json).";
		return "This index entry has no run.json manifest.";
	}
	function manifestUrl(entry) {
		return encodePath(safeRelative(entry.manifest));
	}
	function findArtifacts(run, query) {
		const wanted = query || {};
		return (run && Array.isArray(run.artifacts) ? run.artifacts : []).filter(function(artifact) {
			return (wanted.role === void 0 || artifact.role === wanted.role) && (wanted.producer === void 0 || artifact.producer === wanted.producer);
		});
	}
	function artifactEvaluator(artifact) {
		const producer = artifact ? artifact.producer : void 0;
		return typeof producer === "string" && producer !== "" && producer !== "verifier" ? producer : null;
	}
	function evaluatorResults(run, evaluatorId) {
		if (typeof evaluatorId !== "string" || evaluatorId === "" || evaluatorId === "verifier") return [];
		return findArtifacts(run, {
			role: "evaluator-result",
			producer: evaluatorId
		});
	}
	function artifactUrl(entry, artifact) {
		const manifest = safeRelative(entry.manifest);
		return encodePath(manifest.slice(0, manifest.lastIndexOf("/") + 1) + safeRelative(artifact.path));
	}
	function formatProblem(schema, run) {
		const expected = schema && schema.properties && schema.properties.format ? schema.properties.format.const : void 0;
		if (expected === void 0) return "The shipped run schema does not declare a run format.";
		if (!run || run.format !== expected) return "Unsupported run format " + JSON.stringify(run && run.format) + "; this viewer reads " + JSON.stringify(expected) + ".";
		return null;
	}
	function safeRelative(path) {
		if (typeof path !== "string" || path === "") throw new Error("path must be a non-empty string");
		if (path.startsWith("/") || path.includes("\\") || /^[A-Za-z]:/.test(path)) throw new Error("path must be relative with forward slashes: " + path);
		if (path.split("/").some(function(part) {
			return part === "" || part === "." || part === "..";
		})) throw new Error("path must be canonical and stay inside the run folder: " + path);
		return path;
	}
	function encodePath(path) {
		return path.split("/").map(function(part) {
			return encodeURIComponent(part);
		}).join("/");
	}
	exports.artifactEvaluator = artifactEvaluator;
	exports.artifactUrl = artifactUrl;
	exports.entryProblem = entryProblem;
	exports.evaluatorResults = evaluatorResults;
	exports.findArtifacts = findArtifacts;
	exports.formatProblem = formatProblem;
	exports.listEntries = listEntries;
	exports.manifestUrl = manifestUrl;
});
