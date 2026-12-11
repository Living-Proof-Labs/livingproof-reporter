// SPDX-License-Identifier: Apache-2.0
// stdin: {"rows": CompareRow[], "id": run id, "variant": CompareRow[]?, "days": string[]?,
//         "deltas": number[]?, "earlier": [timed, runs, time][]?}
// stdout: the similar-runs view those rows produce.
import { closestEarlier, deltaText, earlierTimeText, sameYear, similarView, tileDay } from "../viewer/src/similar.ts";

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
    earlier: (data.earlier || []).map(([timed, runs, time]) => earlierTimeText(timed, runs, time)),
    day: data.days === undefined ? null : data.days.map((day) => tileDay(day, sameYear(data.days))),
  };
  process.stdout.write(JSON.stringify(report));
});
