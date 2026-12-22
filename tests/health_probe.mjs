// SPDX-License-Identifier: Apache-2.0
// stdin: {"parse": [raw, ...], "find": [{"artifacts": [...], "evaluatorId": str, "result": obj}, ...]}
// stdout: {"parsed": [...], "found": [...]}
import { findHealthJsonArtifact, parseHealthData } from "../viewer/src/health.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const parsed = (data.parse || []).map((raw) => parseHealthData(raw));
  const found = (data.find || []).map((item) =>
    findHealthJsonArtifact(item.artifacts || [], item.evaluatorId || "", item.result ?? null),
  );
  process.stdout.write(JSON.stringify({ parsed, found }));
});
