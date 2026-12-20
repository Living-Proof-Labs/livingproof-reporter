// SPDX-License-Identifier: Apache-2.0
// Pure helper probe for world-based grouping in viewer/src/history.ts.
// stdin: {"index": index.json, "runs": {"<id>": run.json or null}, "worldTitles"?: {"<worldId>": title}}
// stdout: grouped scenarios, roll-ups, shouldGroup, and humanized titles.
import {
  historyRun,
  humanWorldTitle,
  newestFirst,
  shouldGroupByWorld,
  trialNames,
  worldGroups,
} from "../viewer/src/history.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const entries = Array.isArray(data.index?.runs) ? data.index.runs : [];
  const runs = newestFirst(
    entries.map((entry) =>
      historyRun(entry, Object.hasOwn(data.runs || {}, entry.id) ? data.runs[entry.id] : null),
    ),
  );
  const trials = trialNames(runs);
  const titles = new Map(Object.entries(data.worldTitles || {}));
  const groups = worldGroups(trials, titles);
  process.stdout.write(
    JSON.stringify({
      runs: runs.map((run) => ({
        id: run.id,
        trial: run.trial,
        verdict: run.verdict,
        worldId: run.worldId,
        worldTitle: run.worldTitle,
      })),
      shouldGroup: shouldGroupByWorld(groups),
      groups: groups.map((group) => ({
        worldId: group.worldId,
        title: group.title,
        runCount: group.runCount,
        scenarios: group.trials.map((t) => ({ name: t.name, count: t.count, latest: t.latest.id })),
        rollup: group.rollup,
      })),
      humanized: (data.humanize || []).map((id) => humanWorldTitle(id)),
    }),
  );
});
