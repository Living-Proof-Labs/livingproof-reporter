// SPDX-License-Identifier: Apache-2.0
// stdin: {"index": index.json, "runs": {"<id>": run.json}, "results": {"<id>": [[evaluator, result], ...]},
//         "trial": name, "sort"?: [key, direction]}
// stdout: the compare view's rows, summary, variants, and trend for one trial
// name, using the viewer's own helpers. The reader's zone comes from TZ.
import { evaluatorCard } from "../viewer/src/cards.ts";
import {
  compareRow,
  compareSummary,
  durationText,
  repeatVariants,
  shortRunId,
  sortRows,
  trendPoints,
} from "../viewer/src/compare.ts";
import { historyRun, newestFirst } from "../viewer/src/history.ts";
import { countedFindings } from "../viewer/src/opening.ts";
import { storedDayText } from "../viewer/src/time.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const runs = newestFirst(data.index.runs.map((entry) => historyRun(entry, data.runs[entry.id] ?? null)));
  const findingsOf = (id) => {
    const pairs = data.results[id];
    if (pairs === undefined) {
      return null;
    }
    const counted = countedFindings(
      pairs.map(([evaluator, result]) =>
        result === null
          ? { findings: 0, loaded: false }
          : { findings: evaluatorCard(evaluator, result).findings.length, loaded: true },
      ),
    );
    return pairs.length === 0 ? 0 : counted.loaded ? counted.findings : null;
  };
  const names = [...new Set(runs.map((run) => run.trial).filter(Boolean))];
  const rows = runs.filter((run) => run.trial === data.trial).map((run) => compareRow(run, findingsOf(run.id)));
  const sorted = data.sort ? sortRows(rows, data.sort[0], data.sort[1]) : rows;
  const summary = compareSummary(rows, storedDayText);
  process.stdout.write(
    JSON.stringify({
      rows: sorted.map((row) => ({
        id: row.id,
        short: shortRunId(row.id),
        verdict: row.verdict,
        trialSeconds: row.trialSeconds,
        trialTime: durationText(row.trialSeconds),
        findings: row.findings,
        marks: row.marks,
      })),
      summary: { ...summary, latest: summary.latest ? summary.latest.id : null },
      median: durationText(summary.medianSeconds),
      variants: repeatVariants(data.trial, names),
      trend: trendPoints(rows, "trial-time"),
      findingsTrend: trendPoints(rows, "findings").map((point) => point.value),
    }),
  );
});
