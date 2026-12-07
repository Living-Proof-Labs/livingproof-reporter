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

  const files = window.LivingProofRun;
  let schemaPromise = null;

  function loadSchema() {
    if (schemaPromise === null) {
      schemaPromise = fetch("run.schema.json", { cache: "no-store" }).then(function (response) {
        if (!response.ok) {
          throw new Error("HTTP " + response.status);
        }
        return response.json();
      });
    }
    return schemaPromise;
  }

  function heading(text) {
    const h = document.createElement("h3");
    h.textContent = text;
    return h;
  }

  function jsonBlock(value) {
    const pre = document.createElement("pre");
    pre.className = "json-block";
    pre.textContent = typeof value === "string" ? value : JSON.stringify(value, null, 2);
    return pre;
  }

  function artifactLink(entry, artifact) {
    const a = document.createElement("a");
    a.href = files.artifactUrl(entry, artifact);
    a.textContent = artifact.path;
    return a;
  }

  async function renderEvaluatorResult(entry, artifact, container) {
    const label = document.createElement("p");
    label.appendChild(artifactLink(entry, artifact));
    container.appendChild(label);
    try {
      const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store" });
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      container.appendChild(jsonBlock(await response.json()));
    } catch (err) {
      container.appendChild(jsonBlock("Failed to load result: " + err.message));
    }
  }

  async function renderRunDetail(entry, run) {
    clear(detailEl);
    const provenance = run.provenance || {};
    const table = document.createElement("table");
    table.className = "meta-table";
    addRow(table, "Run ID", run.id);
    addRow(table, "Format", run.format);
    addRow(table, "Trial", run.trial && run.trial.name);
    addRow(table, "Verdict", badge(run.verdict));
    addRow(table, "Started At", run.started_at);
    addRow(table, "Completed At", provenance.completed_at);
    addRow(table, "Verifier Version", provenance.verifier_version);
    addRow(table, "Commit", provenance.commit);
    detailEl.appendChild(table);

    detailEl.appendChild(heading("Evaluators"));
    for (const evaluator of run.evaluators || []) {
      const section = document.createElement("section");
      const title = document.createElement("h4");
      title.textContent = evaluator.id + " " + (evaluator.version || "");
      title.appendChild(document.createTextNode(" "));
      title.appendChild(badge(evaluator.verdict));
      section.appendChild(title);
      detailEl.appendChild(section);
      for (const id of evaluator.artifacts || []) {
        const artifact = files.artifactById(run, id);
        if (artifact && artifact.role === "evaluator-result") {
          await renderEvaluatorResult(entry, artifact, section);
        }
      }
    }

    detailEl.appendChild(heading("Files"));
    const list = document.createElement("table");
    list.className = "meta-table";
    for (const artifact of files.findArtifacts(run)) {
      const scope = [artifact.evaluator, artifact.trial].filter(Boolean).join(" / ");
      addRow(list, artifact.role + (scope ? " (" + scope + ")" : ""), artifactLink(entry, artifact));
    }
    detailEl.appendChild(list);
  }

  async function loadRun(entry, button) {
    for (const btn of listEl.querySelectorAll(".run-button")) {
      btn.removeAttribute("aria-current");
    }
    button.setAttribute("aria-current", "true");
    const entryProblem = files.entryProblem(entry);
    if (entryProblem) {
      detailEl.textContent = "Cannot show run: " + entryProblem;
      return;
    }
    detailEl.textContent = "Loading " + entry.manifest + "…";
    try {
      const response = await fetch(files.manifestUrl(entry), { cache: "no-store" });
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      const run = await response.json();
      const problem = files.formatProblem(await loadSchema(), run);
      if (problem) {
        throw new Error(problem);
      }
      await renderRunDetail(entry, run);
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
      const runs = files.listEntries(index);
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
