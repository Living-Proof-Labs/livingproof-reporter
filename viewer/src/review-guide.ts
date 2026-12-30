// SPDX-License-Identifier: Apache-2.0
// "How to review this run": one section near the top of the run page that
// gathers the stored scenario, the stored world, the stored review
// instructions and a short checklist of where the evidence is on the page.
// Stored text stays verbatim. When a part was not recorded, the section says
// so in one line and adds nothing else.

export const HOW_TO_REVIEW_HEADING = "How to review this run";
export const NO_SCENARIO_TEXT = "No scenario description was recorded for this run.";
export const NO_WORLD_TEXT = "No world file was recorded for this run.";
export const NO_INSTRUCTIONS_TEXT = "No review instructions were recorded for this run.";
export const NO_VIDEO_TEXT = "No trial video was recorded for this run.";
export const NO_EVALUATORS_TEXT = "No evaluator results were recorded for this run.";

export interface ChecklistStep {
  // Link text, or plain text when there is nowhere on the page to go.
  text: string;
  // In-page anchor, or null for a plain statement.
  href: string | null;
  // Stored file title shown after the link, when the step names a stored file.
  detail: string | null;
}

export interface ChecklistInput {
  hasScenario: boolean;
  hasWorld: boolean;
  videoTitle: string | null;
  hasVideo: boolean;
  evaluators: { anchor: string; name: string }[];
  fileCount: number;
  instructions: { anchor: string; title: string }[];
}

function filesWord(count: number): string {
  return count === 1 ? "1 file" : String(count) + " files";
}

// The checklist only points at parts of this page. A part the run did not
// record becomes a plain line saying so, never a link to nothing.
export function reviewChecklist(input: ChecklistInput): ChecklistStep[] {
  const steps: ChecklistStep[] = [];
  if (input.hasScenario || input.hasWorld) {
    const what =
      input.hasScenario && input.hasWorld
        ? "scenario and world"
        : input.hasScenario
          ? "scenario"
          : "world";
    steps.push({
      text: "Read the " + what + " above to see what the robot was asked to do and where.",
      href: "#review-scenario",
      detail: null,
    });
  } else {
    steps.push({
      text: "The scenario and the world were not described for this run.",
      href: null,
      detail: null,
    });
  }
  if (input.hasVideo) {
    steps.push({
      text: "Watch the trial video in Run details.",
      href: "#screencast",
      detail: input.videoTitle,
    });
  } else {
    steps.push({ text: NO_VIDEO_TEXT, href: null, detail: null });
  }
  if (input.evaluators.length > 0) {
    steps.push({
      text:
        input.evaluators.length === 1
          ? "Read the evaluator's findings in Summary."
          : "Read the findings of the " + String(input.evaluators.length) + " evaluators in Summary.",
      href: input.evaluators[0].anchor,
      detail: null,
    });
  } else {
    steps.push({ text: NO_EVALUATORS_TEXT, href: null, detail: null });
  }
  steps.push({
    text: "Open the recorded files listed under Files (" + filesWord(input.fileCount) + ").",
    href: "#evidence",
    detail: null,
  });
  for (const item of input.instructions) {
    steps.push({
      text: "Read the review instructions above.",
      href: item.anchor,
      detail: item.title,
    });
  }
  return steps;
}

// Drop leading HTML comments (licence lines) and surrounding blank lines from
// a stored Markdown file before it is rendered. Nothing else changes.
export function stripLeadingComments(source: string): string {
  let text = source.replace(/^\uFEFF/, "");
  for (;;) {
    const trimmed = text.replace(/^\s+/, "");
    if (!trimmed.startsWith("<!--")) {
      return trimmed;
    }
    const end = trimmed.indexOf("-->");
    if (end < 0) {
      return trimmed;
    }
    text = trimmed.slice(end + 3);
  }
}
