// SPDX-License-Identifier: Apache-2.0
// Structured Health evaluator metrics parser and artifact discovery.
// Supports v2.2.0 dynamic_health (robot-declared items, host-vitals, explicit
// coverage/unknown states, behavior context), v2.1.x structured health.json
// (trials[].source, trials[].threshold, trials[].metrics[], trials[].not_recorded[]),
// and legacy health.json payloads. No DOM access, so tests can load this file under Node.

export type HealthMetricGroup = "simulator" | "robot";
export type HealthMetricStatus = "recorded" | "below_threshold" | "above_threshold" | "not_recorded";

export type DynamicHealthStatus =
  | "nominal"
  | "attention"
  | "unknown"
  | "not_checked"
  | "stale"
  | "partial";

export type HealthCoverage = "covered" | "partial" | "none";

export interface HealthSourceChip {
  label: string;
  detail: string;
  muted: boolean;
}

export interface HealthMetricRow {
  id: string;
  label: string;
  group: HealthMetricGroup;
  valueText: string;
  atText: string;
  referenceText: string;
  status: HealthMetricStatus;
  statusLabel: string;
  note: string | null;
}

export interface HealthContextChip {
  label: string;
  value: string;
}

export interface DynamicHealthAdapterSummary {
  adapter: string | null;
  coverage: HealthCoverage;
  coverageLabel: string;
  status: string | null;
  reason: string | null;
  robot: string | null;
  distribution: string | null;
  declaredCount: number;
  realRobotOnlyCount: number;
  sampleCount: number | null;
  clock: string | null;
}

export interface DynamicHealthItemRow {
  id: string;
  adapter: string;
  label: string;
  description: string | null;
  valueText: string;
  valueParts: HealthValuePart[] | null;
  freshnessText: string;
  thresholdText: string;
  status: DynamicHealthStatus;
  statusLabel: string;
  realRobotOnly: boolean;
  reason: string | null;
}

export interface DynamicHealthStatusCount {
  status: DynamicHealthStatus;
  label: string;
  count: number;
}

export interface DynamicHealthTrialView {
  behaviorContext: HealthContextChip[];
  robotAdapter: DynamicHealthAdapterSummary | null;
  hostAdapter: DynamicHealthAdapterSummary | null;
  robotItems: DynamicHealthItemRow[];
  hostItems: DynamicHealthItemRow[];
  otherItems: DynamicHealthItemRow[];
  statusCounts: DynamicHealthStatusCount[];
  observationOrigin: string | null;
  snapshotCount: number | null;
  observationReason: string | null;
}

export interface HealthTrialView {
  name: string | null;
  sources: HealthSourceChip[];
  simulatorRows: HealthMetricRow[];
  robotRows: HealthMetricRow[];
  robotScopeNote: string | null;
  dynamic: DynamicHealthTrialView | null;
}

export interface HealthPanelData {
  trials: HealthTrialView[];
}

export interface ArtifactLike {
  path?: unknown;
  role?: unknown;
  producer?: unknown;
  media_type?: unknown;
  sha256?: unknown;
}

export const DEFAULT_NOT_RECORDED_NOTE =
  "Not recorded in this run; not a sign of good or bad health.";

export const HARDWARE_ONLY_UNKNOWN_NOTE =
  "Hardware-only items are not available in simulation and are reported as unknown (not healthy).";

export const ROBOT_TRIAL_SUMMARY_NOTE =
  "Trial summary: peak and minimum readings are the worst across the whole trial; final readings are the end of the trial.";

export const HOST_VITALS_SCOPE_NOTE =
  "Runner / host machine metrics — separate from robot hardware.";

const HOST_VITALS_ADAPTER = "host-vitals";

const ROBOT_NOT_RECORDED_LABELS: Record<string, string> = {
  torque: "Joint torque",
  joint_torque: "Joint torque",
  torques: "Joint torque",
  current: "Motor current",
  motor_current: "Motor current",
  temperature: "Temperature",
  temperatures: "Temperature",
  motor_temperature: "Temperature",
  battery: "Battery",
  battery_soc: "Battery",
  battery_voltage: "Battery",
};

const DYNAMIC_ITEM_LABELS: Record<string, string> = {
  "host.cpu": "Host CPU",
  "host.memory": "Host memory",
  "host.disk": "Host disk",
};

const ACRONYMS: Record<string, string> = {
  imu: "IMU",
  cpu: "CPU",
  gpu: "GPU",
  ram: "RAM",
  soc: "SoC",
  hz: "Hz",
  ros: "ROS",
  mcap: "MCAP",
  id: "ID",
  io: "I/O",
  temp: "temp",
};

const DYNAMIC_STATUS_ORDER: readonly DynamicHealthStatus[] = [
  "attention",
  "stale",
  "partial",
  "unknown",
  "not_checked",
  "nominal",
];

const DYNAMIC_STATUS_LABELS: Record<DynamicHealthStatus, string> = {
  nominal: "Nominal",
  attention: "Attention",
  unknown: "Unknown",
  not_checked: "Not checked",
  stale: "Stale",
  partial: "Partial",
};

const COVERAGE_LABELS: Record<HealthCoverage, string> = {
  covered: "Covered",
  partial: "Partial coverage",
  none: "No coverage",
};

const LEGACY_METRIC_META: Record<string, { label: string; unit: string; group: HealthMetricGroup }> = {
  min_base_height_m: { label: "Min base height", unit: "m", group: "simulator" },
  min_height_m: { label: "Min base height", unit: "m", group: "simulator" },
  max_tilt_deg: { label: "Max body tilt", unit: "deg", group: "simulator" },
  max_roll_deg: { label: "Max roll", unit: "deg", group: "simulator" },
  max_pitch_deg: { label: "Max pitch", unit: "deg", group: "simulator" },
  max_angular_velocity_rad_s: { label: "Max gyro rate", unit: "rad/s", group: "simulator" },
  max_gyro_rad_s: { label: "Max gyro rate", unit: "rad/s", group: "simulator" },
  max_linear_velocity_m_s: { label: "Max speed", unit: "m/s", group: "simulator" },
  contact_count: { label: "Body contacts", unit: "", group: "simulator" },
  non_foot_contacts: { label: "Non-foot contacts", unit: "", group: "simulator" },
  peak_joint_torque_nm: { label: "Peak joint torque", unit: "N·m", group: "robot" },
  max_joint_torque_nm: { label: "Peak joint torque", unit: "N·m", group: "robot" },
  peak_motor_current_a: { label: "Peak motor current", unit: "A", group: "robot" },
  max_temperature_c: { label: "Max temperature", unit: "°C", group: "robot" },
  min_battery_pct: { label: "Min battery", unit: "%", group: "robot" },
};

function objectRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function textOrNull(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
}

function numOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function nsOrNull(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value) && value >= 0) {
    return value;
  }
  if (typeof value === "string" && /^\d+$/.test(value.trim())) {
    const parsed = Number(value.trim());
    if (Number.isFinite(parsed) && parsed >= 0) {
      return parsed;
    }
  }
  return null;
}

function humanizeKey(key: string): string {
  const mapped = ROBOT_NOT_RECORDED_LABELS[key.toLowerCase()];
  if (mapped) {
    return mapped;
  }
  const clean = key.replace(/[_-]+/g, " ").trim();
  return clean === "" ? key : clean.charAt(0).toUpperCase() + clean.slice(1);
}

function humanizeDynamicId(id: string, realRobotOnly: boolean): string {
  const exact = DYNAMIC_ITEM_LABELS[id.toLowerCase()];
  if (exact) {
    return exact;
  }
  let parts = id
    .split(/[._-]+/)
    .map((p) => p.trim())
    .filter((p) => p !== "");
  if (realRobotOnly && parts.length > 1 && parts[0].toLowerCase() === "real") {
    parts = parts.slice(1);
  }
  if (parts.length === 0) {
    return id;
  }
  const words = parts.map((part, idx) => {
    const low = part.toLowerCase();
    if (ACRONYMS[low]) {
      return ACRONYMS[low];
    }
    if (idx === 0) {
      return low.charAt(0).toUpperCase() + low.slice(1);
    }
    return low;
  });
  return words.join(" ");
}

function formatNumber(n: number): string {
  if (Number.isInteger(n)) {
    return String(n);
  }
  const abs = Math.abs(n);
  if (abs >= 100) {
    return n.toFixed(1).replace(/\.0$/, "");
  }
  if (abs >= 10) {
    return n.toFixed(2).replace(/0$/, "").replace(/\.$/, "");
  }
  return n.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) {
    return "";
  }
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let value = bytes;
  let idx = 0;
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024;
    idx += 1;
  }
  const num = idx === 0 ? String(Math.round(value)) : formatNumber(value);
  return num + " " + units[idx];
}

function formatUnit(unit: string | null): string {
  if (unit === null || unit === "") {
    return "";
  }
  const low = unit.toLowerCase();
  if (low === "percent" || low === "%") {
    return "%";
  }
  if (low === "c" || low === "degc" || low === "celsius") {
    return "°C";
  }
  return unit;
}

function formatNumberWithUnit(value: number, unit: string | null): string {
  const s = formatNumber(value);
  const u = formatUnit(unit);
  if (!u) {
    return s;
  }
  return u === "%" || u === "°C" ? s + u : s + " " + u;
}

function formatValue(value: unknown, unit: string | null, formatted: string | null): string {
  if (formatted !== null) {
    return formatted;
  }
  if (typeof value === "number" && Number.isFinite(value)) {
    const s = formatNumber(value);
    return unit ? s + " " + unit : s;
  }
  if (typeof value === "string" && value.trim() !== "") {
    return unit && !value.includes(unit) ? value.trim() + " " + unit : value.trim();
  }
  return "—";
}

export interface HealthValuePart {
  text: string;
  tone: "primary" | "secondary";
}

interface DynamicValueFormat {
  text: string;
  parts: HealthValuePart[] | null;
}

const KEY_UNIT_SUFFIXES: ReadonlyArray<[string, string]> = [
  ["_deg", "°"],
  ["_degrees", "°"],
  ["_rad_s", "rad/s"],
  ["_m_s", "m/s"],
  ["_m", "m"],
  ["_rad", "rad"],
  ["_percent", "%"],
  ["_pct", "%"],
  ["_ms", "ms"],
  ["_s", "s"],
];

function keyUnit(key: string): { label: string; unit: string | null } {
  const low = key.toLowerCase();
  for (const [suffix, unit] of KEY_UNIT_SUFFIXES) {
    if (low.endsWith(suffix) && low.length > suffix.length) {
      return { label: low.slice(0, -suffix.length).replace(/_/g, " "), unit: unit };
    }
  }
  return { label: low.replace(/_/g, " "), unit: null };
}

function withKeyUnit(text: string, unit: string | null): string {
  if (unit === null) {
    return text;
  }
  return unit === "°" || unit === "%" ? text + unit : text + " " + unit;
}

function formatScalarField(key: string, value: unknown): string | null {
  const { label, unit } = keyUnit(key);
  if (typeof value === "number" && Number.isFinite(value)) {
    return label + " " + withKeyUnit(formatNumber(value), unit);
  }
  if (typeof value === "boolean") {
    return label + ": " + (value ? "yes" : "no");
  }
  if (typeof value === "string" && value.trim() !== "") {
    return label + ": " + value.trim();
  }
  return null;
}

function sentenceCase(key: string): string {
  const words = key.toLowerCase().replace(/_/g, " ").trim();
  return words === "" ? key : words.charAt(0).toUpperCase() + words.slice(1);
}

function formatListField(key: string, value: readonly unknown[]): string {
  const label = sentenceCase(key);
  const items: string[] = [];
  for (const item of value) {
    if (typeof item === "string" && item.trim() !== "") {
      items.push(item.trim());
    } else if (typeof item === "number" && Number.isFinite(item)) {
      items.push(formatNumber(item));
    } else if (typeof item === "boolean") {
      items.push(item ? "yes" : "no");
    } else if (item !== null && item !== undefined) {
      items.push(typeof item === "object" ? "…" : String(item));
    }
  }
  return label + ": " + (items.length > 0 ? items.join(", ") : "none");
}

function degrees(value: number): string {
  return formatNumber(value) + "°";
}

function metres(value: number): string {
  return formatNumber(value) + " m";
}

function flagText(value: unknown, yes: string, no: string): string | null {
  return typeof value === "boolean" ? (value ? yes : no) : null;
}

function genericObjectParts(rec: Record<string, unknown>, skip: ReadonlySet<string>): string[] {
  const numbers: string[] = [];
  const flags: string[] = [];
  const strings: string[] = [];
  const lists: string[] = [];
  const nested: string[] = [];
  for (const [k, v] of Object.entries(rec)) {
    if (skip.has(k) || v === null || v === undefined) {
      continue;
    }
    if (Array.isArray(v)) {
      lists.push(formatListField(k, v));
      continue;
    }
    const inner = objectRecord(v);
    if (inner !== null) {
      const innerParts = genericObjectParts(inner, new Set());
      if (innerParts.length > 0) {
        nested.push(k.replace(/_/g, " ") + ": " + innerParts.join(", "));
      }
      continue;
    }
    const text = formatScalarField(k, v);
    if (text === null) {
      continue;
    }
    if (typeof v === "number") {
      numbers.push(text);
    } else if (typeof v === "boolean") {
      flags.push(text);
    } else {
      strings.push(text);
    }
  }
  // Measured numbers lead; flags, labels and lists follow. Nothing is truncated.
  return [...numbers, ...flags, ...strings, ...lists, ...nested];
}

// Robot adapters report upright as a structured trial summary: peak_tilt_deg and
// min_base_height_m are the worst readings across the trial, while tilt_deg and
// base_height_m are the final frame. Label each so a recovered tilt is unambiguous,
// and never drop a field.
function formatUprightValue(rec: Record<string, unknown>): DynamicValueFormat | null {
  const peakTilt = numOrNull(rec.peak_tilt_deg);
  const finalTilt = numOrNull(rec.tilt_deg);
  if (peakTilt === null && finalTilt === null) {
    return null;
  }
  const parts: HealthValuePart[] = [];
  const primary = (text: string | null) => {
    if (text !== null) {
      parts.push({ text: text, tone: "primary" });
    }
  };
  const secondary = (text: string | null) => {
    if (text !== null) {
      parts.push({ text: text, tone: "secondary" });
    }
  };
  const used = new Set<string>();

  if (peakTilt !== null) {
    primary("Peak tilt " + degrees(peakTilt) + " (across\u00a0trial)");
  }
  used.add("peak_tilt_deg");
  if (finalTilt !== null) {
    primary("Final tilt " + degrees(finalTilt) + " (end\u00a0of\u00a0trial)");
  }
  used.add("tilt_deg");
  const minBase = numOrNull(rec.min_base_height_m);
  if (minBase !== null) {
    primary("Minimum base height " + metres(minBase) + " (across\u00a0trial)");
  }
  used.add("min_base_height_m");
  const base = numOrNull(rec.base_height_m);
  if (base !== null) {
    primary("Final base height " + metres(base) + " (end\u00a0of\u00a0trial)");
  }
  used.add("base_height_m");
  primary(flagText(rec.tilted, "Tilted beyond limit", "Not tilted beyond limit"));
  used.add("tilted");
  primary(flagText(rec.fallen, "Fallen", "Not fallen"));
  used.add("fallen");

  const maxTilt = numOrNull(rec.max_tilt_deg);
  if (maxTilt !== null) {
    secondary("Tilt limit " + degrees(maxTilt));
  }
  used.add("max_tilt_deg");
  const fallBase = numOrNull(rec.fall_base_height_m);
  if (fallBase !== null) {
    secondary("Fall base height " + metres(fallBase));
  }
  used.add("fall_base_height_m");
  const nominalBase = numOrNull(rec.nominal_base_height_m);
  if (nominalBase !== null) {
    secondary("Nominal base height " + metres(nominalBase));
  }
  used.add("nominal_base_height_m");
  secondary(
    flagText(
      rec.below_nominal_base_height,
      "Below nominal base height",
      "Not below nominal base height",
    ),
  );
  used.add("below_nominal_base_height");
  const configuration = textOrNull(rec.configuration);
  if (configuration !== null) {
    secondary("Configuration " + configuration);
  }
  used.add("configuration");
  const samples = numOrNull(rec.trial_samples_considered);
  if (samples !== null) {
    secondary(formatNumber(samples) + " trial samples");
  }
  used.add("trial_samples_considered");

  // Any field a newer adapter adds is still shown, after the known ones.
  for (const part of genericObjectParts(rec, used)) {
    parts.push({ text: part, tone: "secondary" });
  }

  return { text: parts.map((p) => p.text).join(" · "), parts: parts };
}

function formatContactsValue(rec: Record<string, unknown>): DynamicValueFormat | null {
  if (!("contact_count" in rec) && !("non_foot_world_contacts" in rec)) {
    return null;
  }
  const parts: HealthValuePart[] = [];
  const used = new Set<string>();
  const count = numOrNull(rec.contact_count);
  if (count !== null) {
    parts.push({
      text: formatNumber(count) + (count === 1 ? " contact" : " contacts"),
      tone: "primary",
    });
  }
  used.add("contact_count");
  if (Array.isArray(rec.non_foot_world_contacts)) {
    const list = rec.non_foot_world_contacts as unknown[];
    parts.push({
      text:
        list.length === 0
          ? "No non-foot world contacts"
          : "Non-foot world contacts: " + list.map((x) => String(x)).join(", "),
      tone: "primary",
    });
  }
  used.add("non_foot_world_contacts");
  const fallen = flagText(
    rec.fallen_by_base_height,
    "Fallen by base height",
    "Not fallen by base height",
  );
  if (fallen !== null) {
    parts.push({ text: fallen, tone: "primary" });
  }
  used.add("fallen_by_base_height");
  const base = numOrNull(rec.base_height_m);
  if (base !== null) {
    parts.push({ text: "Final base height " + metres(base), tone: "secondary" });
  }
  used.add("base_height_m");
  for (const key of [
    "non_foot_floor_contacts",
    "world_contact_bodies",
    "world_contact_surfaces",
    "floor_contact_bodies",
  ]) {
    if (Array.isArray(rec[key])) {
      parts.push({ text: formatListField(key, rec[key] as unknown[]), tone: "secondary" });
    }
    used.add(key);
  }
  for (const part of genericObjectParts(rec, used)) {
    parts.push({ text: part, tone: "secondary" });
  }
  return parts.length > 0 ? { text: parts.map((p) => p.text).join(" · "), parts: parts } : null;
}

function formatDynamicValueParts(value: unknown, unit: string | null): DynamicValueFormat {
  if (value === null || value === undefined) {
    return { text: "—", parts: null };
  }
  if (typeof value === "boolean") {
    return { text: value ? "Yes" : "No", parts: null };
  }
  if (typeof value === "number" && Number.isFinite(value)) {
    return { text: formatNumberWithUnit(value, unit), parts: null };
  }
  if (typeof value === "string" && value.trim() !== "") {
    const trimmed = value.trim();
    const u = formatUnit(unit);
    if (!u || trimmed.includes(u)) {
      return { text: trimmed, parts: null };
    }
    return { text: u === "%" || u === "°C" ? trimmed + u : trimmed + " " + u, parts: null };
  }
  const rec = objectRecord(value);
  if (rec !== null) {
    // host.disk shape: { used_percent, free_bytes }
    const usedPct = numOrNull(rec.used_percent);
    if (usedPct !== null) {
      const freeBytes = numOrNull(rec.free_bytes);
      const usedText = formatNumber(usedPct) + "% used";
      if (freeBytes !== null && freeBytes >= 0) {
        return { text: usedText + " (" + formatBytes(freeBytes) + " free)", parts: null };
      }
      return { text: usedText, parts: null };
    }
    const upright = formatUprightValue(rec);
    if (upright !== null) {
      return upright;
    }
    const contacts = formatContactsValue(rec);
    if (contacts !== null) {
      return contacts;
    }
    // Generic object: every field, measured numbers first (never [object Object]).
    const all = genericObjectParts(rec, new Set());
    if (all.length === 0) {
      return { text: "—", parts: null };
    }
    if (all.length === 1) {
      return { text: all[0], parts: null };
    }
    return { text: all.join(" · "), parts: all.map((text) => ({ text: text, tone: "primary" })) };
  }
  return { text: "—", parts: null };
}

function formatAgeNs(rawAgeNs: unknown): string {
  const ns = nsOrNull(rawAgeNs);
  if (ns === null) {
    return "—";
  }
  if (ns === 0) {
    return "0 ms";
  }
  if (ns < 1_000_000) {
    return "< 1 ms";
  }
  if (ns < 1_000_000_000) {
    return String(Math.round(ns / 1_000_000)) + " ms";
  }
  if (ns < 60_000_000_000) {
    return formatNumber(ns / 1_000_000_000) + " s";
  }
  return formatNumber(ns / 60_000_000_000) + " min";
}

function formatComparison(raw: string | null): string {
  if (raw === ">=") {
    return "≥";
  }
  if (raw === "<=") {
    return "≤";
  }
  if (raw === ">" || raw === "<") {
    return raw;
  }
  return "";
}

function formatThresholds(rawThresholds: unknown): string {
  if (!Array.isArray(rawThresholds) || rawThresholds.length === 0) {
    return "—";
  }
  const parts: string[] = [];
  for (const entry of rawThresholds) {
    const rec = objectRecord(entry);
    if (rec === null) {
      continue;
    }
    const val = numOrNull(rec.value);
    if (val === null) {
      continue;
    }
    const cmp = formatComparison(textOrNull(rec.comparison));
    const unit = textOrNull(rec.unit);
    const valText = formatNumberWithUnit(val, unit);
    parts.push(cmp ? cmp + " " + valText : valText);
  }
  return parts.length > 0 ? parts.join(", ") : "—";
}

function formatAt(value: unknown): string {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value.toFixed(2) + " s";
  }
  if (typeof value === "string" && value.trim() !== "") {
    return value.trim();
  }
  return "—";
}

function normalizeStatus(raw: unknown): { status: HealthMetricStatus; label: string } {
  const s = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  if (s === "below_threshold" || s === "below" || s === "low") {
    return { status: "below_threshold", label: "Below threshold" };
  }
  if (s === "above_threshold" || s === "above" || s === "exceeded" || s === "high") {
    return { status: "above_threshold", label: "Above threshold" };
  }
  if (s === "not_recorded" || s === "not_checked" || s === "missing" || s === "unavailable") {
    return { status: "not_recorded", label: "Not recorded" };
  }
  return { status: "recorded", label: "Recorded" };
}

function normalizeDynamicStatus(raw: unknown): { status: DynamicHealthStatus; label: string } {
  const s = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  if (
    s === "nominal" ||
    s === "attention" ||
    s === "unknown" ||
    s === "not_checked" ||
    s === "stale" ||
    s === "partial"
  ) {
    return { status: s, label: DYNAMIC_STATUS_LABELS[s] };
  }
  return { status: "unknown", label: DYNAMIC_STATUS_LABELS.unknown };
}

function normalizeCoverage(raw: unknown): { coverage: HealthCoverage; label: string } {
  const s = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  if (s === "covered" || s === "partial" || s === "none") {
    return { coverage: s, label: COVERAGE_LABELS[s] };
  }
  return { coverage: "none", label: COVERAGE_LABELS.none };
}

function normalizeGroup(raw: unknown, fallback: HealthMetricGroup = "simulator"): HealthMetricGroup {
  const s = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  if (s === "robot" || s === "robot_telemetry" || s === "hardware" || s === "telemetry") {
    return "robot";
  }
  if (s === "simulator" || s === "sim" || s === "simulation" || s === "simulator_observations") {
    return "simulator";
  }
  return fallback;
}

function basename(path: string): string {
  const parts = path.split("/");
  return parts[parts.length - 1] || path;
}

function isJsonArtifact(artifact: ArtifactLike): boolean {
  const path = typeof artifact.path === "string" ? artifact.path.toLowerCase() : "";
  const media = typeof artifact.media_type === "string" ? artifact.media_type.toLowerCase() : "";
  return path.endsWith(".json") || media === "application/json";
}

// Discover health.json for one evaluator panel, preferring result.advisory.details_file.uri
// and falling back to an evaluator-output artifact named health.json.
export function findHealthJsonArtifact<T extends ArtifactLike>(
  artifacts: readonly T[],
  evaluatorId: string,
  result: unknown,
): T | null {
  if (evaluatorId === "" || evaluatorId === "verifier") {
    return null;
  }
  const stored = objectRecord(result);
  const advisory = stored ? objectRecord(stored.advisory) : null;
  const detailsFile = advisory ? objectRecord(advisory.details_file) : null;
  const detailsUri = detailsFile ? textOrNull(detailsFile.uri) : null;
  const detailsSha = detailsFile ? textOrNull(detailsFile.sha256) : null;

  if (detailsSha !== null) {
    const bySha = artifacts.find(
      (a) => a && typeof a.sha256 === "string" && a.sha256 === detailsSha && isJsonArtifact(a),
    );
    if (bySha) {
      return bySha;
    }
  }

  if (detailsUri !== null) {
    const cleanUri = detailsUri.replace(/^\.\//, "");
    const uriBase = basename(cleanUri);
    const byExact = artifacts.find(
      (a) =>
        a &&
        typeof a.path === "string" &&
        isJsonArtifact(a) &&
        (a.path === cleanUri ||
          a.path === "evaluators/" + evaluatorId + "/" + cleanUri ||
          (a.producer === evaluatorId && basename(a.path) === uriBase)),
    );
    if (byExact) {
      return byExact;
    }
  }

  const byOutput = artifacts.find(
    (a) =>
      a &&
      a.role === "evaluator-output" &&
      a.producer === evaluatorId &&
      typeof a.path === "string" &&
      basename(a.path).toLowerCase() === "health.json" &&
      isJsonArtifact(a),
  );
  return byOutput || null;
}

function thresholdLabel(threshold: Record<string, unknown> | null): string | null {
  if (threshold === null) {
    return null;
  }
  const explicit = textOrNull(threshold.label);
  if (explicit !== null) {
    return explicit;
  }
  const fallHeight = numOrNull(threshold.fall_height_m);
  if (fallHeight !== null) {
    return "fall height " + fallHeight.toFixed(2) + " m";
  }
  return null;
}

function parseMetricItem(
  item: unknown,
  defaultGroup: HealthMetricGroup,
  fallbackRef: string | null,
): HealthMetricRow | null {
  const rec = objectRecord(item);
  if (rec === null) {
    return null;
  }
  const id = textOrNull(rec.id) || textOrNull(rec.key) || textOrNull(rec.name) || "";
  const label = textOrNull(rec.label) || textOrNull(rec.name) || (id ? humanizeKey(id) : null);
  if (label === null) {
    return null;
  }
  const group = normalizeGroup(rec.group ?? rec.source, defaultGroup);
  const { status, label: statusLabel } = normalizeStatus(rec.status);
  const unit = textOrNull(rec.unit);
  const formatted = textOrNull(rec.formatted);
  const valueText =
    status === "not_recorded" ? "—" : formatValue(rec.value, unit, formatted);
  const atText =
    status === "not_recorded"
      ? "—"
      : formatAt(rec.at_s ?? rec.timestamp_s ?? rec.at);
  let referenceText = textOrNull(rec.reference) || textOrNull(rec.threshold_label) || "";
  if (referenceText === "" && numOrNull(rec.threshold) !== null) {
    referenceText = formatValue(rec.threshold, unit, null);
  }
  if (
    referenceText === "" &&
    fallbackRef !== null &&
    /height/i.test(id + " " + label)
  ) {
    referenceText = fallbackRef;
  }
  const note = textOrNull(rec.note) || textOrNull(rec.reason);
  return {
    id: id || label.toLowerCase().replace(/[^a-z0-9]+/g, "_"),
    label: label,
    group: group,
    valueText: valueText,
    atText: atText,
    referenceText: referenceText || "—",
    status: status,
    statusLabel: statusLabel,
    note: note,
  };
}

function parseNotRecordedItem(item: unknown): HealthMetricRow | null {
  if (typeof item === "string" && item.trim() !== "") {
    const id = item.trim();
    return {
      id: id,
      label: humanizeKey(id),
      group: "robot",
      valueText: "—",
      atText: "—",
      referenceText: "—",
      status: "not_recorded",
      statusLabel: "Not recorded",
      note: DEFAULT_NOT_RECORDED_NOTE,
    };
  }
  const rec = objectRecord(item);
  if (rec === null) {
    return null;
  }
  const id = textOrNull(rec.id) || textOrNull(rec.key) || textOrNull(rec.name) || "";
  const label = textOrNull(rec.label) || textOrNull(rec.name) || (id ? humanizeKey(id) : null);
  if (label === null) {
    return null;
  }
  const group = normalizeGroup(rec.group ?? rec.source, "robot");
  const note = textOrNull(rec.reason) || textOrNull(rec.note) || DEFAULT_NOT_RECORDED_NOTE;
  return {
    id: id || label.toLowerCase().replace(/[^a-z0-9]+/g, "_"),
    label: label,
    group: group,
    valueText: "—",
    atText: "—",
    referenceText: "—",
    status: "not_recorded",
    statusLabel: "Not recorded",
    note: note,
  };
}

function buildSourceChips(
  source: Record<string, unknown> | null,
  simulatorNameFallback: string | null,
  simulatorRows: readonly HealthMetricRow[],
  robotRows: readonly HealthMetricRow[],
): HealthSourceChip[] {
  const chips: HealthSourceChip[] = [];
  const kind = source ? textOrNull(source.kind) : null;
  const simName =
    (source && (textOrNull(source.simulator) || textOrNull(source.name))) ||
    simulatorNameFallback;
  const topic =
    source && textOrNull(source.topic)
      ? textOrNull(source.topic)
      : source && Array.isArray(source.topics) && source.topics.length > 0
        ? source.topics.filter((t): t is string => typeof t === "string" && t.trim() !== "").join(", ")
        : null;

  const hasSim = simulatorRows.some((r) => r.status !== "not_recorded") || kind === "simulator" || simName !== null;
  if (hasSim) {
    const base = simName ? "Simulator (" + simName + ")" : "Simulator";
    const detail = topic ? base + " · " + topic : base;
    chips.push({ label: "Data", detail: detail, muted: false });
  } else if (kind === "robot") {
    const detail = topic ? "Robot · " + topic : "Robot";
    chips.push({ label: "Data", detail: detail, muted: false });
  }

  const hasRecordedRobot = robotRows.some((r) => r.status !== "not_recorded");
  const explicitRobotFlag = source ? source.robot_telemetry_recorded : undefined;
  if (hasRecordedRobot || explicitRobotFlag === true) {
    chips.push({ label: "Robot telemetry", detail: "Recorded", muted: false });
  } else if (robotRows.length > 0 || explicitRobotFlag === false || hasSim) {
    chips.push({ label: "Robot telemetry", detail: "Not recorded", muted: true });
  }

  return chips;
}

function parseDynamicAdapter(raw: unknown): DynamicHealthAdapterSummary | null {
  const rec = objectRecord(raw);
  if (rec === null) {
    return null;
  }
  const { coverage, label: coverageLabel } = normalizeCoverage(rec.coverage);
  const hostHealth = objectRecord(rec.host_health);
  const sampleCount = hostHealth ? numOrNull(hostHealth.sample_count) : null;
  const clock = hostHealth ? textOrNull(hostHealth.clock) : null;
  const reason =
    textOrNull(rec.reason) || (hostHealth ? textOrNull(hostHealth.reason) : null);
  return {
    adapter: textOrNull(rec.adapter),
    coverage: coverage,
    coverageLabel: coverageLabel,
    status: textOrNull(rec.status),
    reason: reason,
    robot: textOrNull(rec.robot),
    distribution: textOrNull(rec.distribution) || textOrNull(rec.robot_distribution),
    declaredCount: Array.isArray(rec.declared_items) ? rec.declared_items.length : 0,
    realRobotOnlyCount: Array.isArray(rec.real_robot_only_items)
      ? rec.real_robot_only_items.length
      : 0,
    sampleCount: sampleCount,
    clock: clock,
  };
}

function parseDynamicItem(raw: unknown): DynamicHealthItemRow | null {
  const rec = objectRecord(raw);
  if (rec === null) {
    return null;
  }
  const id = textOrNull(rec.id);
  if (id === null) {
    return null;
  }
  const adapter = textOrNull(rec.adapter) || "unknown";
  const realRobotOnly = rec.real_robot_only === true;
  const { status, label: statusLabel } = normalizeDynamicStatus(rec.status);
  const unit = textOrNull(rec.unit);
  const formattedValue: DynamicValueFormat =
    status === "unknown" || status === "not_checked"
      ? { text: "—", parts: null }
      : formatDynamicValueParts(rec.value, unit);
  const valueText = formattedValue.text;
  const freshnessText =
    status === "unknown" || status === "not_checked"
      ? "—"
      : formatAgeNs(rec.age_ns);
  const thresholdText = formatThresholds(rec.thresholds);
  const label = textOrNull(rec.label) || humanizeDynamicId(id, realRobotOnly);
  const description = textOrNull(rec.description);
  const reason = textOrNull(rec.reason);
  return {
    id: id,
    adapter: adapter,
    label: label,
    description: description,
    valueText: valueText,
    valueParts: formattedValue.parts,
    freshnessText: freshnessText,
    thresholdText: thresholdText,
    status: status,
    statusLabel: statusLabel,
    realRobotOnly: realRobotOnly,
    reason: reason,
  };
}

function parseBehaviorContext(raw: unknown): HealthContextChip[] {
  const rec = objectRecord(raw);
  if (rec === null) {
    return [];
  }
  const fields: ReadonlyArray<readonly [string, string]> = [
    ["robot", "Robot"],
    ["scenario", "Scenario"],
    ["configuration", "Config"],
    ["world", "World"],
    ["simulator", "Simulator"],
  ];
  const chips: HealthContextChip[] = [];
  for (const [key, label] of fields) {
    const val = textOrNull(rec[key]);
    if (val !== null) {
      chips.push({ label: label, value: val });
    }
  }
  return chips;
}

function parseDynamicTrial(raw: unknown): {
  trialIndex: number | null;
  trialName: string | null;
  view: DynamicHealthTrialView;
} | null {
  const rec = objectRecord(raw);
  if (rec === null) {
    return null;
  }
  const adaptersRec = objectRecord(rec.adapters);
  const robotAdapter = adaptersRec ? parseDynamicAdapter(adaptersRec.robot) : null;
  const hostAdapter = adaptersRec ? parseDynamicAdapter(adaptersRec[HOST_VITALS_ADAPTER]) : null;
  const behaviorRec = objectRecord(rec.behavior);
  const behaviorContext = parseBehaviorContext(behaviorRec);

  const robotItems: DynamicHealthItemRow[] = [];
  const hostItems: DynamicHealthItemRow[] = [];
  const otherItems: DynamicHealthItemRow[] = [];
  const robotAdapterName = robotAdapter ? robotAdapter.adapter : null;

  if (Array.isArray(rec.items)) {
    for (const rawItem of rec.items) {
      const item = parseDynamicItem(rawItem);
      if (item === null) {
        continue;
      }
      if (item.adapter === HOST_VITALS_ADAPTER) {
        hostItems.push(item);
      } else if (robotAdapterName === null || item.adapter === robotAdapterName) {
        robotItems.push(item);
      } else {
        otherItems.push(item);
      }
    }
  }

  // Build ordered status counts from status_counts or from parsed items.
  const countMap: Partial<Record<DynamicHealthStatus, number>> = {};
  const rawCounts = objectRecord(rec.status_counts);
  if (rawCounts !== null) {
    for (const [k, v] of Object.entries(rawCounts)) {
      const count = numOrNull(v);
      if (count !== null && count > 0) {
        const { status } = normalizeDynamicStatus(k);
        countMap[status] = (countMap[status] || 0) + count;
      }
    }
  } else {
    for (const item of [...robotItems, ...hostItems, ...otherItems]) {
      countMap[item.status] = (countMap[item.status] || 0) + 1;
    }
  }
  const statusCounts: DynamicHealthStatusCount[] = [];
  for (const status of DYNAMIC_STATUS_ORDER) {
    const count = countMap[status] || 0;
    if (count > 0) {
      statusCounts.push({
        status: status,
        label: DYNAMIC_STATUS_LABELS[status],
        count: count,
      });
    }
  }

  const obsRec = objectRecord(rec.observations);
  const observationOrigin = obsRec ? textOrNull(obsRec.origin) : null;
  const snapshotCount = obsRec ? numOrNull(obsRec.snapshot_count) : null;
  const observationReason = obsRec ? textOrNull(obsRec.reason) : null;

  const hasContent =
    robotItems.length > 0 ||
    hostItems.length > 0 ||
    otherItems.length > 0 ||
    robotAdapter !== null ||
    hostAdapter !== null ||
    behaviorContext.length > 0;
  if (!hasContent) {
    return null;
  }

  return {
    trialIndex: numOrNull(rec.trial),
    trialName: behaviorRec ? textOrNull(behaviorRec.trial) : null,
    view: {
      behaviorContext: behaviorContext,
      robotAdapter: robotAdapter,
      hostAdapter: hostAdapter,
      robotItems: robotItems,
      hostItems: hostItems,
      otherItems: otherItems,
      statusCounts: statusCounts,
      observationOrigin: observationOrigin,
      snapshotCount: snapshotCount,
      observationReason: observationReason,
    },
  };
}

function parseTrial(rawTrial: Record<string, unknown>): HealthTrialView | null {
  const trialObj = objectRecord(rawTrial.trial);
  const name =
    textOrNull(rawTrial.name) ||
    textOrNull(rawTrial.trial) ||
    (trialObj ? textOrNull(trialObj.name) : null) ||
    null;
  const source = objectRecord(rawTrial.source);
  const threshold = objectRecord(rawTrial.threshold);
  const fallbackRef = thresholdLabel(threshold);

  const simulatorRows: HealthMetricRow[] = [];
  const robotRows: HealthMetricRow[] = [];

  const pushRow = (row: HealthMetricRow | null): void => {
    if (row === null) {
      return;
    }
    if (row.group === "robot") {
      robotRows.push(row);
    } else {
      simulatorRows.push(row);
    }
  };

  if (Array.isArray(rawTrial.metrics)) {
    const defaultGroup = normalizeGroup(source ? source.kind : null, "simulator");
    for (const item of rawTrial.metrics) {
      pushRow(parseMetricItem(item, defaultGroup, fallbackRef));
    }
  }

  if (Array.isArray(rawTrial.not_recorded)) {
    for (const item of rawTrial.not_recorded) {
      pushRow(parseNotRecordedItem(item));
    }
  }

  // Legacy shape inside a trial or top-level object: simulator / robot sub-objects.
  const simObj = objectRecord(rawTrial.simulator);
  const robotObj = objectRecord(rawTrial.robot);
  const simNameFallback = simObj ? textOrNull(simObj.name) || textOrNull(simObj.simulator) : null;

  if (simObj !== null && simulatorRows.length === 0) {
    if (Array.isArray(simObj.metrics)) {
      for (const item of simObj.metrics) {
        pushRow(parseMetricItem(item, "simulator", fallbackRef));
      }
    } else {
      for (const [key, val] of Object.entries(simObj)) {
        const meta = LEGACY_METRIC_META[key];
        if (!meta || numOrNull(val) === null) {
          continue;
        }
        const atKey = key.replace(/_(m|deg|rad_s|m_s|nm|a|c|pct)$/, "") + "_at_s";
        const atVal = simObj[atKey];
        const fallHeight = threshold ? numOrNull(threshold.fall_height_m) : numOrNull(simObj.fall_height_m);
        const isBelow =
          (key === "min_base_height_m" || key === "min_height_m") &&
          fallHeight !== null &&
          (val as number) < fallHeight;
        pushRow({
          id: key,
          label: meta.label,
          group: meta.group,
          valueText: formatValue(val, meta.unit || null, null),
          atText: formatAt(atVal),
          referenceText:
            (key === "min_base_height_m" || key === "min_height_m") && fallHeight !== null
              ? "fall height " + fallHeight.toFixed(2) + " m"
              : "—",
          status: isBelow ? "below_threshold" : "recorded",
          statusLabel: isBelow ? "Below threshold" : "Recorded",
          note: null,
        });
      }
    }
  }

  // Flat legacy keys directly on the trial object.
  if (simulatorRows.length === 0) {
    for (const [key, val] of Object.entries(rawTrial)) {
      const meta = LEGACY_METRIC_META[key];
      if (!meta || numOrNull(val) === null) {
        continue;
      }
      pushRow({
        id: key,
        label: meta.label,
        group: meta.group,
        valueText: formatValue(val, meta.unit || null, null),
        atText: "—",
        referenceText:
          fallbackRef !== null && /height/i.test(key) ? fallbackRef : "—",
        status: "recorded",
        statusLabel: "Recorded",
        note: null,
      });
    }
  }

  if (robotObj !== null && robotRows.length === 0) {
    if (Array.isArray(robotObj.metrics)) {
      for (const item of robotObj.metrics) {
        pushRow(parseMetricItem(item, "robot", null));
      }
    }
    if (Array.isArray(robotObj.not_recorded)) {
      for (const item of robotObj.not_recorded) {
        pushRow(parseNotRecordedItem(item));
      }
    } else if (robotObj.recorded === false && robotRows.length === 0) {
      for (const key of ["joint_torque", "motor_current", "temperature", "battery"]) {
        pushRow(parseNotRecordedItem(key));
      }
    }
  }

  if (simulatorRows.length === 0 && robotRows.length === 0) {
    return null;
  }

  const simTopicFallback =
    source === null && simObj !== null && textOrNull(simObj.topic) !== null
      ? { kind: "simulator", simulator: simNameFallback, topic: textOrNull(simObj.topic) }
      : source;
  const sources = buildSourceChips(simTopicFallback, simNameFallback, simulatorRows, robotRows);

  const hasOnlyNotRecordedRobot =
    robotRows.length > 0 && robotRows.every((row) => row.status === "not_recorded");
  const firstNote = robotRows.find((row) => row.note !== null)?.note || DEFAULT_NOT_RECORDED_NOTE;
  const robotScopeNote = hasOnlyNotRecordedRobot ? firstNote : null;

  return {
    name: name,
    sources: sources,
    simulatorRows: simulatorRows,
    robotRows: robotRows,
    robotScopeNote: robotScopeNote,
    dynamic: null,
  };
}

export function parseHealthData(raw: unknown): HealthPanelData | null {
  const root = objectRecord(raw);
  if (root === null) {
    return null;
  }

  // Parse dynamic_health if present (either nested under root.dynamic_health or as root itself).
  const dynamicRoot =
    objectRecord(root.dynamic_health) ||
    (textOrNull(root.format)?.startsWith("livingproof-evaluator-health-dynamic/") ? root : null);
  const dynamicTrials: Array<{
    trialIndex: number | null;
    trialName: string | null;
    view: DynamicHealthTrialView;
  }> = [];
  if (dynamicRoot !== null && Array.isArray(dynamicRoot.trials)) {
    for (const item of dynamicRoot.trials) {
      const parsed = parseDynamicTrial(item);
      if (parsed !== null) {
        dynamicTrials.push(parsed);
      }
    }
  }

  const trials: HealthTrialView[] = [];
  if (Array.isArray(root.trials) && dynamicRoot !== root) {
    for (const item of root.trials) {
      const rec = objectRecord(item);
      if (rec === null) {
        continue;
      }
      const parsed = parseTrial(rec);
      if (parsed !== null) {
        trials.push(parsed);
      }
    }
  } else if (dynamicRoot !== root) {
    const parsed = parseTrial(root);
    if (parsed !== null) {
      trials.push(parsed);
    }
  }

  // Merge dynamic trials into parsed legacy/v2.1 trials, or create dynamic-only trials.
  if (dynamicTrials.length > 0) {
    if (trials.length === 0) {
      for (const dt of dynamicTrials) {
        trials.push({
          name: dt.trialName,
          sources: [],
          simulatorRows: [],
          robotRows: [],
          robotScopeNote: null,
          dynamic: dt.view,
        });
      }
    } else {
      for (let i = 0; i < dynamicTrials.length; i += 1) {
        const dt = dynamicTrials[i];
        const targetIdx =
          dt.trialIndex !== null &&
          dt.trialIndex >= 1 &&
          dt.trialIndex <= trials.length &&
          trials[dt.trialIndex - 1].dynamic === null
            ? dt.trialIndex - 1
            : i < trials.length && trials[i].dynamic === null
              ? i
              : -1;
        if (targetIdx >= 0) {
          trials[targetIdx].dynamic = dt.view;
          if (trials[targetIdx].name === null && dt.trialName !== null) {
            trials[targetIdx].name = dt.trialName;
          }
        } else {
          trials.push({
            name: dt.trialName,
            sources: [],
            simulatorRows: [],
            robotRows: [],
            robotScopeNote: null,
            dynamic: dt.view,
          });
        }
      }
    }
  }

  return trials.length === 0 ? null : { trials: trials };
}
