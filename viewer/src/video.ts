// SPDX-License-Identifier: Apache-2.0
// The trial screencast a run stores. The verifier records each video file as an
// artifact with role "video" (Results' default layout puts it at
// trials/<trial>/video/<name>). The page plays only what the run lists: a run
// with no such artifact shows nothing. No DOM access, so tests can load this
// file under Node.

import { durationText } from "./compare.ts";

export interface TrialVideo {
  path: string;
  // The last path segment, as stored.
  name: string;
  trial: string | null;
  mediaType: string | null;
}

function storedText(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

// One entry per stored artifact of role "video" that has a path to play.
export function trialVideos(artifacts: unknown): TrialVideo[] {
  if (!Array.isArray(artifacts)) {
    return [];
  }
  const videos: TrialVideo[] = [];
  for (const item of artifacts) {
    if (item === null || typeof item !== "object" || (item as Record<string, unknown>).role !== "video") {
      continue;
    }
    const record = item as Record<string, unknown>;
    const path = storedText(record.path);
    if (path === null) {
      continue;
    }
    videos.push({
      path: path,
      name: path.slice(path.lastIndexOf("/") + 1),
      trial: storedText(record.trial),
      mediaType: storedText(record.media_type),
    });
  }
  return videos;
}

// What the file itself reports once its metadata loads: "6 s · 640×480". A
// value the browser did not report is left out, and nothing is guessed.
export function videoFacts(duration: number, width: number, height: number): string | null {
  const parts: string[] = [];
  const length = Number.isFinite(duration) ? durationText(duration) : null;
  if (length !== null) {
    parts.push(length);
  }
  if (width > 0 && height > 0) {
    parts.push(String(width) + "\u00d7" + String(height));
  }
  return parts.length === 0 ? null : parts.join(" \u00b7 ");
}
