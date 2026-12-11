// SPDX-License-Identifier: Apache-2.0
// stdin: {"run": run.json, "time": started_at or null, "findingCounts": number[]}
// stdout: the opening title, time, and satisfaction line those fields produce.
import { openingTime, openingTitle, satisfactionLine } from "../viewer/src/opening.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const report = {
    title: openingTitle(data.run),
    time: openingTime(data.time),
    line: satisfactionLine(data.findingCounts),
  };
  process.stdout.write(JSON.stringify(report));
});
