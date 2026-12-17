// SPDX-License-Identifier: Apache-2.0
// Extract stored review-instruction artifacts for prominent linking.
// Only uses stored path, title, and description from run.json; never
// invents reporter labels or evaluator-specific logic.

import { ROLE_REVIEW_INSTRUCTIONS } from "./roles.ts";

export interface ReviewInstructionLink {
  path: string;
  title: string;
  description: string | null;
  artifact: unknown;
}

function storedText(value: unknown): string | null {
  if (typeof value !== "string" || value.trim() === "") {
    return null;
  }
  return value;
}

function isSafeRelativePath(path: string): boolean {
  if (
    path.trim() !== path ||
    /[\u0000-\u001f\u007f]/.test(path) ||
    path.startsWith("/") ||
    path.includes("\\") ||
    /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(path)
  ) {
    return false;
  }
  const segments = path.split("/");
  return segments.every((segment) => segment !== "" && segment !== "." && segment !== "..");
}

export function reviewInstructions(artifacts: readonly unknown[]): ReviewInstructionLink[] {
  if (!Array.isArray(artifacts)) {
    return [];
  }
  const seen = new Set<string>();
  const items: ReviewInstructionLink[] = [];
  for (const artifact of artifacts) {
    if (artifact === null || typeof artifact !== "object") {
      continue;
    }
    const candidate = artifact as {
      role?: unknown;
      path?: unknown;
      title?: unknown;
      description?: unknown;
    };
    if (candidate.role !== ROLE_REVIEW_INSTRUCTIONS) {
      continue;
    }
    if (typeof candidate.path !== "string" || !isSafeRelativePath(candidate.path) || seen.has(candidate.path)) {
      continue;
    }
    seen.add(candidate.path);
    items.push({
      path: candidate.path,
      title: storedText(candidate.title) ?? candidate.path,
      description: storedText(candidate.description),
      artifact,
    });
  }
  return items;
}
