// SPDX-License-Identifier: Apache-2.0
// How one stored evaluator entry takes part in the run verdict, and the
// stored original automated verdict of a graded review revision. The page
// reads only stored fields: evaluators[].participation, evaluators[].verdict,
// automated_verdict and predecessor_sha256. It works out no verdict of its
// own and treats no evaluator differently by id. No DOM access, so tests can
// load this file under Node.

export type Participation = "grading" | "advisory" | "instructional";

// The stored participation, or null when the entry stores none (legacy) or
// stores a value outside the contract.
export function storedParticipation(entry: unknown): Participation | null {
  if (entry === null || typeof entry !== "object") {
    return null;
  }
  const value = (entry as { participation?: unknown }).participation;
  return value === "grading" || value === "advisory" || value === "instructional" ? value : null;
}

// An entry shows no verdict mark when it is instructional, when it stores no
// verdict, when its stored verdict is NONE, or when it is advisory with an
// INCONCLUSIVE verdict (which shows only the quiet Advisory label). Every
// other stored verdict is shown exactly as recorded.
export function showsVerdictMark(verdict: string | null | undefined, participation: Participation | null): boolean {
  if (participation === "instructional") {
    return false;
  }
  if (participation === "advisory" && verdict === "INCONCLUSIVE") {
    return false;
  }
  return typeof verdict === "string" && verdict !== "" && verdict !== "NONE";
}

const RUN_VERDICTS = new Set(["PASS", "FAIL", "INCONCLUSIVE"]);

// The original automated verdict, when the run stores one and it differs from
// the run's own stored verdict. Null otherwise, so an equal or absent value
// adds nothing beside the headline.
export function originalAutomatedVerdict(run: unknown): string | null {
  if (run === null || typeof run !== "object") {
    return null;
  }
  const record = run as { automated_verdict?: unknown; verdict?: unknown };
  const automated = record.automated_verdict;
  if (typeof automated !== "string" || !RUN_VERDICTS.has(automated)) {
    return null;
  }
  return automated === record.verdict ? null : automated;
}

// The stored SHA-256 of the predecessor revision's run.json, or null.
export function predecessorDigest(run: unknown): string | null {
  if (run === null || typeof run !== "object") {
    return null;
  }
  const value = (run as { predecessor_sha256?: unknown }).predecessor_sha256;
  return typeof value === "string" && /^[0-9a-f]{64}$/.test(value) ? value : null;
}
