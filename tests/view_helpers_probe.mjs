// SPDX-License-Identifier: Apache-2.0
// stdin: {"views", "id", "artifacts", "evaluator", "inputs", "heights", "messages"}
// stdout: what the evaluator-view helpers make of them.
import { clampHeight, openableUrl, pageUrl, viewEntry, viewFiles, viewMessage } from "../viewer/src/views.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  process.stdout.write(
    JSON.stringify({
      entries: (data.ids || []).map((id) => viewEntry(data.views, id)),
      files: viewFiles(data.artifacts || [], data.evaluator || "", data.inputs || [], (a) => "u:" + a.path),
      opens: (data.opens || []).map((raw) => openableUrl(raw, data.page)),
      pages: (data.pages || []).map((href) => pageUrl(href)),
      heights: (data.heights || []).map(clampHeight),
      messages: (data.messages || []).map((m) => viewMessage(m) !== null),
    }),
  );
});
