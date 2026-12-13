// SPDX-License-Identifier: Apache-2.0
// Artifact role names from the livingproof-results contract: its ROLE_*
// constants and the role enum in run.schema.json. The viewer names a role only
// through this module. tests/test_viewer_roles.py fails when a value here
// drifts from the installed livingproof-results, and an ArtifactRole parameter
// makes any other role name a type error in `task check`. No DOM access, so
// Node can load this file in tests.

export const ROLE_FILE = "file";
export const ROLE_EVALUATOR_RESULT = "evaluator-result";
export const ROLE_EVALUATOR_OUTPUT = "evaluator-output";
export const ROLE_EVIDENCE_MANIFEST = "evidence-manifest";
export const ROLE_OBSERVATION = "observation";
export const ROLE_THRESHOLDS = "thresholds";
export const ROLE_STOP_RECORD = "stop-record";
export const ROLE_VIDEO = "video";

export const ROLES = [
  ROLE_FILE,
  ROLE_EVALUATOR_RESULT,
  ROLE_EVALUATOR_OUTPUT,
  ROLE_EVIDENCE_MANIFEST,
  ROLE_OBSERVATION,
  ROLE_THRESHOLDS,
  ROLE_STOP_RECORD,
  ROLE_VIDEO,
] as const;

export type ArtifactRole = (typeof ROLES)[number];

// True when a stored artifact record carries exactly this contract role.
export function hasRole(artifact: unknown, role: ArtifactRole): boolean {
  return (
    artifact !== null &&
    typeof artifact === "object" &&
    (artifact as { role?: unknown }).role === role
  );
}
