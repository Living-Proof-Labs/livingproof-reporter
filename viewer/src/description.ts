// SPDX-License-Identifier: Apache-2.0
// Pure helpers that resolve the "What this run does" card from run.json and
// stored x-scenario-description / x-world files. Stored text stays verbatim,
// with no added wording or verdict. Scenario id and version appear only when
// run.json carries them. No DOM access, so tests can load this file under Node.

export interface StoredRef {
  id: string | null;
  version: string | null;
}

export interface WorldDescription {
  title: string | null;
  description: string | null;
  ref: StoredRef | null;
}

export interface RunDescription {
  scenarioTitle: string | null;
  scenarioDescription: string | null;
  successCriteria: string[];
  scenarioRef: StoredRef | null;
  world: WorldDescription | null;
}

function objectRecord(value: unknown): Record<string, unknown> | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

function storedText(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value : null;
}

function storedRef(value: unknown): StoredRef | null {
  const record = objectRecord(value);
  if (record === null) {
    return null;
  }
  const id = storedText(record.id);
  const version = storedText(record.version);
  if (id === null && version === null) {
    return null;
  }
  return { id: id, version: version };
}

function docVersion(record: Record<string, unknown>): string | null {
  return storedText(record.content_version) ?? storedText(record.version);
}

function sameWorld(a: Record<string, unknown>, b: Record<string, unknown>): boolean {
  const aId = storedText(a.id);
  const bId = storedText(b.id);
  if (aId !== null && bId !== null && aId !== bId) {
    return false;
  }
  const aVersion = docVersion(a);
  const bVersion = docVersion(b);
  if (aVersion !== null && bVersion !== null && aVersion !== bVersion) {
    return false;
  }
  return true;
}

function extractCriteria(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  const out: string[] = [];
  for (const item of value) {
    if (typeof item === "string") {
      if (item.trim() !== "") {
        out.push(item);
      }
      continue;
    }
    const record = objectRecord(item);
    if (record !== null) {
      const text = storedText(record.text);
      if (text !== null) {
        out.push(text);
      }
    }
  }
  return out;
}

export function runDescription(
  run: unknown,
  scenarioDoc: unknown,
  worldDoc: unknown,
): RunDescription | null {
  const runRecord = objectRecord(run);
  const scenarioRef = storedRef(runRecord?.scenario);
  const worldRef = storedRef(runRecord?.world);

  const scenarioRoot = objectRecord(scenarioDoc);
  const mission = objectRecord(scenarioRoot?.mission);
  const scenarioTitle = storedText(mission?.title) ?? storedText(scenarioRoot?.title);
  const scenarioDescription =
    storedText(mission?.description) ?? storedText(scenarioRoot?.description);
  const successCriteria = extractCriteria(
    mission?.success_criteria ?? scenarioRoot?.success_criteria,
  );

  const runWorldRecord = objectRecord(runRecord?.world);
  const docWorld = objectRecord(scenarioRoot?.world);
  const fileWorld = objectRecord(worldDoc);
  const usableDocWorld =
    docWorld !== null && (runWorldRecord === null || sameWorld(docWorld, runWorldRecord))
      ? docWorld
      : null;

  let worldTitle: string | null = null;
  let worldText: string | null = null;
  if (fileWorld !== null && usableDocWorld !== null && !sameWorld(usableDocWorld, fileWorld)) {
    // The stored x-world document is the world this trial actually ran in.
    worldTitle = storedText(fileWorld.title);
    worldText = storedText(fileWorld.description);
  } else {
    worldTitle = storedText(usableDocWorld?.title) ?? storedText(fileWorld?.title);
    worldText = storedText(usableDocWorld?.description) ?? storedText(fileWorld?.description);
  }

  const world: WorldDescription | null =
    worldTitle !== null || worldText !== null
      ? { title: worldTitle, description: worldText, ref: worldRef }
      : null;

  if (
    scenarioTitle === null &&
    scenarioDescription === null &&
    successCriteria.length === 0 &&
    scenarioRef === null &&
    world === null
  ) {
    return null;
  }

  return {
    scenarioTitle: scenarioTitle,
    scenarioDescription: scenarioDescription,
    successCriteria: successCriteria,
    scenarioRef: scenarioRef,
    world: world,
  };
}
