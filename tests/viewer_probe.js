// SPDX-License-Identifier: Apache-2.0
// Runs the viewer's pure resolution helpers under Node for tests.
// stdin: {"index": ..., "runs": {"<manifest>": run.json, ...}, "schema": ...}
// stdout: what the viewer lists and which URL it opens for each evaluator result.
const path = require("path");
const files = require(path.resolve(__dirname, "../src/livingproof_reporter/static/run-files.js"));

let input = "";
process.stdin.on("data", (chunk) => (input += chunk));
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const out = [];
  for (const entry of files.listEntries(data.index)) {
    const entryProblem = files.entryProblem(entry);
    if (entryProblem) {
      out.push({ id: entry.id, trial: entry.trial, entryProblem: entryProblem, results: [] });
      continue;
    }
    const run = data.runs[files.manifestUrl(entry)];
    const record = {
      id: entry.id,
      trial: entry.trial,
      manifest: files.manifestUrl(entry),
      entryProblem: null,
    };
    record.formatProblem = files.formatProblem(data.schema, run);
    record.results = [];
    for (const evaluator of run.evaluators) {
      for (const id of evaluator.artifacts) {
        const artifact = files.artifactById(run, id);
        if (artifact && artifact.role === "evaluator-result") {
          record.results.push({ evaluator: evaluator.id, url: files.artifactUrl(entry, artifact) });
        }
      }
    }
    record.byQuery = files
      .findArtifacts(run, {
        role: "evaluator-result",
        evaluator: data.query ? data.query.evaluator : undefined,
      })
      .map((artifact) => files.artifactUrl(entry, artifact));
    out.push(record);
  }
  process.stdout.write(JSON.stringify(out));
});
