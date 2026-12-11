// SPDX-License-Identifier: Apache-2.0
// stdin: {"run": run.json, "time": started_at or null, "findingCounts": number[]}
// stdout: the opening title, time, and satisfaction line those fields produce.
import { evaluatorCard } from "../viewer/src/cards.ts";
import {
  countedFindings,
  openingTime,
  openingTitle,
  satisfactionFromLoads,
  satisfactionLine,
} from "../viewer/src/opening.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const report = {
    title: data.run === undefined ? null : openingTitle(data.run),
    time: data.time === undefined ? null : openingTime(data.time),
    line: data.findingCounts === undefined ? null : satisfactionLine(data.findingCounts),
    cardFindings:
      data.card === undefined ? null : evaluatorCard(data.card.evaluator, data.card.result).findings.length,
    counted: data.results === undefined ? null : countedFindings(data.results),
    fromLoads: data.loads === undefined ? null : satisfactionFromLoads(data.loads),
  };
  process.stdout.write(JSON.stringify(report));
});
