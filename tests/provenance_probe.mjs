// SPDX-License-Identifier: Apache-2.0
// stdin: {"provenance": the run's provenance object, or null}
// stdout: the Provenance rows those stored fields produce.
import { provenanceRows } from "../viewer/src/provenance.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  process.stdout.write(JSON.stringify({ rows: provenanceRows(data.provenance) }));
});
