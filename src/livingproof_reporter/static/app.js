/* Built from viewer/src/app.ts. Edit that file, then run task viewer:build. */
(function() {
	// src/cards.ts
	function textOrNull(value) {
		return typeof value === "string" && value !== "" ? value : null;
	}
	function iconSvg(value) {
		if (typeof value !== "string") return null;
		const svg = value.trim();
		if (!/^<svg(\s|>)/i.test(svg) || !/<\/svg>$/i.test(svg)) return null;
		if (/<script\b|<\/script|on[a-z]+\s*=|javascript:/i.test(svg)) return null;
		return svg;
	}
	function objectRecord(value) {
		if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
		return value;
	}
	var FACT_STATES = /* @__PURE__ */ new Set([
		"failed",
		"passed",
		"not_checked",
		"setting"
	]);
	function storedFacts(descriptor) {
		const raw = descriptor && Array.isArray(descriptor.facts) ? descriptor.facts : [];
		const facts = [];
		for (const item of raw) {
			const fact = objectRecord(item);
			const state = fact ? textOrNull(fact.state) : null;
			const label = fact ? textOrNull(fact.label) : null;
			const detail = fact ? textOrNull(fact.detail) : null;
			if (fact === null || state === null || label === null || detail === null || !FACT_STATES.has(state)) continue;
			facts.push({
				state,
				label,
				detail,
				usesDefault: state === "setting" && fact.default === true
			});
		}
		return facts;
	}
	function factsInStates(facts, states) {
		const grouped = [];
		for (const state of states) for (const fact of facts) if (fact.state === state) grouped.push(fact);
		return grouped;
	}
	function evaluatorCard(evaluator, result) {
		const record = objectRecord(evaluator) || {};
		const stored = objectRecord(result);
		const descriptor = stored ? objectRecord(stored.descriptor) : null;
		const scenario = stored ? objectRecord(stored.scenario) : null;
		const id = typeof record.id === "string" ? record.id : "";
		const findings = [];
		const rawFindings = descriptor && Array.isArray(descriptor.findings) ? descriptor.findings : [];
		for (const item of rawFindings) {
			const finding = objectRecord(item);
			const text = finding ? textOrNull(finding.text) : null;
			if (finding === null || text === null) continue;
			findings.push({
				text,
				severity: textOrNull(finding.severity)
			});
		}
		const title = descriptor && textOrNull(descriptor.title) || id || "Evaluator";
		const facts = storedFacts(descriptor);
		return {
			id,
			version: textOrNull(record.version),
			verdict: textOrNull(record.verdict),
			title,
			purpose: descriptor ? textOrNull(descriptor.purpose) : null,
			iconSvg: descriptor ? iconSvg(descriptor.icon) : null,
			findings,
			checks: factsInStates(facts, ["failed", "passed"]),
			notChecked: factsInStates(facts, ["not_checked"]),
			settings: factsInStates(facts, ["setting"]),
			scenarioVerdict: scenario ? textOrNull(scenario.verdict) : null,
			scenarioSummary: scenario ? textOrNull(scenario.summary) : null
		};
	}
	// src/app.ts
	var statusEl = document.getElementById("runs-status");
	var listEl = document.getElementById("runs-list");
	var detailEl = document.getElementById("run-detail");
	function clear(node) {
		while (node.firstChild) node.removeChild(node.firstChild);
	}
	function badge(verdict) {
		const span = document.createElement("span");
		span.className = "badge badge-" + (verdict !== null && verdict !== void 0 && [
			"PASS",
			"FAIL",
			"INCONCLUSIVE"
		].includes(verdict) ? verdict : "INCONCLUSIVE");
		span.textContent = verdict || "UNKNOWN";
		return span;
	}
	function addRow(table, label, value) {
		const tr = document.createElement("tr");
		const th = document.createElement("th");
		th.textContent = label;
		const td = document.createElement("td");
		if (value instanceof Node) td.appendChild(value);
		else td.textContent = value == null ? "—" : String(value);
		tr.appendChild(th);
		tr.appendChild(td);
		table.appendChild(tr);
	}
	var files = window.LivingProofRun;
	var schemaPromise = null;
	function loadSchema() {
		if (schemaPromise === null) schemaPromise = fetch("run.schema.json", { cache: "no-store" }).then(function(response) {
			if (!response.ok) throw new Error("HTTP " + response.status);
			return response.json();
		});
		return schemaPromise;
	}
	function heading(text) {
		const h = document.createElement("h3");
		h.textContent = text;
		return h;
	}
	function artifactLink(entry, artifact) {
		const a = document.createElement("a");
		a.href = files.artifactUrl(entry, artifact);
		a.textContent = artifact.path;
		return a;
	}
	function verdictBanner(run) {
		const banner = document.createElement("div");
		const verdict = run && run.verdict;
		banner.className = "verdict-banner" + ([
			"PASS",
			"FAIL",
			"INCONCLUSIVE"
		].includes(verdict) ? " verdict-" + verdict : "");
		const label = document.createElement("p");
		label.className = "verdict-label";
		label.textContent = "Run verdict";
		banner.appendChild(label);
		banner.appendChild(badge(verdict));
		const trial = run && run.trial && run.trial.name;
		if (trial) {
			const name = document.createElement("p");
			name.className = "verdict-trial";
			name.textContent = trial;
			banner.appendChild(name);
		}
		return banner;
	}
	function addText(parent, className, text) {
		const node = document.createElement("p");
		node.className = className;
		node.textContent = text;
		parent.appendChild(node);
	}
	function factStateLabel(state) {
		if (state === "failed") return "Failed";
		if (state === "passed") return "Passed";
		if (state === "not_checked") return "Not checked";
		if (state === "setting") return "Setting";
		return state;
	}
	function renderFactGroup(heading, rows, article) {
		if (rows.length === 0) return;
		const section = document.createElement("section");
		section.className = "evaluator-facts";
		const groupHeading = document.createElement("h5");
		groupHeading.textContent = heading;
		section.appendChild(groupHeading);
		const list = document.createElement("ul");
		list.className = "fact-list";
		for (const fact of rows) {
			const item = document.createElement("li");
			item.className = "fact-row fact-" + fact.state;
			const state = document.createElement("span");
			state.className = "fact-state";
			state.textContent = factStateLabel(fact.state);
			const body = document.createElement("div");
			body.className = "fact-body";
			const label = document.createElement("p");
			label.className = "fact-label";
			label.textContent = fact.label;
			if (fact.usesDefault) {
				const marker = document.createElement("span");
				marker.className = "fact-default";
				marker.textContent = "Default";
				label.appendChild(document.createTextNode(" "));
				label.appendChild(marker);
			}
			const detail = document.createElement("p");
			detail.className = "fact-detail";
			detail.textContent = fact.detail;
			body.appendChild(label);
			body.appendChild(detail);
			item.appendChild(state);
			item.appendChild(body);
			list.appendChild(item);
		}
		section.appendChild(list);
		article.appendChild(section);
	}
	function renderCard(card, container) {
		const article = document.createElement("article");
		article.className = "evaluator-card";
		const head = document.createElement("header");
		head.className = "evaluator-card-head";
		if (card.iconSvg) {
			const icon = document.createElement("img");
			icon.className = "evaluator-icon";
			icon.alt = "";
			icon.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(card.iconSvg);
			head.appendChild(icon);
		}
		const titles = document.createElement("div");
		titles.className = "evaluator-titles";
		const title = document.createElement("h4");
		title.textContent = card.title;
		titles.appendChild(title);
		const identity = [card.id, card.version].filter(function(part) {
			return part !== null && part !== "";
		});
		if (identity.length > 0) addText(titles, "evaluator-id", identity.join(" · "));
		head.appendChild(titles);
		head.appendChild(badge(card.verdict));
		article.appendChild(head);
		if (card.purpose) addText(article, "evaluator-purpose", card.purpose);
		renderFactGroup("Checks", card.checks, article);
		renderFactGroup("Not checked", card.notChecked, article);
		renderFactGroup("Settings used", card.settings, article);
		if (card.findings.length > 0) {
			const findings = document.createElement("section");
			findings.className = "evaluator-findings";
			const findingsHeading = document.createElement("h5");
			findingsHeading.textContent = "Findings";
			findings.appendChild(findingsHeading);
			const list = document.createElement("ul");
			for (const finding of card.findings) {
				const item = document.createElement("li");
				if (finding.severity) {
					const severity = document.createElement("span");
					severity.className = "finding-severity";
					severity.textContent = finding.severity;
					item.appendChild(severity);
					item.appendChild(document.createTextNode(" "));
				}
				const text = document.createElement("span");
				text.className = "finding-text";
				text.textContent = finding.text;
				item.appendChild(text);
				list.appendChild(item);
			}
			findings.appendChild(list);
			article.appendChild(findings);
		}
		if (card.scenarioVerdict || card.scenarioSummary) {
			const scenario = document.createElement("section");
			scenario.className = "evaluator-scenario";
			const scenarioHeading = document.createElement("h5");
			scenarioHeading.textContent = "Scenario";
			scenario.appendChild(scenarioHeading);
			if (card.scenarioVerdict) scenario.appendChild(badge(card.scenarioVerdict));
			if (card.scenarioSummary) addText(scenario, "scenario-summary", card.scenarioSummary);
			article.appendChild(scenario);
		}
		container.appendChild(article);
	}
	async function renderEvaluatorResult(entry, artifact, evaluator, container) {
		let result = null;
		let problem = null;
		try {
			const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store" });
			if (!response.ok) throw new Error("HTTP " + response.status);
			result = await response.json();
		} catch (err) {
			problem = err.message;
		}
		renderCard(evaluatorCard(evaluator, result), container);
		if (problem) addText(container, "evaluator-error", "Could not load the evaluator result: " + problem);
	}
	async function renderRunDetail(entry, run) {
		clear(detailEl);
		detailEl.appendChild(verdictBanner(run));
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
			section.className = "evaluator";
			detailEl.appendChild(section);
			let showed = false;
			for (const id of evaluator.artifacts || []) {
				const artifact = files.artifactById(run, id);
				if (artifact && artifact.role === "evaluator-result") {
					showed = true;
					await renderEvaluatorResult(entry, artifact, evaluator, section);
				}
			}
			if (!showed) renderCard(evaluatorCard(evaluator, null), section);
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
		for (const btn of listEl.querySelectorAll(".run-button")) btn.removeAttribute("aria-current");
		button.setAttribute("aria-current", "true");
		const entryProblem = files.entryProblem(entry);
		if (entryProblem) {
			detailEl.textContent = "Cannot show run: " + entryProblem;
			return;
		}
		detailEl.textContent = "Loading " + entry.manifest + "…";
		try {
			const response = await fetch(files.manifestUrl(entry), { cache: "no-store" });
			if (!response.ok) throw new Error("HTTP " + response.status);
			const run = await response.json();
			const problem = files.formatProblem(await loadSchema(), run);
			if (problem) throw new Error(problem);
			await renderRunDetail(entry, run);
		} catch (err) {
			detailEl.textContent = "Failed to load run: " + err.message;
		}
	}
	async function init() {
		try {
			const response = await fetch("index.json", { cache: "no-store" });
			if (!response.ok) throw new Error("HTTP " + response.status);
			const index = await response.json();
			const runs = files.listEntries(index);
			if (runs.length === 0) {
				statusEl.textContent = "No runs listed in index.json.";
				return;
			}
			statusEl.textContent = "";
			runs.forEach(function(entry, idx) {
				const li = document.createElement("li");
				const button = document.createElement("button");
				button.type = "button";
				button.className = "run-button";
				const label = document.createElement("span");
				label.textContent = (entry.trial || entry.id) + " (" + entry.id + ")";
				button.appendChild(label);
				button.appendChild(badge(entry.verdict));
				button.addEventListener("click", function() {
					loadRun(entry, button);
				});
				li.appendChild(button);
				listEl.appendChild(li);
				if (idx === 0) loadRun(entry, button);
			});
		} catch (err) {
			statusEl.textContent = "Cannot load index.json: " + err.message;
		}
	}
	init();
})();
