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
export const ROLE_REVIEW_INSTRUCTIONS = "review-instructions";
export const ROLE_LIVE_RECORD = "live-record";

export const ROLES = [
  ROLE_FILE,
  ROLE_EVALUATOR_RESULT,
  ROLE_EVALUATOR_OUTPUT,
  ROLE_EVIDENCE_MANIFEST,
  ROLE_OBSERVATION,
  ROLE_THRESHOLDS,
  ROLE_STOP_RECORD,
  ROLE_VIDEO,
  ROLE_REVIEW_INSTRUCTIONS,
  ROLE_LIVE_RECORD,
] as const;

export type ArtifactRole = (typeof ROLES)[number];

// Extension artifact roles under the contract's `x-*` pattern. Kept separate
// from ROLES and without the ROLE_ prefix because ROLES mirrors the schema enum.
export const EXT_SCENARIO_DESCRIPTION = "x-scenario-description";
export const EXT_WORLD = "x-world";

export type ExtensionRole = typeof EXT_SCENARIO_DESCRIPTION | typeof EXT_WORLD;

// True when a stored artifact record carries exactly this contract or extension role.
export function hasRole(artifact: unknown, role: ArtifactRole | ExtensionRole): boolean {
  return (
    artifact !== null &&
    typeof artifact === "object" &&
    (artifact as { role?: unknown }).role === role
  );
}
