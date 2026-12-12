// SPDX-License-Identifier: Apache-2.0
// Runs inside the loaded viewer and turns the page into print/index.html:
// every printable run, grouped by scenario, newest first, each linking to its
// page. Labels come from the viewer's own rules (window.livingproofLabels):
// the scenario in words, "Run on 11 Dec" with the time added when two runs of
// a scenario share a day, and the verdict as stored. No ids or digests show.
// Serialised with toString(), so it must not use its module scope.
// runs: index.json entries that have a printable page.
export function buildIndex(runs) {
  const doc = document;
  const labels = window.livingproofLabels;
  const el = (tag, className, text) => {
    const node = doc.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const nameOf = (run) => (run.trial && typeof run.trial.name === "string" ? run.trial.name : typeof run.trial === "string" ? run.trial : "");

  const groups = new Map();
  for (const run of runs) {
    const name = nameOf(run);
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push(run);
  }
  const ordered = [...groups.entries()].sort((a, b) => {
    if (a[0] === "") return 1;
    if (b[0] === "") return -1;
    return labels.scenarioText(a[0]).localeCompare(labels.scenarioText(b[0]));
  });

  const card = el("section", "card printable-index");
  card.setAttribute("aria-labelledby", "printable-index-heading");
  card.appendChild(el("h2", "", "Printable run pages")).id = "printable-index-heading";
  card.appendChild(el("p", "card-note", "Each run as a static page that reads without JavaScript. Dates and times are in UTC."));
  for (const [name, group] of ordered) {
    group.sort((a, b) => String(b.started_at || "").localeCompare(String(a.started_at || "")));
    const dates = labels.runDates(group.map((run) => ({ id: run.id, startedAt: run.started_at || null })));
    const section = el("section", "printable-scenario");
    const heading = el("h3", "scenario-name");
    if (name === "") {
      heading.textContent = "Runs without a scenario name";
    } else {
      const label = labels.scenarioLabel(name);
      heading.appendChild(doc.createTextNode(label.words));
      if (label.chip !== null) {
        heading.appendChild(doc.createTextNode(" "));
        heading.appendChild(el("span", "repeat-chip", label.chip));
      }
    }
    section.appendChild(heading);
    const list = el("ul", "printable-runs");
    for (const run of group) {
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
    card.appendChild(section);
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
