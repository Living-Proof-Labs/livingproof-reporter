(function () {
  "use strict";

  const statusEl = document.getElementById("runs-status");
  const listEl = document.getElementById("runs-list");
  const detailEl = document.getElementById("run-detail");

  function clear(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function badge(verdict) {
    const span = document.createElement("span");
    const safe = ["PASS", "FAIL", "INCONCLUSIVE"].includes(verdict) ? verdict : "INCONCLUSIVE";
    span.className = "badge badge-" + safe;
    span.textContent = verdict || "UNKNOWN";
    return span;
  }

  function addRow(table, label, value) {
    const tr = document.createElement("tr");
    const th = document.createElement("th");
    th.textContent = label;
    const td = document.createElement("td");
    if (value instanceof Node) {
      td.appendChild(value);
    } else {
      td.textContent = value == null ? "—" : String(value);
    }
    tr.appendChild(th);
    tr.appendChild(td);
    table.appendChild(tr);
  }

  function renderRunDetail(run) {
    clear(detailEl);
    const table = document.createElement("table");
    table.className = "meta-table";
    addRow(table, "Run ID", run.id);
    addRow(table, "Format", run.format);
    addRow(table, "Trial", run.trial && run.trial.name);
    addRow(table, "Verdict", badge(run.verdict));
    addRow(table, "Verifier Version", run.provenance && run.provenance.verifier_version);
    addRow(table, "Commit", run.provenance && run.provenance.commit);
    addRow(table, "Started At", run.provenance && run.provenance.started_at);
    addRow(table, "Completed At", run.provenance && run.provenance.completed_at);
    detailEl.appendChild(table);

    const evalHeading = document.createElement("h3");
    evalHeading.textContent = "Evaluators";
    detailEl.appendChild(evalHeading);
    const evalPre = document.createElement("pre");
    evalPre.className = "json-block";
    evalPre.textContent = JSON.stringify(run.evaluators || [], null, 2);
    detailEl.appendChild(evalPre);

    const evHeading = document.createElement("h3");
    evHeading.textContent = "Evidence References";
    detailEl.appendChild(evHeading);
    const evPre = document.createElement("pre");
    evPre.className = "json-block";
    evPre.textContent = JSON.stringify(run.evidence_references || [], null, 2);
    detailEl.appendChild(evPre);
  }

  async function loadRun(entry, button) {
    for (const btn of listEl.querySelectorAll(".run-button")) {
      btn.removeAttribute("aria-current");
    }
    button.setAttribute("aria-current", "true");
    detailEl.textContent = "Loading " + entry.path + "…";
    try {
      const response = await fetch(entry.path, { cache: "no-store" });
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      const run = await response.json();
      renderRunDetail(run);
    } catch (err) {
      detailEl.textContent = "Failed to load run: " + err.message;
    }
  }

  async function init() {
    try {
      const response = await fetch("index.json", { cache: "no-store" });
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      const index = await response.json();
      const runs = Array.isArray(index.runs) ? index.runs : [];
      if (runs.length === 0) {
        statusEl.textContent = "No runs listed in index.json.";
        return;
      }
      statusEl.textContent = "";
      runs.forEach(function (entry, idx) {
        const li = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.className = "run-button";
        const label = document.createElement("span");
        label.textContent = (entry.trial || entry.id) + " (" + entry.id + ")";
        button.appendChild(label);
        button.appendChild(badge(entry.verdict));
        button.addEventListener("click", function () {
          loadRun(entry, button);
        });
        li.appendChild(button);
        listEl.appendChild(li);
        if (idx === 0) {
          loadRun(entry, button);
        }
      });
    } catch (err) {
      statusEl.textContent = "Cannot load index.json: " + err.message;
    }
  }

  init();
})();
