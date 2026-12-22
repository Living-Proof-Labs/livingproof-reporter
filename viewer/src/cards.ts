// SPDX-License-Identifier: Apache-2.0
// Display fields for one evaluator card. The page draws only what the run and
// the evaluator result already store: id, version, and verdict on the run;
// descriptor title, purpose, findings, icon, and facts, plus advisory summary
// and details on the result. The origin line is the stored publisher, tier,
// and graded time from that same result. No DOM access, so tests can load
// this file under Node.

import { storedParticipation, type Participation } from "./participation.ts";

export interface EvaluatorFinding {
  text: string;
  severity: string | null;
}

// One stored descriptor.facts row. The page does not invent rows that the
// result did not store, and it does not keep a row that is missing its state,
// label, or detail.
export interface EvaluatorFact {
  state: string;
  label: string;
  detail: string;
  usesDefault: boolean;
}

// One stored input of the result: the file the evaluator read, as it names it.
export interface EvaluatorInput {
  role: string | null;
  uri: string;
  sha256: string | null;
}

export interface EvaluatorCard {
  id: string;
  version: string | null;
  verdict: string | null;
  // The stored participation, or null for a legacy entry.
  participation: Participation | null;
  title: string;
  purpose: string | null;
  iconSvg: string | null;
  findings: EvaluatorFinding[];
  checks: EvaluatorFact[];
  notChecked: EvaluatorFact[];
  settings: EvaluatorFact[];
  // The evaluator's own one-line text for its mark, as stored: advisory.summary
  // when present, else success_copy, else the first finding, else details_copy.
  // Null when the result stores none of them. The page adds no words of its own.
  line: string | null;
  // Stored advisory.summary and advisory.details, when present on the result.
  advisorySummary: string | null;
  advisoryDetails: string | null;
  // The files the evaluator read, in stored order. Empty when none are stored.
  inputs: EvaluatorInput[];
  // Null when the result stores no publisher, source, tier, or graded time.
  // The page leaves the line off rather than showing an empty placeholder.
  origin: string | null;
}

function textOrNull(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

// An icon is a picture the browser draws from the descriptor. Refuse anything
// that is not a single svg element, including script and event handlers.
function iconSvg(value: unknown): string | null {
  if (typeof value !== "string") {
    return null;
  }
  const svg = value.trim();
  if (!/^<svg(\s|>)/i.test(svg) || !/<\/svg>$/i.test(svg)) {
    return null;
  }
  if (/<script\b|<\/script|on[a-z]+\s*=|javascript:/i.test(svg)) {
    return null;
  }
  return svg;
}

function objectRecord(value: unknown): Record<string, unknown> | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

// The descriptor contract allows these states and no others. Anything else is
// not a stored check, so it is left off the card.
const FACT_STATES = new Set(["failed", "passed", "not_checked", "setting"]);

// Wording from the legacy evaluator footer for the five descriptor tiers.
// A stored tier outside this list is shown as stored.
const TIER_LABELS: Record<string, string> = {
  verdict: "Verdict",
  health_finding: "Health finding",
  test_system_status: "Test-system status",
  review: "Review",
  observation: "Observation",
};

// evaluator.publisher is the legacy "Published by" value. descriptor.source
// is the same attribution when the two strings match, so it is not repeated.
// When only source is stored, that string is still "Published by", because
// it is the only stored attribution. When they differ, both stay, and the
// source keeps its own label. Kind is not part of this line.
// Graded is timestamps.completed_at. This line keeps that stored string.
// The page formats the instant when it draws the line. started_at is when
// grading began, so it is not the graded time and is left off. A missing or
// non-string completed_at leaves Graded off. The run's times are not read.
function gradedAt(result: Record<string, unknown> | null): string | null {
  const timestamps = result ? objectRecord(result.timestamps) : null;
  return timestamps ? textOrNull(timestamps.completed_at) : null;
}

function originLine(result: Record<string, unknown> | null): string | null {
  const storedEvaluator = result ? objectRecord(result.evaluator) : null;
  const descriptor = result ? objectRecord(result.descriptor) : null;
  const publisher = storedEvaluator ? textOrNull(storedEvaluator.publisher) : null;
  const source = descriptor ? textOrNull(descriptor.source) : null;
  const tier = descriptor ? textOrNull(descriptor.tier) : null;
  const graded = gradedAt(result);
  const parts: string[] = [];
  if (publisher !== null) {
    parts.push("Published by " + publisher);
    if (source !== null && source !== publisher) {
      parts.push("Source " + source);
    }
  } else if (source !== null) {
    parts.push("Published by " + source);
  }
  if (tier !== null) {
    parts.push("Tier " + (TIER_LABELS[tier] || tier));
  }
  if (graded !== null) {
    parts.push("Graded " + graded);
  }
  return parts.length === 0 ? null : parts.join(" · ");
}

function storedFacts(descriptor: Record<string, unknown> | null): EvaluatorFact[] {
  const raw = descriptor && Array.isArray(descriptor.facts) ? descriptor.facts : [];
  const facts: EvaluatorFact[] = [];
  for (const item of raw) {
    const fact = objectRecord(item);
    const state = fact ? textOrNull(fact.state) : null;
    const label = fact ? textOrNull(fact.label) : null;
    const detail = fact ? textOrNull(fact.detail) : null;
    if (
      fact === null ||
      state === null ||
      label === null ||
      detail === null ||
      !FACT_STATES.has(state)
    ) {
      continue;
    }
    facts.push({
      state: state,
      label: label,
      detail: detail,
      usesDefault: state === "setting" && fact.default === true,
    });
  }
  return facts;
}

// Failed rows lead the checks group. Within one state, stored order is kept.
function factsInStates(facts: EvaluatorFact[], states: readonly string[]): EvaluatorFact[] {
  const grouped: EvaluatorFact[] = [];
  for (const state of states) {
    for (const fact of facts) {
      if (fact.state === state) {
        grouped.push(fact);
      }
    }
  }
  return grouped;
}

function storedInputs(result: Record<string, unknown> | null): EvaluatorInput[] {
  const raw = result && Array.isArray(result.inputs) ? result.inputs : [];
  const inputs: EvaluatorInput[] = [];
  for (const item of raw) {
    const input = objectRecord(item);
    const uri = input ? textOrNull(input.uri) : null;
    if (input === null || uri === null) {
      continue;
    }
    inputs.push({ role: textOrNull(input.role), uri: uri, sha256: textOrNull(input.sha256) });
  }
  return inputs;
}

export function evaluatorCard(evaluator: unknown, result: unknown): EvaluatorCard {
  const record = objectRecord(evaluator) || {};
  const stored = objectRecord(result);
  const descriptor = stored ? objectRecord(stored.descriptor) : null;
  const advisory = stored ? objectRecord(stored.advisory) : null;
  const id = typeof record.id === "string" ? record.id : "";
  const findings: EvaluatorFinding[] = [];
  const rawFindings = descriptor && Array.isArray(descriptor.findings) ? descriptor.findings : [];
  for (const item of rawFindings) {
    const finding = objectRecord(item);
    const text = finding ? textOrNull(finding.text) : null;
    if (finding === null || text === null) {
      continue;
    }
    findings.push({ text: text, severity: textOrNull(finding.severity) });
  }
  const title = (descriptor && textOrNull(descriptor.title)) || textOrNull(record.title) || id || "Evaluator";
  const facts = storedFacts(descriptor);
  const advisorySummary = advisory ? textOrNull(advisory.summary) : null;
  const advisoryDetails = advisory ? textOrNull(advisory.details) : null;
  const line =
    advisorySummary ||
    (descriptor && textOrNull(descriptor.success_copy)) ||
    (findings.length > 0 ? findings[0].text : null) ||
    (descriptor && textOrNull(descriptor.details_copy)) ||
    null;
  return {
    id: id,
    version: textOrNull(record.version),
    verdict: textOrNull(record.verdict),
    participation: storedParticipation(record),
    title: title,
    purpose: descriptor ? textOrNull(descriptor.purpose) : null,
    iconSvg: descriptor ? iconSvg(descriptor.icon) : null,
    findings: findings,
    checks: factsInStates(facts, ["failed", "passed"]),
    notChecked: factsInStates(facts, ["not_checked"]),
    settings: factsInStates(facts, ["setting"]),
    line: line,
    advisorySummary: advisorySummary,
    advisoryDetails: advisoryDetails,
    inputs: storedInputs(stored),
    origin: originLine(stored),
  };
}
