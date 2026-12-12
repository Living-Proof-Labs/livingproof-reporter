// SPDX-License-Identifier: Apache-2.0
// stdin: {"names": string[], "runs": {id, startedAt}[]?, "hex": string[]?, "files": [role, evaluator][]?,
//         "times": [iso, nowMs][]?, "unique": {role, evaluator, path}[]?, "numbered": string[]?}
// stdout: what the friendly-label rules make of them.
import { fileLabel, numberRepeats, runDates, scenarioLabel, scenarioText, shortHex, relativeTime, uniqueFileLabels } from "../viewer/src/friendly.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const report = {
    scenarios: (data.names || []).map((name) => ({ ...scenarioLabel(name), text: scenarioText(name) })),
    dates: data.runs === undefined ? null : Object.fromEntries(runDates(data.runs)),
    hex: (data.hex || []).map((value) => shortHex(value)),
    files: (data.files || []).map(([role, evaluator]) => fileLabel(role, evaluator)),
    relative: (data.times || []).map(([iso, now]) => relativeTime(iso, now)),
    unique: data.unique === undefined ? null : uniqueFileLabels(data.unique),
    numbered: data.numbered === undefined ? null : numberRepeats(data.numbered),
  };
  process.stdout.write(JSON.stringify(report));
});
