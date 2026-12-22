// SPDX-License-Identifier: Apache-2.0
// Structured Health evaluator metrics parser and artifact discovery.
// Supports both the structured health.json schema (trials[].source,
// trials[].threshold, trials[].metrics[], trials[].not_recorded[]) and legacy
// health.json payloads (top-level simulator/robot keys or single-trial
// metrics). No DOM access, so tests can load this file under Node.

export type HealthMetricGroup = "simulator" | "robot";
export type HealthMetricStatus = "recorded" | "below_threshold" | "above_threshold" | "not_recorded";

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

export interface HealthTrialView {
  name: string | null;
  sources: HealthSourceChip[];
  simulatorRows: HealthMetricRow[];
  robotRows: HealthMetricRow[];
  robotScopeNote: string | null;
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
  peak_current_a: { label: "Peak motor current", unit: "A", group: "robot" },
  max_temperature_c: { label: "Max temperature", unit: "°C", group: "robot" },
  min_battery_pct: { label: "Min battery", unit: "%", group: "robot" },
};

function objectRecord(value: unknown): Record<string, unknown> | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

function textOrNull(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
}

function numOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function humanizeKey(key: string): string {
  const mapped = ROBOT_NOT_RECORDED_LABELS[key.toLowerCase()];
  if (mapped) {
    return mapped;
  }
  const clean = key.replace(/[_-]+/g, " ").trim();
  return clean === "" ? key : clean.charAt(0).toUpperCase() + clean.slice(1);
}

function formatNumber(n: number): string {
  if (Number.isInteger(n)) {
    return String(n);
  }
  const fixed = Number(n.toFixed(4));
  return String(fixed);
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

function parseTrial(rawTrial: Record<string, unknown>): HealthTrialView | null {
  const name = textOrNull(rawTrial.name) || textOrNull(rawTrial.trial) || null;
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
  };
}

export function parseHealthData(raw: unknown): HealthPanelData | null {
  const root = objectRecord(raw);
  if (root === null) {
    return null;
  }
  const trials: HealthTrialView[] = [];
  if (Array.isArray(root.trials)) {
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
  } else {
    const parsed = parseTrial(root);
    if (parsed !== null) {
      trials.push(parsed);
    }
  }
  return trials.length === 0 ? null : { trials: trials };
}
