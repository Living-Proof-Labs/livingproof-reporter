// SPDX-License-Identifier: Apache-2.0
// stdin: {"manifest"?: evidence-manifest JSON, "result"?: evaluator-result JSON}
// stdout: the trials section from the manifest, and the integrity trials from
// the result. A missing key stays null. The page does not invent either.
import {
  integrityTrials,
  omittedResultsNote,
  trialsSection,
  trialsSummary,
} from "../viewer/src/trials.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const hasManifest = Object.prototype.hasOwnProperty.call(data, "manifest");
  const hasResult = Object.prototype.hasOwnProperty.call(data, "result");
  const section = hasManifest ? trialsSection(data.manifest) : null;
  process.stdout.write(
    JSON.stringify({
      section: section,
      summary: section ? trialsSummary(section) : [],
      omitted: section ? omittedResultsNote(section) : null,
      integrity: hasResult ? integrityTrials(data.result) : null,
    }),
  );
});
