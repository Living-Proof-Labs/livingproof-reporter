// SPDX-License-Identifier: Apache-2.0
// stdin: {"rows": CompareRow[], "id": run id, "variant": CompareRow[]?, "days": string[]?}
// stdout: the similar-runs view those rows produce.
import { closestEarlier, deltaText, sameYear, similarView, tileDay } from "../viewer/src/similar.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const report = {
    view: similarView(data.rows, data.id),
    sibling: data.variant === undefined ? null : closestEarlier(data.variant, data.id),
    deltas: (data.deltas || []).map(deltaText),
    day: data.days === undefined ? null : data.days.map((day) => tileDay(day, sameYear(data.days))),
  };
  process.stdout.write(JSON.stringify(report));
});
