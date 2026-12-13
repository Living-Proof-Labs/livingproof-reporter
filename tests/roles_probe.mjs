// SPDX-License-Identifier: Apache-2.0
// stdin: {"records": [record, role][]?, "observations": unknown?}
// stdout: the viewer's role constants, and what its role helpers make of the input.
import * as roles from "../viewer/src/roles.ts";
import { observationRows } from "../viewer/src/evidence.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input || "{}");
  const constants = Object.fromEntries(
    Object.entries(roles).filter(([name, value]) => name.startsWith("ROLE_") && typeof value === "string"),
  );
  process.stdout.write(
    JSON.stringify({
      constants: constants,
      roles: [...roles.ROLES],
      matches: (data.records || []).map(([record, role]) => roles.hasRole(record, role)),
      observations: observationRows(data.observations).length,
    }),
  );
});
