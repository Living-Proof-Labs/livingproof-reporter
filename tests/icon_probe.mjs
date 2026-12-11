// SPDX-License-Identifier: Apache-2.0
// stdin: {"icon": "<svg>...</svg>" or null}
// stdout: the icon the mark may paint, or null when the mark must use a letter.
import { safeMarkIcon } from "../viewer/src/icon.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  process.stdout.write(JSON.stringify(safeMarkIcon(data.icon)));
});
