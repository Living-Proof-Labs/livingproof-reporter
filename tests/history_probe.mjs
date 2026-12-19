// SPDX-License-Identifier: Apache-2.0
// stdin: {"index": index.json, "runs": {"<id>": run.json or null}, "query"?: text,
//         "hashes"?: [fragment, ...]}
// stdout: what the run history page lists, in its order, using the viewer's
// own helpers. The reader's zone comes from the TZ environment variable.
import {
  compareHref,
  dayGroups,
  filterRuns,
  historyRun,
  markOrder,
  newestFirst,
  parseRoute,
  runHref,
  shortTrialNames,
  singleRunEvaluator,
  trialNameParts,
  trialNames,
} from "../viewer/src/history.ts";
import { storedClockText, storedDayText } from "../viewer/src/time.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const entries = Array.isArray(data.index.runs) ? data.index.runs : [];
  const runs = newestFirst(
    entries.map((entry) => historyRun(entry, Object.hasOwn(data.runs, entry.id) ? data.runs[entry.id] : null)),
  );
  const names = trialNames(runs);
  const shortNames = shortTrialNames(names.map((item) => item.name));
  const shown = filterRuns(runs, data.query || "");
  process.stdout.write(
    JSON.stringify({
      rows: runs.map((run) => ({
        id: run.id,
        trial: run.trial,
        verdict: run.verdict,
        clock: storedClockText(run.startedAt),
        marks: run.marks,
        parts: run.trial === null ? null : trialNameParts(run.trial),
        href: runHref(run.id),
      })),
      days: dayGroups(runs, storedDayText).map((group) => ({
        day: group.day,
        ids: group.runs.map((run) => run.id),
      })),
      names: names.map((item) => ({
        name: item.name,
        count: item.count,
        latest: item.latest.id,
        short: shortNames.get(item.name),
        href: compareHref(item.name),
      })),
      markOrder: markOrder(runs),
      filtered: shown.map((run) => run.id),
      routes: (data.hashes || []).map((hash) => parseRoute(hash)),
      evaluatorHrefs: (data.evaluatorHrefs || []).map((item) => runHref(item.run, item.evaluator)),
      singleRunEvaluators: (data.singleRunChecks || []).map((item) =>
        singleRunEvaluator(item.hash, item.run),
      ),
    }),
  );
});
