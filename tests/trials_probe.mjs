// SPDX-License-Identifier: Apache-2.0
// stdin: {"manifest"?: evidence-manifest JSON, "result"?: evaluator-result JSON,
// "manifestPath"?: the manifest's run-folder path, "runFiles"?: the run's file paths}
// stdout: the trials section from the manifest, and the integrity trials from
// the result, and the one-trial card with its Run details rows, plus the run
// page's card order. A missing key stays null. The page does not invent either.
import {
  integrityTrials,
  omittedResultsNote,
  RUN_DETAILS_HEADING,
  RUN_PAGE_ORDER,
  runDetailsRows,
  trialCard,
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
  const card = hasManifest
    ? trialCard(data.manifest, data.manifestPath ?? "", data.runFiles ?? [])
    : null;
  process.stdout.write(
    JSON.stringify({
      section: section,
      summary: section ? trialsSummary(section) : [],
      omitted: section ? omittedResultsNote(section) : null,
      card: card,
      heading: RUN_DETAILS_HEADING,
      rows: card ? runDetailsRows(card) : null,
      order: RUN_PAGE_ORDER,
      integrity: hasResult ? integrityTrials(data.result) : null,
    }),
  );
});
