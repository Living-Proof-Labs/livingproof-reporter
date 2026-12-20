// SPDX-License-Identifier: Apache-2.0
// Runs inside the loaded viewer and turns the page into print/index.html:
// every printable run, grouped by world (when >1 world group and >5 scenarios)
// and scenario, newest first, each linking to its page. Labels come from the
// viewer's own rules (window.livingproofLabels): the scenario in words,
// "Run on 11 Dec, 09:06" with consistent HH:MM timestamps, and the verdict as
// stored. No ids or digests show. Serialised with toString(), so it must not
// use its module scope.
// runs: index.json entries that have a printable page.
// worldMeta: optional { byRunId: { [runId]: worldId }, titles: { [worldId]: title } }.
export function buildIndex(runs, worldMeta = {}) {
  const doc = document;
  const labels = window.livingproofLabels;
  const NO_WORLD_LABEL = "No world recorded";
  const MIN_GROUPED_SCENARIOS = 6;
  const byRunId = (worldMeta && worldMeta.byRunId) || {};
  const worldTitles = (worldMeta && worldMeta.titles) || {};

  const el = (tag, className, text) => {
    const node = doc.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const nameOf = (run) =>
    run.trial && typeof run.trial.name === "string"
      ? run.trial.name
      : typeof run.trial === "string"
        ? run.trial
        : "";
  const humanWorld = (worldId) => {
    const words = String(worldId)
      .split(/[-_\s]+/)
      .filter((w) => w !== "");
    if (words.length === 0) return String(worldId);
    return words.map((w, i) => (i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w)).join(" ");
  };
  const worldIdOf = (run) => {
    if (run && typeof byRunId[run.id] === "string" && byRunId[run.id] !== "") return byRunId[run.id];
    const w = run && run.world;
    if (typeof w === "string" && w !== "") return w;
    if (w && typeof w === "object" && typeof w.id === "string" && w.id !== "") return w.id;
    return null;
  };
  const worldTitleOf = (worldId, run) => {
    if (worldId === null) return NO_WORLD_LABEL;
    const inline = run && run.world && typeof run.world === "object" && typeof run.world.title === "string" ? run.world.title.trim() : "";
    if (inline) return inline;
    const resolved = typeof worldTitles[worldId] === "string" ? worldTitles[worldId].trim() : "";
    if (resolved) return resolved;
    return humanWorld(worldId);
  };
  const verdictLabel = (verdict) => {
    if (verdict === "PASS") return "passed";
    if (verdict === "FAIL") return "failed";
    return String(verdict).toLowerCase().replace(/[_-]+/g, " ");
  };
  const rollupText = (scenarios) => {
    let passed = 0;
    let failed = 0;
    const other = new Map();
    for (const s of scenarios) {
      const latest = s.runs[0];
      const v = latest && typeof latest.verdict === "string" && latest.verdict !== "" ? latest.verdict : "UNKNOWN";
      if (v === "PASS") passed += 1;
      else if (v === "FAIL") failed += 1;
      else other.set(v, (other.get(v) || 0) + 1);
    }
    const parts = [passed + " passed", failed + " failed"];
    const extra = [...other.keys()].sort((a, b) => {
      if (a === "INCONCLUSIVE") return -1;
      if (b === "INCONCLUSIVE") return 1;
      return a.localeCompare(b);
    });
    for (const v of extra) {
      const count = other.get(v) || 0;
      if (count > 0) parts.push(count + " " + verdictLabel(v));
    }
    return parts.join(" · ");
  };

  const groups = new Map();
  for (const run of runs) {
    const name = nameOf(run);
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push(run);
  }
  const scenarios = [...groups.entries()]
    .sort((a, b) => {
      if (a[0] === "") return 1;
      if (b[0] === "") return -1;
      return labels.scenarioText(a[0]).localeCompare(labels.scenarioText(b[0]));
    })
    .map(([name, group]) => {
      group.sort((a, b) => {
        const byTime = String(b.started_at || "").localeCompare(String(a.started_at || ""));
        if (byTime !== 0) return byTime;
        return String(b.id || "").toLowerCase().localeCompare(String(a.id || "").toLowerCase());
      });
      const latest = group[0];
      const worldId = worldIdOf(latest);
      return {
        name,
        runs: group,
        worldId,
        worldTitle: worldTitleOf(worldId, latest),
      };
    });

  const byWorld = new Map();
  for (const scenario of scenarios) {
    const key = scenario.worldId;
    if (!byWorld.has(key)) byWorld.set(key, { worldId: key, title: scenario.worldTitle, scenarios: [] });
    byWorld.get(key).scenarios.push(scenario);
  }
  const worlds = [...byWorld.values()].sort((a, b) => {
    if (a.worldId === null && b.worldId === null) return 0;
    if (a.worldId === null) return 1;
    if (b.worldId === null) return -1;
    const cmp = a.title.localeCompare(b.title, undefined, { sensitivity: "base" });
    return cmp !== 0 ? cmp : a.worldId.localeCompare(b.worldId);
  });

  const hasRecordedWorld = worlds.some((w) => w.worldId !== null);
  const grouped = hasRecordedWorld && worlds.length > 1 && scenarios.length >= MIN_GROUPED_SCENARIOS;

  const renderScenario = (scenario, headingTag) => {
    const dates = labels.runDates(
      scenario.runs.map((run) => ({ id: run.id, startedAt: run.started_at || null })),
      { alwaysTime: true },
    );
    const section = el("section", "printable-scenario");
    const heading = el(headingTag, "scenario-name");
    if (scenario.name === "") {
      heading.textContent = "Runs without a scenario name";
    } else {
      const label = labels.scenarioLabel(scenario.name);
      heading.appendChild(doc.createTextNode(label.words));
      if (label.chip !== null) {
        heading.appendChild(doc.createTextNode(" "));
        heading.appendChild(el("span", "repeat-chip", label.chip));
      }
    }
    section.appendChild(heading);
    const list = el("ul", "printable-runs");
    for (const run of scenario.runs) {
      const item = el("li", "printable-run");
      const link = el("a", "", (dates.get(run.id) || { label: "Run" }).label);
      link.href = "print/" + encodeURIComponent(run.id) + "/";
      item.appendChild(link);
      if (typeof run.verdict === "string" && run.verdict !== "") {
        item.appendChild(doc.createTextNode(" "));
        const badge = el("span", "badge badge-" + run.verdict.replace(/[^A-Za-z0-9_-]/g, ""), run.verdict);
        item.appendChild(badge);
      }
      list.appendChild(item);
    }
    section.appendChild(list);
    return section;
  };

  const card = el("section", "card printable-index");
  card.setAttribute("aria-labelledby", "printable-index-heading");
  card.appendChild(el("h2", "", grouped ? "Runs by world and scenario" : "Runs by scenario")).id =
    "printable-index-heading";
  card.appendChild(
    el(
      "p",
      "card-note",
      grouped
        ? "Newest first within each scenario. Each link opens that run's printable page. Dates and times are in UTC."
        : "Newest first. Each link opens that run's printable page. Dates and times are in UTC.",
    ),
  );

  if (grouped) {
    for (const world of worlds) {
      const worldSection = el("section", "printable-world");
      const head = el("div", "printable-world-head");
      head.appendChild(el("h3", "printable-world-title", world.title));
      const runCount = world.scenarios.reduce((sum, s) => sum + s.runs.length, 0);
      const scenText = world.scenarios.length === 1 ? "1 scenario" : world.scenarios.length + " scenarios";
      const runText = runCount === 1 ? "1 run" : runCount + " runs";
      head.appendChild(
        el(
          "p",
          "printable-world-meta",
          scenText + " · " + runText + " · Latest run per scenario: " + rollupText(world.scenarios),
        ),
      );
      worldSection.appendChild(head);
      for (const scenario of world.scenarios) {
        worldSection.appendChild(renderScenario(scenario, "h4"));
      }
      card.appendChild(worldSection);
    }
  } else {
    for (const scenario of scenarios) {
      card.appendChild(renderScenario(scenario, "h3"));
    }
  }

  const detail = doc.getElementById("run-detail");
  detail.replaceChildren(card);
  doc.querySelectorAll("#run-switch, #runs-status, .history-crumb").forEach((node) => node.remove());
  const h1 = doc.querySelector(".page-header h1");
  if (h1) h1.textContent = "Printable run pages";
  const subtitle = doc.querySelector(".page-header .subtitle");
  if (subtitle) subtitle.textContent = "Every run in this report as a static page that reads without JavaScript.";
  return groups.size;
}
