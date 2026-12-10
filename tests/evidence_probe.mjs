// SPDX-License-Identifier: Apache-2.0
// stdin: {"artifacts": run artifacts, "manifest"?: run.json path}
// stdout: the observation rows, and the relative artifact URLs when a manifest is given.
import { observationRows } from "../viewer/src/evidence.ts";
import { artifactUrl } from "../viewer/src/run-files.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const rows = observationRows(data.artifacts);
  const manifest = typeof data.manifest === "string" ? data.manifest : null;
  let urls = null;
  let fileUrls = null;
  if (manifest !== null) {
    const entry = { manifest: manifest };
    urls = rows.map((row) => artifactUrl(entry, { path: row.path }));
    const stored = Array.isArray(data.artifacts) ? data.artifacts : [];
    fileUrls = stored
      .filter((artifact) => {
        return (
          artifact &&
          artifact.role === "observation" &&
          typeof artifact.path === "string" &&
          artifact.path !== ""
        );
      })
      .map((artifact) => artifactUrl(entry, artifact));
  }
  process.stdout.write(JSON.stringify({ rows: rows, urls: urls, fileUrls: fileUrls }));
});
