// SPDX-License-Identifier: Apache-2.0
// Display fields for one evaluator card. The page draws only what the run and
// the evaluator result already store: id, version, and verdict on the run;
// descriptor title, purpose, findings, and icon, plus the scenario verdict
// and summary, on the result. No DOM access, so tests can load this file
// under Node.

export interface EvaluatorFinding {
  text: string;
  severity: string | null;
}

export interface EvaluatorCard {
  id: string;
  version: string | null;
  verdict: string | null;
  title: string;
  purpose: string | null;
  iconSvg: string | null;
  findings: EvaluatorFinding[];
  scenarioVerdict: string | null;
  scenarioSummary: string | null;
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

export function evaluatorCard(evaluator: unknown, result: unknown): EvaluatorCard {
  const record = objectRecord(evaluator) || {};
  const stored = objectRecord(result);
  const descriptor = stored ? objectRecord(stored.descriptor) : null;
  const scenario = stored ? objectRecord(stored.scenario) : null;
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
  const title = (descriptor && textOrNull(descriptor.title)) || id || "Evaluator";
  return {
    id: id,
    version: textOrNull(record.version),
    verdict: textOrNull(record.verdict),
    title: title,
    purpose: descriptor ? textOrNull(descriptor.purpose) : null,
    iconSvg: descriptor ? iconSvg(descriptor.icon) : null,
    findings: findings,
    scenarioVerdict: scenario ? textOrNull(scenario.verdict) : null,
    scenarioSummary: scenario ? textOrNull(scenario.summary) : null,
  };
}
