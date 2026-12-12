// SPDX-License-Identifier: Apache-2.0
// stdin: {"artifacts": [...], "facts": [[duration, width, height], ...]}
// stdout: the videos the page would play and the facts line for each size.
import { trialVideos, videoFacts } from "../viewer/src/video.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  process.stdout.write(
    JSON.stringify({
      videos: trialVideos(data.artifacts),
      facts: (data.facts || []).map(([d, w, h]) => videoFacts(d === null ? Number.NaN : d, w, h)),
    }),
  );
});
