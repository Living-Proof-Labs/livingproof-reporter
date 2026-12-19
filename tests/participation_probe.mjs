// SPDX-License-Identifier: Apache-2.0
// stdin: {"cards": [run.evaluators[i], ...], "runs": [run.json, ...],
//         "marks": [run.json, ...]}
// stdout: the card fields, the original automated verdict and predecessor
// digest, and the history marks, using the viewer's own helpers.
import { evaluatorCard } from "../viewer/src/cards.ts";
import { evaluatorMarks } from "../viewer/src/history.ts";
import {
  originalAutomatedVerdict,
  predecessorDigest,
  showsVerdictMark,
  storedParticipation,
} from "../viewer/src/participation.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const cards = (data.cards || []).map((entry) => {
    const card = evaluatorCard(entry, null);
    return {
      participation: card.participation,
      verdict: card.verdict,
      shows: showsVerdictMark(card.verdict, card.participation),
    };
  });
  const runs = (data.runs || []).map((run) => ({
    automated: originalAutomatedVerdict(run),
    predecessor: predecessorDigest(run),
  }));
  const marks = (data.marks || []).map((run) =>
    evaluatorMarks(run).map((mark) => ({
      ...mark,
      shows: showsVerdictMark(mark.verdict, mark.participation),
    })),
  );
  const participations = (data.entries || []).map((entry) => storedParticipation(entry));
  process.stdout.write(JSON.stringify({ cards, runs, marks, participations }));
});
