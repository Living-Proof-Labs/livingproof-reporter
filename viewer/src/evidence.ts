// SPDX-License-Identifier: Apache-2.0
// Display rows for the Evidence section. The page links observation artifacts
// the open run already stores. It does not invent a path, a trial, a media
// type, or a digest the artifact did not store. No DOM access, so tests can
// load this file under Node.
import { hasRole, ROLE_OBSERVATION } from "./roles.ts";

export interface ObservationRow {
  path: string;
  trial: string | null;
  mediaType: string | null;
  digest: string | null;
}

function objectRecord(value: unknown): Record<string, unknown> | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

function storedText(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

// A row exists only for an observation that stores a path to link. Other
// roles, and an observation with no path, stay off the page.
export function observationRows(artifacts: unknown): ObservationRow[] {
  if (!Array.isArray(artifacts)) {
    return [];
  }
  const rows: ObservationRow[] = [];
  for (const item of artifacts) {
    const record = objectRecord(item);
    if (record === null || !hasRole(record, ROLE_OBSERVATION)) {
      continue;
    }
    const path = storedText(record.path);
    if (path === null) {
      continue;
    }
    rows.push({
      path: path,
      trial: storedText(record.trial),
      mediaType: storedText(record.media_type),
      digest: storedText(record.sha256),
    });
  }
  return rows;
}
