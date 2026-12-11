// SPDX-License-Identifier: Apache-2.0
// stdin: {"run": run.json, "time": started_at or null, "card": {evaluator, result}, "results": [...]}
// stdout: the opening title, time, and finding counts those fields produce.
import { evaluatorCard } from "../viewer/src/cards.ts";
import { countedFindings, openingTime, openingTitle } from "../viewer/src/opening.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const report = {
    title: data.run === undefined ? null : openingTitle(data.run),
    time: data.time === undefined ? null : openingTime(data.time),
    cardFindings:
      data.card === undefined ? null : evaluatorCard(data.card.evaluator, data.card.result).findings.length,
    counted: data.results === undefined ? null : countedFindings(data.results),
  };
  process.stdout.write(JSON.stringify(report));
});
