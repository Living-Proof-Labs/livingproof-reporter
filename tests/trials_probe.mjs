// SPDX-License-Identifier: Apache-2.0
// stdin: {"manifest": evidence-manifest JSON}
// stdout: the trials section and summary those stored fields produce.
import { omittedResultsNote, trialsSection, trialsSummary } from "../viewer/src/trials.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const section = trialsSection(data.manifest);
  process.stdout.write(
    JSON.stringify({
      section: section,
      summary: section ? trialsSummary(section) : [],
      omitted: section ? omittedResultsNote(section) : null,
    }),
  );
});
