// SPDX-License-Identifier: Apache-2.0
// stdin: {"evaluator": run.evaluators[i], "result": evaluator-result JSON or null}
// stdout: the display card those fields produce.
import { evaluatorCard } from "../viewer/src/cards.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  process.stdout.write(JSON.stringify(evaluatorCard(data.evaluator, data.result)));
});
