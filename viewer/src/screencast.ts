// SPDX-License-Identifier: Apache-2.0
// The run's screencast: the first stored file with role "video" whose media
// type is a video. One run is one trial, so this is that trial's video. Its
// label and accessible text are the file's own stored title and description.
import { ROLE_VIDEO } from "./roles.ts";

export interface Screencast {
  artifact: any;
  title: string | null;
  description: string | null;
  mediaType: string;
}

function trimmed(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
}

export function screencast(artifacts: readonly any[]): Screencast | null {
  for (const artifact of artifacts) {
    if (artifact === null || typeof artifact !== "object" || artifact.role !== ROLE_VIDEO) {
      continue;
    }
    if (typeof artifact.path !== "string" || artifact.path === "") {
      continue;
    }
    const mediaType = typeof artifact.media_type === "string" ? artifact.media_type : "";
    if (!mediaType.startsWith("video/")) {
      continue;
    }
    return {
      artifact: artifact,
      title: trimmed(artifact.title),
      description: trimmed(artifact.description),
      mediaType: mediaType,
    };
  }
  return null;
}
