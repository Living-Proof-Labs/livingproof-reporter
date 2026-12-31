// SPDX-License-Identifier: Apache-2.0
// Display rows for the Provenance section. The page draws only fields the
// saved provenance object stores. It does not invent a robot, a policy, or
// any other value the file did not store. No DOM access, so tests can load
// this file under Node.

export interface ProvenanceRow {
  label: string;
  // null means the file stored null, or an always-listed field is absent.
  // The page shows that the same way it shows an empty commit.
  value: string | null;
}

interface ScalarField {
  key: string;
  label: string;
  // Verifier version, commit, and completed time were already on the page.
  // They stay listed when the key is absent. The other fields do not.
  always: boolean;
}

// Order follows the keys on the saved provenance object.
const SCALAR_FIELDS: ScalarField[] = [
  { key: "verifier_version", label: "Verifier Version", always: true },
  { key: "config_ref", label: "Config Ref", always: false },
  { key: "config_sha256", label: "Config Digest", always: false },
  { key: "commit", label: "Commit", always: true },
  { key: "completed_at", label: "Completed At", always: true },
  { key: "ci_run_url", label: "CI Run", always: false },
];

const SIMULATOR_FIELDS: { key: string; label: string }[] = [
  { key: "name", label: "Simulator" },
  { key: "distribution", label: "Simulator Distribution" },
  { key: "version", label: "Simulator Version" },
  { key: "entry_point", label: "Simulator Entry Point" },
];

function objectRecord(value: unknown): Record<string, unknown> | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

// A string is shown as stored, including an empty string. Null is the empty
// cell. Any other type is not a displayable value, so the row is left out.
function scalarText(value: unknown): string | null | undefined {
  if (value === null) {
    return null;
  }
  if (typeof value === "string") {
    return value;
  }
  return undefined;
}

function pushScalar(
  rows: ProvenanceRow[],
  record: Record<string, unknown> | null,
  field: ScalarField,
): void {
  const present = record !== null && Object.hasOwn(record, field.key);
  if (!present) {
    if (field.always) {
      rows.push({ label: field.label, value: null });
    }
    return;
  }
  const text = scalarText(record[field.key]);
  if (text === undefined) {
    return;
  }
  rows.push({ label: field.label, value: text });
}

// The robot row comes from provenance.robot.name only. A stored null robot
// stays visible like a null simulator. An object with no stored name text,
// or any other type, adds no row, so the page never invents a robot.
function robotRows(value: unknown): ProvenanceRow[] {
  if (value === null) {
    return [{ label: "Robot", value: null }];
  }
  const record = objectRecord(value);
  if (record === null || !Object.hasOwn(record, "name")) {
    return [];
  }
  const text = scalarText(record.name);
  if (text === undefined) {
    return [];
  }
  return [{ label: "Robot", value: text }];
}

function simulatorRows(value: unknown): ProvenanceRow[] {
  if (value === null) {
    return [{ label: "Simulator", value: null }];
  }
  const record = objectRecord(value);
  if (record === null) {
    return [];
  }
  const rows: ProvenanceRow[] = [];
  for (const field of SIMULATOR_FIELDS) {
    if (!Object.hasOwn(record, field.key)) {
      continue;
    }
    const text = scalarText(record[field.key]);
    if (text === undefined) {
      continue;
    }
    rows.push({ label: field.label, value: text });
  }
  return rows;
}

interface ExtractedPackage {
  pkg?: string | null;
  wheel?: string | null;
  sha256?: string | null;
}

function extractInstalledPackage(value: unknown): ExtractedPackage | null {
  const record = objectRecord(value);
  if (record === null) {
    return null;
  }
  const name = Object.hasOwn(record, "name") ? scalarText(record.name) : undefined;
  const version = Object.hasOwn(record, "version") ? scalarText(record.version) : undefined;
  const wheel = Object.hasOwn(record, "wheel") ? scalarText(record.wheel) : undefined;
  const sha256 = Object.hasOwn(record, "sha256") ? scalarText(record.sha256) : undefined;

  let pkg: string | null | undefined;
  if (typeof name === "string" && typeof version === "string") {
    pkg = [name, version].filter((part) => part !== "").join(" ");
  } else if (typeof name === "string") {
    pkg = name;
  } else if (typeof version === "string") {
    pkg = version;
  } else if (name === null || version === null) {
    pkg = null;
  }

  if (pkg === undefined && wheel === undefined && sha256 === undefined) {
    return null;
  }
  return { pkg, wheel, sha256 };
}

function installedPackageRows(value: unknown): ProvenanceRow[] {
  if (!Array.isArray(value)) {
    return [];
  }
  const items: ExtractedPackage[] = [];
  for (const entry of value) {
    const extracted = extractInstalledPackage(entry);
    if (extracted !== null) {
      items.push(extracted);
    }
  }
  const rows: ProvenanceRow[] = [];
  for (let index = 0; index < items.length; index += 1) {
    const item = items[index];
    const suffix = items.length > 1 ? " " + (index + 1) : "";
    if (item.pkg !== undefined) {
      rows.push({ label: "Installed Package" + suffix, value: item.pkg });
    }
    if (item.wheel !== undefined) {
      rows.push({ label: "Installed Wheel" + suffix, value: item.wheel });
    }
    if (item.sha256 !== undefined) {
      rows.push({ label: "Installed Wheel" + suffix + " Digest", value: item.sha256 });
    }
  }
  return rows;
}

export function provenanceRows(provenance: unknown): ProvenanceRow[] {
  const record = objectRecord(provenance);
  const rows: ProvenanceRow[] = [];
  for (const field of SCALAR_FIELDS) {
    pushScalar(rows, record, field);
  }
  if (record !== null && Object.hasOwn(record, "robot")) {
    rows.push(...robotRows(record.robot));
  }
  if (record !== null && Object.hasOwn(record, "simulator")) {
    rows.push(...simulatorRows(record.simulator));
  }
  if (record !== null && Object.hasOwn(record, "installed_packages")) {
    rows.push(...installedPackageRows(record.installed_packages));
  }
  return rows;
}
