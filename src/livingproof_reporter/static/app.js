/* Built from viewer/src/app.ts. Edit that file, then run task viewer:build. */
(function() {
	// src/cards.ts
	function textOrNull$2(value) {
		return typeof value === "string" && value !== "" ? value : null;
	}
	function iconSvg(value) {
		if (typeof value !== "string") return null;
		const svg = value.trim();
		if (!/^<svg(\s|>)/i.test(svg) || !/<\/svg>$/i.test(svg)) return null;
		if (/<script\b|<\/script|on[a-z]+\s*=|javascript:/i.test(svg)) return null;
		return svg;
	}
	function objectRecord$5(value) {
		if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
		return value;
	}
	var FACT_STATES = /* @__PURE__ */ new Set([
		"failed",
		"passed",
		"not_checked",
		"setting"
	]);
	var TIER_LABELS = {
		verdict: "Verdict",
		health_finding: "Health finding",
		test_system_status: "Test-system status",
		review: "Review",
		observation: "Observation"
	};
	function gradedAt(result) {
		const timestamps = result ? objectRecord$5(result.timestamps) : null;
		return timestamps ? textOrNull$2(timestamps.completed_at) : null;
	}
	function originLine(result) {
		const storedEvaluator = result ? objectRecord$5(result.evaluator) : null;
		const descriptor = result ? objectRecord$5(result.descriptor) : null;
		const publisher = storedEvaluator ? textOrNull$2(storedEvaluator.publisher) : null;
		const source = descriptor ? textOrNull$2(descriptor.source) : null;
		const tier = descriptor ? textOrNull$2(descriptor.tier) : null;
		const graded = gradedAt(result);
		const parts = [];
		if (publisher !== null) {
			parts.push("Published by " + publisher);
			if (source !== null && source !== publisher) parts.push("Source " + source);
		} else if (source !== null) parts.push("Published by " + source);
		if (tier !== null) parts.push("Tier " + (TIER_LABELS[tier] || tier));
		if (graded !== null) parts.push("Graded " + graded);
		return parts.length === 0 ? null : parts.join(" · ");
	}
	function storedFacts(descriptor) {
		const raw = descriptor && Array.isArray(descriptor.facts) ? descriptor.facts : [];
		const facts = [];
		for (const item of raw) {
			const fact = objectRecord$5(item);
			const state = fact ? textOrNull$2(fact.state) : null;
			const label = fact ? textOrNull$2(fact.label) : null;
			const detail = fact ? textOrNull$2(fact.detail) : null;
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
	function storedInputs(result) {
		const raw = result && Array.isArray(result.inputs) ? result.inputs : [];
		const inputs = [];
		for (const item of raw) {
			const input = objectRecord$5(item);
			const uri = input ? textOrNull$2(input.uri) : null;
			if (input === null || uri === null) continue;
			inputs.push({
				role: textOrNull$2(input.role),
				uri,
				sha256: textOrNull$2(input.sha256)
			});
		}
		return inputs;
	}
	function evaluatorCard(evaluator, result) {
		const record = objectRecord$5(evaluator) || {};
		const stored = objectRecord$5(result);
		const descriptor = stored ? objectRecord$5(stored.descriptor) : null;
		const id = typeof record.id === "string" ? record.id : "";
		const findings = [];
		const rawFindings = descriptor && Array.isArray(descriptor.findings) ? descriptor.findings : [];
		for (const item of rawFindings) {
			const finding = objectRecord$5(item);
			const text = finding ? textOrNull$2(finding.text) : null;
			if (finding === null || text === null) continue;
			findings.push({
				text,
				severity: textOrNull$2(finding.severity)
			});
		}
		const title = descriptor && textOrNull$2(descriptor.title) || textOrNull$2(record.title) || id || "Evaluator";
		const facts = storedFacts(descriptor);
		const line = descriptor && textOrNull$2(descriptor.success_copy) || (findings.length > 0 ? findings[0].text : null) || descriptor && textOrNull$2(descriptor.details_copy) || null;
		return {
			id,
			version: textOrNull$2(record.version),
			verdict: textOrNull$2(record.verdict),
			title,
			purpose: descriptor ? textOrNull$2(descriptor.purpose) : null,
			iconSvg: descriptor ? iconSvg(descriptor.icon) : null,
			findings,
			checks: factsInStates(facts, ["failed", "passed"]),
			notChecked: factsInStates(facts, ["not_checked"]),
			settings: factsInStates(facts, ["setting"]),
			line,
			inputs: storedInputs(stored),
			origin: originLine(stored)
		};
	}
	// src/icon.ts
	var BLOCKED_ELEMENT = /<\s*(?:script|style|foreignobject|iframe|embed|object|image|use|link|animate|animatetransform|set|mpath|feimage)\b/i;
	function decodeEntities(value) {
		let decoded = "";
		for (let index = 0; index < value.length; index += 1) {
			if (value[index] !== "&") {
				decoded += value[index];
				continue;
			}
			const end = value.indexOf(";", index + 1);
			if (end === -1 || end - index > 12) {
				decoded += value[index];
				continue;
			}
			const token = value.slice(index + 1, end);
			let code = null;
			if (/^#x[0-9a-f]+$/i.test(token)) code = Number.parseInt(token.slice(2), 16);
			else if (/^#\d+$/.test(token)) code = Number.parseInt(token.slice(1), 10);
			else if (/^amp$/i.test(token)) {
				decoded += "&";
				index = end;
				continue;
			} else if (/^lt$/i.test(token)) {
				decoded += "<";
				index = end;
				continue;
			} else if (/^gt$/i.test(token)) {
				decoded += ">";
				index = end;
				continue;
			} else if (/^quot$/i.test(token)) {
				decoded += "\"";
				index = end;
				continue;
			} else if (/^apos$/i.test(token)) {
				decoded += "'";
				index = end;
				continue;
			}
			if (code === null) {
				decoded += value[index];
				continue;
			}
			if (!Number.isFinite(code) || code < 0 || code > 1114111) return null;
			try {
				decoded += String.fromCodePoint(code);
			} catch {
				return null;
			}
			index = end;
		}
		return decoded;
	}
	function localFragment(target) {
		const compact = target.replace(/\s+/g, "");
		let decoded = compact;
		try {
			decoded = decodeURIComponent(compact);
		} catch {
			return false;
		}
		return decoded.startsWith("#") && !/[:/\\]/.test(decoded.slice(1));
	}
	function attributesStayLocal(svg, name) {
		const pattern = new RegExp("(?:^|[\\s])" + name + "\\s*=\\s*", "gi");
		for (const match of svg.matchAll(pattern)) {
			const rest = svg.slice((match.index ?? 0) + match[0].length);
			const quote = rest[0];
			if (quote !== "'" && quote !== "\"") return false;
			const end = rest.indexOf(quote, 1);
			if (end === -1 || !localFragment(rest.slice(1, end))) return false;
		}
		return true;
	}
	function referencesStayLocal(svg) {
		let from = 0;
		const lower = svg.toLowerCase();
		while (from < svg.length) {
			const start = lower.indexOf("url(", from);
			if (start === -1) break;
			const open = svg.indexOf("(", start);
			const close = svg.indexOf(")", open + 1);
			if (open === -1 || close === -1) return false;
			let target = svg.slice(open + 1, close).trim();
			const quote = target[0];
			if ((quote === "'" || quote === "\"") && target.endsWith(quote)) target = target.slice(1, -1).trim();
			if (!localFragment(target)) return false;
			from = close + 1;
		}
		return attributesStayLocal(svg, "(?:xlink:)?href") && attributesStayLocal(svg, "src");
	}
	function safeMarkIcon(markup) {
		if (typeof markup !== "string") return null;
		const svg = markup.trim();
		if (!/^<svg(\s|>)/i.test(svg) || !/<\/svg>$/i.test(svg)) return null;
		const decoded = decodeEntities(svg);
		if (decoded === null) return null;
		if (BLOCKED_ELEMENT.test(decoded) || /(?:^|[\s/"'])style\s*=/i.test(decoded)) return null;
		if (/\son[a-z]+\s*=/i.test(decoded) || /javascript:/i.test(decoded)) return null;
		if (!referencesStayLocal(decoded)) return null;
		return svg;
	}
	var ROLE_EVALUATOR_OUTPUT = "evaluator-output";
	var ROLE_EVIDENCE_MANIFEST = "evidence-manifest";
	var ROLE_OBSERVATION = "observation";
	var ROLE_VIDEO = "video";
	var EXT_SCENARIO_DESCRIPTION = "x-scenario-description";
	var EXT_WORLD = "x-world";
	function hasRole(artifact, role) {
		return artifact !== null && typeof artifact === "object" && artifact.role === role;
	}
	// src/time.ts
	function storedTimeText(value) {
		if (typeof value !== "string" || value === "") return null;
		const formatted = formatInstant(value);
		if (formatted === null) return {
			text: value,
			datetime: null
		};
		return {
			text: formatted,
			datetime: value
		};
	}
	function originPieces(origin) {
		const graded = "Graded ";
		const splitAt = origin.lastIndexOf(" · Graded ");
		let before = "";
		let raw = null;
		if (splitAt >= 0) {
			before = origin.slice(0, splitAt + 3);
			raw = origin.slice(splitAt + 10);
		} else if (origin.startsWith(graded)) raw = origin.slice(7);
		if (raw === null) return [{
			kind: "text",
			text: origin
		}];
		const shown = storedTimeText(raw);
		const pieces = [];
		if (before !== "") pieces.push({
			kind: "text",
			text: before
		});
		if (shown !== null && shown.datetime !== null) pieces.push({
			kind: "time",
			prefix: graded,
			text: shown.text,
			datetime: shown.datetime
		});
		else pieces.push({
			kind: "text",
			text: graded + raw
		});
		return pieces;
	}
	function zoneName(date) {
		try {
			const zone = new Intl.DateTimeFormat(void 0, { timeZoneName: "short" }).formatToParts(date).find(function(part) {
				return part.type === "timeZoneName";
			});
			if (zone && zone.value) return zone.value;
		} catch {}
		const minutesEast = -date.getTimezoneOffset();
		if (minutesEast === 0) return "UTC";
		const sign = minutesEast >= 0 ? "+" : "-";
		const absolute = Math.abs(minutesEast);
		const hours = String(Math.floor(absolute / 60)).padStart(2, "0");
		const minutes = String(absolute % 60).padStart(2, "0");
		return minutes === "00" ? "UTC" + sign + hours : "UTC" + sign + hours + ":" + minutes;
	}
	function formatInstant(iso) {
		const ms = Date.parse(iso);
		if (!Number.isFinite(ms) || typeof Intl === "undefined" || !Intl.DateTimeFormat) return null;
		try {
			const date = new Date(ms);
			const formatter = new Intl.DateTimeFormat("en-GB", {
				day: "numeric",
				month: "short",
				year: "numeric",
				hour: "2-digit",
				minute: "2-digit",
				hourCycle: "h23"
			});
			const parts = {};
			for (const part of formatter.formatToParts(date)) parts[part.type] = part.value;
			if (!parts.day || !parts.month || !parts.year || !parts.hour || !parts.minute) return null;
			return parts.day + " " + parts.month + " " + parts.year + ", " + parts.hour + ":" + parts.minute + " " + zoneName(date);
		} catch {
			return null;
		}
	}
	function localParts(iso, options) {
		const ms = Date.parse(iso);
		if (!Number.isFinite(ms) || typeof Intl === "undefined" || !Intl.DateTimeFormat) return null;
		try {
			const parts = {};
			for (const part of new Intl.DateTimeFormat("en-GB", options).formatToParts(new Date(ms))) parts[part.type] = part.value;
			return parts;
		} catch {
			return null;
		}
	}
	function storedDayText(value) {
		if (typeof value !== "string" || value === "") return null;
		const parts = localParts(value, {
			day: "numeric",
			month: "short",
			year: "numeric"
		});
		if (parts === null || !parts.day || !parts.month || !parts.year) return null;
		return parts.day + " " + parts.month + " " + parts.year;
	}
	function storedClockText(value) {
		if (typeof value !== "string" || value === "") return null;
		const parts = localParts(value, {
			hour: "2-digit",
			minute: "2-digit",
			hourCycle: "h23"
		});
		if (parts === null || !parts.hour || !parts.minute) return null;
		return parts.hour + ":" + parts.minute + " " + zoneName(new Date(Date.parse(value)));
	}
	function storedDayShort(value, withYear) {
		const day = storedDayText(value);
		return day === null || withYear ? day : day.replace(/\s+\d{4}$/, "");
	}
	function storedClockPlain(value) {
		if (typeof value !== "string" || value === "") return null;
		const parts = localParts(value, {
			hour: "2-digit",
			minute: "2-digit",
			hourCycle: "h23"
		});
		if (parts === null || !parts.hour || !parts.minute) return null;
		return parts.hour + ":" + parts.minute;
	}
	// src/friendly.ts
	var PROPER = {
		mujoco: "MuJoCo",
		unitree: "Unitree"
	};
	function humanScenario(stem) {
		const words = stem.split("-").filter((word) => word !== "");
		if (words.length === 0) return stem;
		return words.map(function(word, index) {
			const lower = word.toLowerCase();
			if (PROPER[lower] !== void 0) return PROPER[lower];
			if (/^[a-z]{1,2}\d+$/i.test(word)) return word.toUpperCase();
			return index === 0 ? word.charAt(0).toUpperCase() + word.slice(1) : word;
		}).join(" ");
	}
	function repeatChipText(suffix) {
		if (suffix === null) return null;
		return "×" + suffix.replace(/^-/, "");
	}
	function scenarioLabel(name) {
		const match = /^(.*\S)(-\d+)$/.exec(name);
		if (match === null) return {
			words: humanScenario(name),
			chip: null
		};
		return {
			words: humanScenario(match[1]),
			chip: repeatChipText(match[2])
		};
	}
	function scenarioText(name) {
		const label = scenarioLabel(name);
		return label.chip === null ? label.words : label.words + " " + label.chip;
	}
	function runDates(runs) {
		const days = runs.map((run) => storedDayText(run.startedAt));
		const years = /* @__PURE__ */ new Set();
		for (const day of days) {
			const match = day === null ? null : /(\d{4})$/.exec(day);
			if (match !== null) years.add(match[1]);
		}
		const withYear = years.size > 1;
		const perDay = /* @__PURE__ */ new Map();
		for (const day of days) if (day !== null) perDay.set(day, (perDay.get(day) ?? 0) + 1);
		const out = /* @__PURE__ */ new Map();
		runs.forEach(function(run, index) {
			const day = days[index];
			if (day === null) {
				out.set(run.id, {
					short: "time not recorded",
					label: "Run (time not recorded)"
				});
				return;
			}
			let short = storedDayShort(run.startedAt, withYear);
			if ((perDay.get(day) ?? 0) > 1) {
				const clock = storedClockPlain(run.startedAt);
				if (clock !== null) short += ", " + clock;
			}
			out.set(run.id, {
				short,
				label: "Run on " + short
			});
		});
		return out;
	}
	function shortHex(value, n = 8) {
		return value.length <= n + 1 ? value : value.slice(0, n) + "…";
	}
	var ROLE_LABELS = {
		trial: "Trial setup",
		[ROLE_OBSERVATION]: "Robot observations",
		[ROLE_EVIDENCE_MANIFEST]: "Evidence index",
		[ROLE_VIDEO]: "Screencast",
		[EXT_SCENARIO_DESCRIPTION]: "Scenario description",
		[EXT_WORLD]: "World document"
	};
	function titleWords(text) {
		return text.split("-").filter((word) => word !== "").map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(" ");
	}
	function fileLabel(role, evaluator) {
		if (role === "evaluator-result") return evaluator === null ? "Evaluator result" : titleWords(evaluator) + " result";
		if (role !== null && ROLE_LABELS[role] !== void 0) return ROLE_LABELS[role];
		if (role === null || role === "") return "Saved file";
		const plain = role.replace(/[-_]+/g, " ");
		return plain.charAt(0).toUpperCase() + plain.slice(1);
	}
	function fileKind(mediaType, path) {
		if (mediaType === "application/json") return "JSON";
		if (mediaType === "application/x-mcap") return "MCAP";
		const dot = path.lastIndexOf(".");
		return dot < 0 ? null : path.slice(dot + 1).toUpperCase();
	}
	function relativeTime(iso, now) {
		const then = Date.parse(iso);
		if (Number.isNaN(then)) return null;
		const seconds = Math.round((now - then) / 1e3);
		if (seconds < 0) return null;
		if (seconds < 60) return "just now";
		const minutes = Math.round(seconds / 60);
		if (minutes < 60) return String(minutes) + " min ago";
		const hours = Math.round(minutes / 60);
		if (hours < 24) return hours === 1 ? "1 hour ago" : String(hours) + " hours ago";
		const days = Math.round(hours / 24);
		if (days === 1) return "yesterday";
		return days < 14 ? String(days) + " days ago" : null;
	}
	var PLAIN_WORDS = /* @__PURE__ */ new Set([
		"observation",
		"observations",
		"manifest",
		"result",
		"results",
		"trial",
		"file",
		"data"
	]);
	function stemWords(path) {
		const base = path.slice(path.lastIndexOf("/") + 1);
		const dot = base.lastIndexOf(".");
		return (dot > 0 ? base.slice(0, dot) : base).toLowerCase().split(/[-_.\s]+/).filter((word) => word !== "" && !PLAIN_WORDS.has(word));
	}
	function uniqueFileLabels(items) {
		const base = items.map((item) => fileLabel(item.role, item.evaluator));
		const out = [...base];
		const groups = /* @__PURE__ */ new Map();
		base.forEach((label, index) => groups.set(label, [...groups.get(label) ?? [], index]));
		for (const [label, indexes] of groups) {
			if (indexes.length < 2) continue;
			const words = indexes.map((index) => stemWords(items[index].path));
			const shared = words.reduce((common, list) => common.filter((word) => list.includes(word)));
			const tried = words.map((list) => list.filter((word) => !shared.includes(word)).join(" ")).map((word) => word === "" ? label : label + " (" + word + ")");
			const unique = new Set(tried).size === tried.length;
			indexes.forEach((index, at) => {
				out[index] = unique ? tried[at] : label + " " + String(at + 1);
			});
		}
		return out;
	}
	function numberRepeats(labels) {
		const counts = /* @__PURE__ */ new Map();
		for (const label of labels) counts.set(label, (counts.get(label) ?? 0) + 1);
		const seen = /* @__PURE__ */ new Map();
		return labels.map((label) => {
			if ((counts.get(label) ?? 0) < 2) return label;
			const at = (seen.get(label) ?? 0) + 1;
			seen.set(label, at);
			return label + " " + String(at);
		});
	}
	// src/evidence.ts
	function objectRecord$4(value) {
		if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
		return value;
	}
	function storedText$1(value) {
		return typeof value === "string" && value !== "" ? value : null;
	}
	function observationRows(artifacts) {
		if (!Array.isArray(artifacts)) return [];
		const rows = [];
		for (const item of artifacts) {
			const record = objectRecord$4(item);
			if (record === null || !hasRole(record, "observation")) continue;
			const path = storedText$1(record.path);
			if (path === null) continue;
			rows.push({
				path,
				mediaType: storedText$1(record.media_type),
				digest: storedText$1(record.sha256)
			});
		}
		return rows;
	}
	// src/description.ts
	function objectRecord$3(value) {
		if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
		return value;
	}
	function storedText(value) {
		return typeof value === "string" && value.trim() !== "" ? value : null;
	}
	function storedRef(value) {
		const record = objectRecord$3(value);
		if (record === null) return null;
		const id = storedText(record.id);
		const version = storedText(record.version);
		if (id === null && version === null) return null;
		return {
			id,
			version
		};
	}
	function docVersion(record) {
		return storedText(record.content_version) ?? storedText(record.version);
	}
	function sameWorld(a, b) {
		const aId = storedText(a.id);
		const bId = storedText(b.id);
		if (aId !== null && bId !== null && aId !== bId) return false;
		const aVersion = docVersion(a);
		const bVersion = docVersion(b);
		if (aVersion !== null && bVersion !== null && aVersion !== bVersion) return false;
		return true;
	}
	function extractCriteria(value) {
		if (!Array.isArray(value)) return [];
		const out = [];
		for (const item of value) {
			if (typeof item === "string") {
				if (item.trim() !== "") out.push(item);
				continue;
			}
			const record = objectRecord$3(item);
			if (record !== null) {
				const text = storedText(record.text);
				if (text !== null) out.push(text);
			}
		}
		return out;
	}
	function runDescription(run, scenarioDoc, worldDoc) {
		const runRecord = objectRecord$3(run);
		const scenarioRef = storedRef(runRecord?.scenario);
		const worldRef = storedRef(runRecord?.world);
		const scenarioRoot = objectRecord$3(scenarioDoc);
		const mission = objectRecord$3(scenarioRoot?.mission);
		const scenarioTitle = storedText(mission?.title) ?? storedText(scenarioRoot?.title);
		const scenarioDescription = storedText(mission?.description) ?? storedText(scenarioRoot?.description);
		const successCriteria = extractCriteria(mission?.success_criteria ?? scenarioRoot?.success_criteria);
		const runWorldRecord = objectRecord$3(runRecord?.world);
		const docWorld = objectRecord$3(scenarioRoot?.world);
		const fileWorld = objectRecord$3(worldDoc);
		const usableDocWorld = docWorld !== null && (runWorldRecord === null || sameWorld(docWorld, runWorldRecord)) ? docWorld : null;
		let worldTitle = null;
		let worldText = null;
		if (fileWorld !== null && usableDocWorld !== null && !sameWorld(usableDocWorld, fileWorld)) {
			worldTitle = storedText(fileWorld.title);
			worldText = storedText(fileWorld.description);
		} else {
			worldTitle = storedText(usableDocWorld?.title) ?? storedText(fileWorld?.title);
			worldText = storedText(usableDocWorld?.description) ?? storedText(fileWorld?.description);
		}
		const world = worldTitle !== null || worldText !== null ? {
			title: worldTitle,
			description: worldText,
			ref: worldRef
		} : null;
		if (scenarioTitle === null && scenarioDescription === null && successCriteria.length === 0 && scenarioRef === null && world === null) return null;
		return {
			scenarioTitle,
			scenarioDescription,
			successCriteria,
			scenarioRef,
			world
		};
	}
	// src/provenance.ts
	var SCALAR_FIELDS = [
		{
			key: "verifier_version",
			label: "Verifier Version",
			always: true
		},
		{
			key: "config_ref",
			label: "Config Ref",
			always: false
		},
		{
			key: "config_sha256",
			label: "Config Digest",
			always: false
		},
		{
			key: "commit",
			label: "Commit",
			always: true
		},
		{
			key: "completed_at",
			label: "Completed At",
			always: true
		},
		{
			key: "ci_run_url",
			label: "CI Run",
			always: false
		}
	];
	var SIMULATOR_FIELDS = [
		{
			key: "name",
			label: "Simulator"
		},
		{
			key: "distribution",
			label: "Simulator Distribution"
		},
		{
			key: "version",
			label: "Simulator Version"
		},
		{
			key: "entry_point",
			label: "Simulator Entry Point"
		}
	];
	function objectRecord$2(value) {
		if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
		return value;
	}
	function scalarText(value) {
		if (value === null) return null;
		if (typeof value === "string") return value;
	}
	function pushScalar(rows, record, field) {
		if (!(record !== null && Object.hasOwn(record, field.key))) {
			if (field.always) rows.push({
				label: field.label,
				value: null
			});
			return;
		}
		const text = scalarText(record[field.key]);
		if (text === void 0) return;
		rows.push({
			label: field.label,
			value: text
		});
	}
	function simulatorRows(value) {
		if (value === null) return [{
			label: "Simulator",
			value: null
		}];
		const record = objectRecord$2(value);
		if (record === null) return [];
		const rows = [];
		for (const field of SIMULATOR_FIELDS) {
			if (!Object.hasOwn(record, field.key)) continue;
			const text = scalarText(record[field.key]);
			if (text === void 0) continue;
			rows.push({
				label: field.label,
				value: text
			});
		}
		return rows;
	}
	function provenanceRows(provenance) {
		const record = objectRecord$2(provenance);
		const rows = [];
		for (const field of SCALAR_FIELDS) pushScalar(rows, record, field);
		if (record !== null && Object.hasOwn(record, "simulator")) rows.push(...simulatorRows(record.simulator));
		return rows;
	}
	// src/opening.ts
	function textOrNull$1(value) {
		return typeof value === "string" && value !== "" ? value : null;
	}
	function objectRecord$1(value) {
		if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
		return value;
	}
	function openingTitle(run) {
		const record = objectRecord$1(run);
		if (record === null) return "";
		const trial = objectRecord$1(record.trial);
		const name = trial ? textOrNull$1(trial.name) : null;
		if (name !== null) return name;
		return textOrNull$1(record.id) || "";
	}
	function openingTime(value) {
		const shown = storedTimeText(value);
		if (shown === null) return {
			missing: true,
			shown: null
		};
		return {
			missing: false,
			shown
		};
	}
	function countedFindings(results) {
		if (results.length === 0) return {
			findings: 0,
			loaded: false
		};
		let findings = 0;
		let loaded = true;
		for (const result of results) if (result.loaded) findings += result.findings;
		else loaded = false;
		return {
			findings,
			loaded
		};
	}
	// src/history.ts
	function text(value) {
		return typeof value === "string" && value !== "" ? value : null;
	}
	function entryTrialName(trial) {
		if (typeof trial === "string") return text(trial);
		if (trial !== null && typeof trial === "object") return text(trial.name);
		return null;
	}
	function evaluatorMarks(run) {
		const evaluators = run && typeof run === "object" ? run.evaluators : null;
		if (!Array.isArray(evaluators)) return [];
		const marks = [];
		for (const evaluator of evaluators) {
			if (evaluator === null || typeof evaluator !== "object") continue;
			const id = text(evaluator.id);
			if (id === null) continue;
			marks.push({
				id,
				verdict: text(evaluator.verdict)
			});
		}
		return marks;
	}
	function storedCompletedAt(run) {
		if (run === null || typeof run !== "object") return null;
		const provenance = run.provenance;
		if (provenance === null || typeof provenance !== "object") return null;
		return text(provenance.completed_at);
	}
	function historyRun(entry, run) {
		const stored = entry && typeof entry === "object" ? entry : {};
		return {
			id: text(stored.id) ?? "",
			trial: entryTrialName(stored.trial),
			verdict: text(stored.verdict),
			startedAt: text(stored.started_at) ?? text(stored.startedAt),
			completedAt: storedCompletedAt(run),
			marks: run === null ? null : evaluatorMarks(run)
		};
	}
	function newestFirst(runs) {
		return [...runs].sort(function(a, b) {
			const left = a.id.toLowerCase();
			const right = b.id.toLowerCase();
			if (left === right) return 0;
			return left < right ? 1 : -1;
		});
	}
	function trialNameParts(name) {
		const match = /^(.*\S)(-\d+)$/.exec(name);
		if (match === null) return {
			stem: name,
			suffix: null
		};
		return {
			stem: match[1],
			suffix: match[2]
		};
	}
	function trialNames(runs) {
		const byName = /* @__PURE__ */ new Map();
		for (const run of runs) {
			if (run.trial === null) continue;
			const list = byName.get(run.trial);
			if (list) list.push(run);
			else byName.set(run.trial, [run]);
		}
		return [...byName.keys()].sort().map(function(name) {
			const list = newestFirst(byName.get(name));
			return {
				name,
				count: list.length,
				latest: list[0]
			};
		});
	}
	function dayGroups(runs, dayOf) {
		const groups = [];
		for (const run of runs) {
			const day = dayOf(run.startedAt);
			const last = groups[groups.length - 1];
			if (last && last.day === day) last.runs.push(run);
			else groups.push({
				day,
				runs: [run]
			});
		}
		return groups;
	}
	function filterRuns(runs, query) {
		const wanted = query.trim().toLowerCase();
		if (wanted === "") return [...runs];
		return runs.filter(function(run) {
			return run.trial !== null && (run.trial.toLowerCase().includes(wanted) || scenarioText(run.trial).toLowerCase().includes(wanted)) || run.id.toLowerCase().includes(wanted);
		});
	}
	function markOrder(runs) {
		const order = [];
		for (const run of runs) for (const mark of run.marks || []) if (!order.includes(mark.id)) order.push(mark.id);
		return order;
	}
	function runCountText(count) {
		return count === 1 ? "1 run" : String(count) + " runs";
	}
	function historyCap(index) {
		if (index === null || typeof index !== "object") return null;
		const { limit, more_available: more } = index;
		if (more !== true || typeof limit !== "number" || !Number.isInteger(limit) || limit < 1) return null;
		return limit;
	}
	function historyCountText(count, cap) {
		if (cap === null) return runCountText(count);
		return (count === 1 ? "Latest run" : "Latest " + String(count) + " runs") + ", more available";
	}
	function runHref(id) {
		return "#run=" + encodeURIComponent(id);
	}
	function compareHref(name) {
		return "#compare=" + encodeURIComponent(name);
	}
	function parseRoute(hash) {
		const raw = hash.startsWith("#") ? hash.slice(1) : hash;
		const at = raw.indexOf("=");
		if (at > 0) {
			const key = raw.slice(0, at);
			let value = "";
			try {
				value = decodeURIComponent(raw.slice(at + 1));
			} catch {
				return { view: "history" };
			}
			if (value !== "" && key === "run") return {
				view: "run",
				id: value
			};
			if (value !== "" && key === "compare") return {
				view: "compare",
				trial: value
			};
		}
		return { view: "history" };
	}
	// src/compare.ts
	function trialSeconds(startedAt, completedAt) {
		if (startedAt === null || completedAt === null) return null;
		const start = Date.parse(startedAt);
		const end = Date.parse(completedAt);
		if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return null;
		return Math.round((end - start) / 1e3);
	}
	function compareRow(run, findings) {
		return {
			id: run.id,
			trial: run.trial,
			verdict: run.verdict,
			startedAt: run.startedAt,
			marks: run.marks,
			trialSeconds: trialSeconds(run.startedAt, run.completedAt),
			findings
		};
	}
	function median(values) {
		if (values.length === 0) return null;
		const sorted = [...values].sort((a, b) => a - b);
		const middle = Math.floor(sorted.length / 2);
		const value = sorted.length % 2 === 1 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
		return Math.round(value);
	}
	function compareSummary(rows, dayOf) {
		const ordered = newestFirst(rows);
		const passed = ordered.filter((row) => row.verdict === "PASS").length;
		const times = ordered.map((row) => row.trialSeconds).filter((value) => value !== null);
		const read = ordered.filter((row) => row.findings !== null);
		const days = ordered.map((row) => dayOf(row.startedAt)).filter((day) => day !== null);
		return {
			runs: ordered.length,
			passed,
			passPercent: ordered.length === 0 ? null : Math.round(passed / ordered.length * 100),
			timed: times.length,
			medianSeconds: median(times),
			minSeconds: times.length === 0 ? null : Math.min(...times),
			maxSeconds: times.length === 0 ? null : Math.max(...times),
			latest: ordered.length === 0 ? null : ordered[0],
			findings: read.reduce((sum, row) => sum + row.findings, 0),
			findingsRuns: read.length,
			runsWithFindings: read.filter((row) => row.findings > 0).length,
			firstDay: days.length === 0 ? null : days[days.length - 1],
			lastDay: days.length === 0 ? null : days[0]
		};
	}
	function durationText(seconds) {
		if (seconds === null || !Number.isFinite(seconds) || seconds < 0) return null;
		const whole = Math.round(seconds);
		const hours = Math.floor(whole / 3600);
		const minutes = Math.floor(whole % 3600 / 60);
		const rest = whole % 60;
		const parts = [];
		if (hours > 0) parts.push(String(hours) + " h");
		if (hours > 0 || minutes > 0) parts.push(String(minutes) + " min");
		parts.push(String(rest) + " s");
		return parts.join(" ");
	}
	function repeatVariants(name, names) {
		const own = trialNameParts(name);
		return names.filter((other) => other !== name).filter((other) => {
			const parts = trialNameParts(other);
			return parts.suffix !== null && parts.stem === own.stem;
		}).sort();
	}
	var VERDICT_ORDER = {
		FAIL: 0,
		INCONCLUSIVE: 1,
		PASS: 2,
		NONE: 3
	};
	function verdictRank(verdict) {
		return verdict != null && verdict in VERDICT_ORDER ? VERDICT_ORDER[verdict] : -1;
	}
	function sortRows(rows, key, direction) {
		const base = newestFirst(rows);
		const value = (row) => {
			if (key === "run") return row.id.toLowerCase();
			if (key === "started") {
				const ms = row.startedAt === null ? NaN : Date.parse(row.startedAt);
				return Number.isFinite(ms) ? ms : null;
			}
			if (key === "trial-time") return row.trialSeconds;
			if (key === "findings") return row.findings;
			const id = key.slice(10);
			const mark = (row.marks || []).find((item) => item.id === id);
			return mark ? verdictRank(mark.verdict) : null;
		};
		const sign = direction === "ascending" ? 1 : -1;
		return base.map((row, index) => ({
			row,
			index,
			value: value(row)
		})).sort((a, b) => {
			if (a.value === null && b.value === null) return a.index - b.index;
			if (a.value === null) return 1;
			if (b.value === null) return -1;
			if (a.value === b.value) return a.index - b.index;
			return (a.value < b.value ? -1 : 1) * sign;
		}).map((item) => item.row);
	}
	function trendPoints(rows, measure) {
		return newestFirst(rows).reverse().map((row) => ({
			id: row.id,
			value: measure === "trial-time" ? row.trialSeconds : row.findings,
			failed: row.verdict === "FAIL"
		}));
	}
	// src/views.ts
	var VIEW_PROTOCOL = "livingproof-view/1";
	var VIEW_SANDBOX = "allow-scripts";
	var VIEW_TIMEOUT_MS = 5e3;
	var VIEW_MAX_HEIGHT = 4e3;
	var READ_LIMIT_BYTES = 5242880;
	var ID = /^[a-z0-9](?:[a-z0-9._-]{0,98}[a-z0-9])?$/;
	var THEME_TOKENS = [
		"bg",
		"surface",
		"text",
		"muted",
		"border",
		"link",
		"pass",
		"fail",
		"inconclusive"
	];
	function viewEntry(views, evaluatorId) {
		if (typeof evaluatorId !== "string" || !ID.test(evaluatorId)) return null;
		const listed = views !== null && typeof views === "object" ? views[evaluatorId] : null;
		if (listed === null || typeof listed !== "object") return null;
		return "evaluators/" + evaluatorId + "/view/index.html";
	}
	function viewFiles(artifacts, evaluatorId, inputs, urlOf) {
		const digests = new Set(inputs.map((input) => input.sha256).filter((sha) => sha !== null));
		const chosen = [];
		for (const artifact of artifacts) {
			if (artifact === null || typeof artifact !== "object" || typeof artifact.path !== "string") continue;
			const own = artifact.producer === evaluatorId;
			const read = typeof artifact.sha256 === "string" && digests.has(artifact.sha256);
			if (!own && !read) continue;
			chosen.push({
				path: artifact.path,
				url: urlOf(artifact),
				role: typeof artifact.role === "string" ? artifact.role : null,
				mediaType: typeof artifact.media_type === "string" ? artifact.media_type : null,
				sha256: typeof artifact.sha256 === "string" ? artifact.sha256 : null,
				title: typeof artifact.title === "string" ? artifact.title : null,
				description: typeof artifact.description === "string" ? artifact.description : null
			});
		}
		return chosen;
	}
	function clampHeight(value) {
		if (typeof value !== "number" || !Number.isFinite(value)) return null;
		return Math.min(VIEW_MAX_HEIGHT, Math.max(80, Math.ceil(value)));
	}
	function viewMessage(data) {
		if (data === null || typeof data !== "object" || Array.isArray(data)) return null;
		const message = data;
		return message.protocol === "livingproof-view/1" && typeof message.type === "string" ? message : null;
	}
	function openableUrl(raw, page) {
		if (typeof raw !== "string" || raw.length > 2048) return null;
		let url;
		try {
			url = new URL(raw);
		} catch {
			return null;
		}
		if (url.username !== "" || url.password !== "") return null;
		const local = url.hostname === "localhost" || url.hostname === "127.0.0.1" || url.hostname === "[::1]";
		if (url.protocol !== "https:" && !(url.protocol === "http:" && local)) return null;
		if (url.origin === page.origin && (url.pathname !== page.pathname || url.search !== page.search)) return null;
		return url.href;
	}
	function currentTheme() {
		const style = getComputedStyle(document.documentElement);
		const tokens = {};
		for (const name of THEME_TOKENS) {
			const value = style.getPropertyValue("--" + name).trim();
			if (value !== "") tokens[name] = value;
		}
		tokens.font = getComputedStyle(document.body).fontFamily;
		const chosen = document.querySelector("input[name=\"theme\"]:checked");
		const choice = chosen ? chosen.value : "system";
		return {
			scheme: choice === "dark" || choice !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light",
			tokens
		};
	}
	function pageUrl(href = window.location.href) {
		let url;
		try {
			url = new URL(href);
		} catch {
			return null;
		}
		if (url.protocol !== "http:" && url.protocol !== "https:") return null;
		url.username = "";
		url.password = "";
		return url.href;
	}
	var liveFrames = /* @__PURE__ */ new Set();
	var themeWatched = false;
	function watchTheme() {
		if (themeWatched) return;
		themeWatched = true;
		const post = function() {
			const theme = currentTheme();
			for (const frame of liveFrames) {
				if (!frame.isConnected) {
					liveFrames.delete(frame);
					continue;
				}
				frame.contentWindow?.postMessage({
					protocol: VIEW_PROTOCOL,
					type: "theme",
					theme
				}, "*");
			}
		};
		document.addEventListener("change", function(event) {
			if (event.target?.name === "theme") post();
		});
		window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", post);
		window.addEventListener("hashchange", function() {
			const url = pageUrl();
			for (const frame of liveFrames) {
				if (!frame.isConnected) {
					liveFrames.delete(frame);
					continue;
				}
				const message = {
					protocol: VIEW_PROTOCOL,
					type: "page"
				};
				if (url !== null) message.page_url = url;
				frame.contentWindow?.postMessage(message, "*");
			}
		});
	}
	function mountView(options) {
		const { body, fields } = options;
		const frame = document.createElement("iframe");
		frame.className = "eval-view";
		frame.setAttribute("sandbox", VIEW_SANDBOX);
		frame.setAttribute("referrerpolicy", "no-referrer");
		frame.title = options.title;
		frame.src = options.src;
		body.dataset.view = "loading";
		body.insertBefore(frame, fields);
		watchTheme();
		const send = function(message) {
			frame.contentWindow?.postMessage({
				protocol: VIEW_PROTOCOL,
				...message
			}, "*");
		};
		const fallBack = function() {
			if (body.dataset.view === "fallback") return;
			window.clearTimeout(timer);
			window.removeEventListener("message", onMessage);
			liveFrames.delete(frame);
			frame.remove();
			body.querySelector(".eval-view-link")?.remove();
			fields.open = true;
			body.dataset.view = "fallback";
			const note = document.createElement("p");
			note.className = "eval-view-note";
			note.textContent = "The evaluator’s own view did not load, so its stored fields show here.";
			body.insertBefore(note, fields);
		};
		const openLink = function(raw) {
			const target = openableUrl(raw, window.location);
			if (target === null) return;
			const activation = navigator.userActivation;
			if (activation === void 0 || activation.isActive) {
				const opened = window.open(target, "_blank", "noopener,noreferrer");
				if (opened !== null) opened.opener = null;
				return;
			}
			body.querySelector(".eval-view-link")?.remove();
			const line = document.createElement("p");
			line.className = "eval-view-note eval-view-link";
			const link = document.createElement("a");
			link.href = target;
			link.target = "_blank";
			link.rel = "noopener noreferrer";
			link.textContent = "Open link to " + new URL(target).host;
			line.appendChild(link);
			frame.after(line);
		};
		const timer = window.setTimeout(fallBack, VIEW_TIMEOUT_MS);
		const onMessage = async function(event) {
			if (event.source !== frame.contentWindow) return;
			const message = viewMessage(event.data);
			if (message === null) return;
			if (message.type === "ready") {
				liveFrames.add(frame);
				const init = {
					type: "init",
					result: options.result,
					files: options.files,
					theme: currentTheme()
				};
				const url = pageUrl();
				if (url !== null) init.page_url = url;
				send(init);
			} else if (message.type === "rendered" || message.type === "resize") {
				const height = clampHeight(message.height);
				if (height !== null) frame.style.height = String(height) + "px";
				if (message.type === "rendered" && body.dataset.view === "loading") {
					window.clearTimeout(timer);
					body.dataset.view = "ready";
					fields.open = document.documentElement.dataset.printExpanded === "true";
				}
			} else if (message.type === "read") {
				const file = options.files.find((item) => item.path === message.path);
				if (file === void 0) {
					send({
						type: "file",
						id: message.id,
						path: message.path,
						ok: false,
						error: "Not a file this view may read."
					});
					return;
				}
				try {
					const response = await fetch(file.url, { cache: "no-store" });
					if (!response.ok) throw new Error("HTTP " + response.status);
					const text = await response.text();
					if (text.length > READ_LIMIT_BYTES) throw new Error("The file is larger than the view may read.");
					send({
						type: "file",
						id: message.id,
						path: file.path,
						ok: true,
						text
					});
				} catch (err) {
					send({
						type: "file",
						id: message.id,
						path: file.path,
						ok: false,
						error: err.message
					});
				}
			} else if (message.type === "open") openLink(message.url);
			else if (message.type === "error") fallBack();
		};
		window.addEventListener("message", onMessage);
	}
	// src/screencast.ts
	function trimmed(value) {
		return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
	}
	function screencast(artifacts) {
		for (const artifact of artifacts) {
			if (artifact === null || typeof artifact !== "object" || artifact.role !== "video") continue;
			if (typeof artifact.path !== "string" || artifact.path === "") continue;
			const mediaType = typeof artifact.media_type === "string" ? artifact.media_type : "";
			if (!mediaType.startsWith("video/")) continue;
			return {
				artifact,
				title: trimmed(artifact.title),
				description: trimmed(artifact.description),
				mediaType
			};
		}
		return null;
	}
	function similarView(rows, currentId) {
		const ordered = newestFirst(rows);
		const at = ordered.findIndex((row) => row.id.toLowerCase() === currentId.toLowerCase());
		if (at < 0 || ordered.length < 2) return null;
		const current = ordered[at];
		const later = ordered.slice(0, at);
		const earlier = ordered.slice(at + 1);
		const previous = earlier.length === 0 ? null : earlier[0];
		const times = earlier.map((row) => row.trialSeconds).filter((value) => value !== null);
		const delta = previous !== null && current.findings !== null && previous.findings !== null ? current.findings - previous.findings : null;
		let tiles = ordered.slice(0, 12);
		if (at >= 12) tiles = [...ordered.slice(0, 11), current];
		return {
			position: ordered.length - at,
			total: ordered.length,
			later: later.length === 0 ? null : {
				count: later.length,
				latest: later[0]
			},
			previous,
			findings: {
				now: current.findings,
				delta
			},
			duration: {
				nowSeconds: current.trialSeconds,
				earlierMedianSeconds: median(times),
				earlierTimed: times.length,
				earlierRuns: earlier.length
			},
			tiles,
			tilesHidden: ordered.length - tiles.length
		};
	}
	function closestEarlier(rows, currentId) {
		const ordered = newestFirst(rows);
		if (ordered.length === 0) return null;
		const before = ordered.find((row) => row.id.toLowerCase() < currentId.toLowerCase());
		return before === void 0 ? null : before;
	}
	function earlierTimeText(timed, runs, time) {
		const all = timed === runs;
		if (timed === 1) return all ? "the 1 earlier run’s time: " + time : "1 of the " + String(runs) + " earlier runs has a time: " + time;
		return "median of " + (all ? "the " + String(runs) : String(timed) + " of the " + String(runs)) + " earlier runs: " + time;
	}
	function deltaText(delta) {
		if (delta === 0) return "no change";
		return (delta > 0 ? "+" : "−") + String(Math.abs(delta));
	}
	// src/trials.ts
	function objectRecord(value) {
		if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
		return value;
	}
	function textOrNull(value) {
		return typeof value === "string" && value !== "" ? value : null;
	}
	function countOrNull(value) {
		if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) return null;
		return value;
	}
	function trialLabel(record) {
		const index = countOrNull(record.index);
		if (index !== null) return "trial " + index;
		return textOrNull(record.id);
	}
	function trialRow$1(item) {
		const record = objectRecord(item);
		if (record === null) return null;
		const trial = trialLabel(record);
		const status = textOrNull(record.verdict) ?? textOrNull(record.status);
		const evidence = textOrNull(record.path);
		const digest = textOrNull(record.sha256);
		if (trial === null && status === null && evidence === null && digest === null) return null;
		return {
			trial,
			status,
			evidence,
			digest
		};
	}
	function trialsSection(manifest) {
		const record = objectRecord(manifest);
		if (record === null) return null;
		const plan = objectRecord(record.plan);
		const planTrials = plan ? objectRecord(plan.trials) : null;
		const plannedCount = planTrials ? countOrNull(planTrials.count) : null;
		const trials = objectRecord(record.trials);
		const storedCount = trials ? countOrNull(trials.count) : null;
		const rawResults = trials && Array.isArray(trials.results) ? trials.results : null;
		if (plannedCount === null && rawResults === null) return null;
		const results = rawResults === null ? null : [];
		if (rawResults !== null && results !== null) for (const item of rawResults) {
			const row = trialRow$1(item);
			if (row !== null) results.push(row);
		}
		return {
			plannedCount,
			storedCount,
			results,
			resultEntryCount: rawResults === null ? null : rawResults.length
		};
	}
	function resultsNote(section) {
		if (section.results === null) return "This manifest does not store a trial results list.";
		const stored = section.resultEntryCount;
		if (stored === null) return null;
		if (stored === 0) return "No trial results were saved.";
		const shown = section.results.length;
		if (shown >= stored) return null;
		const omitted = stored - shown;
		if (shown === 0) {
			const noun = stored === 1 ? "trial result" : "trial results";
			return "The manifest stores " + stored + " " + noun + ", and none of them store a trial, a status, an evidence path, or a digest.";
		}
		const noun = omitted === 1 ? "trial result does" : "trial results do";
		return omitted + " " + noun + " not store a trial, a status, an evidence path, or a digest.";
	}
	function trialsSummary(section) {
		const rows = [];
		const note = resultsNote(section);
		const shown = section.results === null ? 0 : section.results.length;
		if (note !== null && shown === 0) rows.push({
			label: "Trial results",
			value: note
		});
		return rows;
	}
	function omittedResultsNote(section) {
		if (section.results === null || section.results.length === 0) return null;
		return resultsNote(section);
	}
	function runRelative(base, path) {
		if (path === "" || path.startsWith("/") || path.includes("\\")) return null;
		const parts = base === "" ? [] : base.split("/");
		for (const part of path.split("/")) {
			if (part === "" || part === ".") continue;
			if (part === "..") {
				if (parts.length === 0) return null;
				parts.pop();
			} else parts.push(part);
		}
		return parts.length === 0 ? null : parts.join("/");
	}
	function trialFilePath(manifestPath, trialPath, runFiles) {
		const slash = manifestPath.lastIndexOf("/");
		const candidates = [runRelative(slash < 0 ? "" : manifestPath.slice(0, slash), trialPath)];
		candidates.push(runRelative("", trialPath));
		for (const candidate of candidates) if (candidate !== null && runFiles.includes(candidate)) return candidate;
		return null;
	}
	function trialCard(manifest, manifestPath, runFiles) {
		const record = objectRecord(manifest);
		const trial = record ? objectRecord(record.trial) : null;
		if (trial === null) return null;
		const name = textOrNull(trial.name);
		const outcome = textOrNull(trial.outcome);
		const path = textOrNull(trial.path);
		const sha256 = textOrNull(trial.sha256);
		if (name === null && outcome === null && path === null && sha256 === null) return null;
		const parts = name === null ? null : trialNameParts(name);
		return {
			stem: parts === null ? null : parts.stem,
			suffix: parts === null ? null : parts.suffix,
			outcome,
			path,
			file: path === null ? null : trialFilePath(manifestPath, path, runFiles),
			sha256
		};
	}
	var RUN_DETAILS_HEADING = "Run details";
	var RUN_PAGE_ORDER = [
		"summary",
		"what-this-run-does",
		"run-details",
		"trials",
		"similar",
		"evidence",
		"files",
		"stored-report",
		"provenance"
	];
	function goToCardInPlace(event, card, heading) {
		event.preventDefault();
		if (card === null) return;
		card.scrollIntoView({ block: "start" });
		if (heading === null) return;
		if (!heading.hasAttribute("tabindex")) heading.setAttribute("tabindex", "-1");
		heading.focus({ preventScroll: true });
	}
	// src/app.ts
	var statusEl = document.getElementById("runs-status");
	var switchEl = document.getElementById("run-switch");
	var listEl = document.getElementById("runs-list");
	var detailEl = document.getElementById("run-detail");
	var reportEl = detailEl.parentElement;
	function clear(node) {
		if (switchEl.parentElement === node) reportEl.appendChild(switchEl);
		while (node.firstChild) node.removeChild(node.firstChild);
	}
	function badge(verdict) {
		const span = document.createElement("span");
		span.className = "badge badge-" + (verdict !== null && verdict !== void 0 && [
			"PASS",
			"FAIL",
			"INCONCLUSIVE",
			"NONE"
		].includes(verdict) ? verdict : "INCONCLUSIVE");
		span.textContent = verdict || "UNKNOWN";
		return span;
	}
	var TIME_LABELS = /* @__PURE__ */ new Set(["Started At", "Completed At"]);
	function appendStoredTime(parent, text, datetime) {
		if (datetime === null) {
			parent.appendChild(document.createTextNode(text));
			return;
		}
		const time = document.createElement("time");
		time.dateTime = datetime;
		time.title = datetime;
		time.textContent = text;
		parent.appendChild(time);
	}
	function addRow(table, label, value) {
		const tr = document.createElement("tr");
		const th = document.createElement("th");
		th.textContent = label;
		const td = document.createElement("td");
		const shown = value instanceof Node || !TIME_LABELS.has(label) ? null : storedTimeText(value);
		if (value instanceof Node) td.appendChild(value);
		else if (shown !== null) appendStoredTime(td, shown.text, shown.datetime);
		else td.textContent = value == null ? "—" : String(value);
		tr.appendChild(th);
		tr.appendChild(td);
		table.appendChild(tr);
	}
	var STORED_ID_LABELS = /* @__PURE__ */ new Set([
		"Run ID",
		"Config Digest",
		"Commit",
		"Digest"
	]);
	function storedId(value) {
		const span = document.createElement("span");
		span.className = "stored-id";
		span.textContent = value;
		return span;
	}
	function copyIcon() {
		const svg = document.createElementNS(SVG_NS, "svg");
		svg.setAttribute("viewBox", "0 0 16 16");
		svg.setAttribute("aria-hidden", "true");
		svg.setAttribute("focusable", "false");
		const front = document.createElementNS(SVG_NS, "rect");
		front.setAttribute("x", "5.5");
		front.setAttribute("y", "5.5");
		front.setAttribute("width", "8");
		front.setAttribute("height", "8");
		front.setAttribute("rx", "1.6");
		const back = document.createElementNS(SVG_NS, "path");
		back.setAttribute("d", "M10.5 3.5v-.4a1.6 1.6 0 0 0-1.6-1.6H3.6A1.6 1.6 0 0 0 2 3.1v5.3a1.6 1.6 0 0 0 1.6 1.6h.4");
		for (const part of [front, back]) {
			part.setAttribute("fill", "none");
			part.setAttribute("stroke", "currentColor");
			part.setAttribute("stroke-width", "1.5");
			svg.appendChild(part);
		}
		return svg;
	}
	function copyButton(value, what) {
		const button = document.createElement("button");
		button.type = "button";
		button.className = "copy-btn";
		button.setAttribute("aria-label", "Copy " + what);
		button.title = "Copy " + what;
		button.appendChild(copyIcon());
		button.addEventListener("click", async function() {
			try {
				await navigator.clipboard.writeText(value);
			} catch {
				const area = document.createElement("textarea");
				area.value = value;
				document.body.appendChild(area);
				area.select();
				document.execCommand("copy");
				document.body.removeChild(area);
			}
			button.classList.add("is-copied");
			button.title = "Copied";
			window.setTimeout(function() {
				button.classList.remove("is-copied");
				button.title = "Copy " + what;
			}, 1500);
		});
		return button;
	}
	function shortIdNode(value, what, n = 8) {
		const wrap = document.createElement("span");
		wrap.className = "short-id";
		const text = document.createElement("span");
		text.className = "stored-id";
		text.textContent = shortHex(value, n);
		text.title = value;
		wrap.appendChild(text);
		wrap.appendChild(copyButton(value, what));
		return wrap;
	}
	function displayValue(label, value) {
		if (typeof value === "string" && value !== "" && STORED_ID_LABELS.has(label)) return storedId(value);
		if (value == null || typeof value === "string") return value;
		return String(value);
	}
	function appendStoredId(parent, value) {
		if (typeof value === "string" && value !== "") {
			parent.appendChild(storedId(value));
			return;
		}
		parent.appendChild(document.createTextNode(String(value)));
	}
	function runButtonLabel(entry) {
		const label = document.createElement("span");
		const trial = entry.trial;
		const id = entry.id;
		if (typeof trial === "string" && trial !== "") label.appendChild(document.createTextNode(trial));
		else appendStoredId(label, trial || id);
		label.appendChild(document.createTextNode(" ("));
		appendStoredId(label, id);
		label.appendChild(document.createTextNode(")"));
		return label;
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
	function sectionCard(title) {
		const section = document.createElement("section");
		section.className = "card";
		const heading = document.createElement("h2");
		heading.textContent = title;
		section.appendChild(heading);
		return section;
	}
	function loadingSlot(text, className, card = true) {
		const slot = document.createElement("div");
		slot.className = (card ? "card " : "") + "loading-slot " + className;
		slot.setAttribute("aria-busy", "true");
		const inner = document.createElement("div");
		inner.className = "loading-inner";
		const spinner = document.createElement("span");
		spinner.className = "spinner";
		spinner.setAttribute("aria-hidden", "true");
		const note = document.createElement("p");
		note.className = "loading-note";
		note.setAttribute("role", "status");
		note.textContent = text;
		inner.appendChild(spinner);
		inner.appendChild(note);
		slot.appendChild(inner);
		return slot;
	}
	async function fillSlot(slot, load) {
		const nodes = await load();
		slot.replaceWith(...nodes);
	}
	function openFiles() {
		const card = document.getElementById("evidence");
		if (card instanceof HTMLDetailsElement) {
			card.open = true;
			return card;
		}
		return null;
	}
	function revealFiles() {
		const card = openFiles();
		if (card === null) return false;
		card.scrollIntoView({ block: "start" });
		const summary = card.querySelector("summary");
		if (summary !== null) summary.focus({ preventScroll: true });
		return true;
	}
	function showDetailMessage(text) {
		clear(detailEl);
		const note = document.createElement("p");
		note.className = "card card-note";
		note.textContent = text;
		detailEl.appendChild(note);
	}
	function artifactLink(entry, artifact) {
		const a = document.createElement("a");
		a.href = files.artifactUrl(entry, artifact);
		a.textContent = artifact.path;
		return a;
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
		const groupHeading = document.createElement("h4");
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
	var runLabelCache = /* @__PURE__ */ new WeakMap();
	function runFileLabels(run) {
		const known = run && typeof run === "object" ? runLabelCache.get(run) : void 0;
		if (known !== void 0) return known;
		const artifacts = files.findArtifacts(run);
		const labels = uniqueFileLabels(artifacts.map((artifact) => ({
			role: artifact.role || null,
			evaluator: files.artifactEvaluator(artifact),
			path: artifact.path
		})));
		const map = /* @__PURE__ */ new Map();
		artifacts.forEach((artifact, index) => map.set(artifact.path, labels[index]));
		if (run && typeof run === "object") runLabelCache.set(run, map);
		return map;
	}
	function artifactLabel(run, artifact) {
		return runFileLabels(run).get(artifact.path) ?? fileLabel(artifact.role || null, files.artifactEvaluator(artifact));
	}
	function runTrialName(run) {
		return run && run.trial && typeof run.trial.name === "string" && run.trial.name !== "" ? run.trial.name : null;
	}
	function renderEvaluatorEvidence(inputs, open, article, name = () => null) {
		if (inputs.length === 0) return;
		const section = document.createElement("section");
		section.className = "evaluator-evidence";
		const heading = document.createElement("h4");
		heading.textContent = "Evidence";
		section.appendChild(heading);
		const list = document.createElement("ul");
		list.className = "evidence-list";
		const labels = numberRepeats(inputs.map((input) => name(input) ?? fileLabel(input.role, null)));
		inputs.forEach(function(input, index) {
			const item = document.createElement("li");
			const link = open(input);
			const label = labels[index];
			const tip = input.sha256 === null ? input.uri : input.uri + "\nSHA-256 " + input.sha256;
			if (link !== null) {
				link.title = tip;
				link.textContent = label;
				item.appendChild(link);
			} else {
				const plain = document.createElement("span");
				plain.textContent = label;
				plain.title = tip;
				item.appendChild(plain);
			}
			const kind = fileKind(null, input.uri);
			if (kind !== null) {
				const chip = document.createElement("span");
				chip.className = "type-chip";
				chip.textContent = kind;
				item.appendChild(chip);
			}
			list.appendChild(item);
		});
		section.appendChild(list);
		article.appendChild(section);
	}
	function renderCard(card, container, open = () => null, name = () => null) {
		const article = document.createElement("article");
		article.className = "evaluator-card";
		const head = document.createElement("header");
		head.className = "evaluator-card-head";
		const titles = document.createElement("div");
		titles.className = "evaluator-titles";
		const title = document.createElement("h3");
		title.textContent = card.title;
		titles.appendChild(title);
		if (card.version !== null && card.version !== "") {
			const version = document.createElement("p");
			version.className = "evaluator-id";
			version.textContent = "Version " + card.version;
			if (card.id !== null && card.id !== "") version.title = card.id;
			titles.appendChild(version);
		}
		if (card.origin) {
			const origin = document.createElement("p");
			origin.className = "evaluator-origin";
			for (const piece of originPieces(card.origin)) {
				if (piece.kind === "text") {
					origin.appendChild(document.createTextNode(piece.text));
					continue;
				}
				origin.appendChild(document.createTextNode(piece.prefix));
				appendStoredTime(origin, piece.text, piece.datetime);
			}
			titles.appendChild(origin);
		}
		head.appendChild(titles);
		head.appendChild(badge(card.verdict));
		article.appendChild(head);
		if (card.line !== null && (card.findings.length === 0 || card.line !== card.findings[0].text)) addText(article, "es-summary", card.line);
		if (card.purpose) addText(article, "evaluator-purpose", card.purpose);
		renderFactGroup("Checks", card.checks, article);
		renderFactGroup("Not checked", card.notChecked, article);
		renderFactGroup("Settings used", card.settings, article);
		if (card.findings.length > 0) {
			const findings = document.createElement("section");
			findings.className = "evaluator-findings";
			const findingsHeading = document.createElement("h4");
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
		renderEvaluatorEvidence(card.inputs, open, article, name);
		container.appendChild(article);
	}
	var SVG_NS = "http://www.w3.org/2000/svg";
	function verdictPipClass(verdict) {
		if (verdict === "PASS" || verdict === "FAIL" || verdict === "INCONCLUSIVE" || verdict === "NONE") return "pip-" + verdict;
		return "pip-UNKNOWN";
	}
	function pipGlyph(verdict) {
		const svg = document.createElementNS(SVG_NS, "svg");
		svg.setAttribute("viewBox", "0 0 16 16");
		svg.setAttribute("aria-hidden", "true");
		svg.setAttribute("focusable", "false");
		const path = document.createElementNS(SVG_NS, "path");
		path.setAttribute("fill", "none");
		path.setAttribute("stroke", "currentColor");
		path.setAttribute("stroke-width", "2.2");
		path.setAttribute("stroke-linecap", "round");
		path.setAttribute("stroke-linejoin", "round");
		if (verdict === "PASS") path.setAttribute("d", "M3.2 8.2 6.1 11.1 12.8 4.4");
		else if (verdict === "FAIL") path.setAttribute("d", "M4.2 4.2 11.8 11.8 M11.8 4.2 4.2 11.8");
		else path.setAttribute("d", "M4 8h8");
		svg.appendChild(path);
		return svg;
	}
	function markLetter(title) {
		const trimmed = title.trim();
		return trimmed === "" ? "?" : trimmed.charAt(0).toLocaleUpperCase();
	}
	function markGlyph(markup) {
		const safe = safeMarkIcon(markup);
		if (safe === null) return null;
		const glyph = document.createElement("span");
		glyph.className = "eval-glyph";
		glyph.style.setProperty("--mark-icon", "url(\"data:image/svg+xml," + encodeURIComponent(safe) + "\")");
		return glyph;
	}
	function evaluatorMark(card, index, panelId) {
		const mark = document.createElement("summary");
		mark.className = "eval-mark";
		mark.id = "evaluator-tab-" + String(index);
		mark.setAttribute("role", "tab");
		mark.setAttribute("aria-controls", panelId);
		mark.setAttribute("aria-selected", "false");
		mark.tabIndex = index === 0 ? 0 : -1;
		const verdict = card.verdict || "UNKNOWN";
		mark.setAttribute("aria-label", card.title + ", " + verdict);
		const face = document.createElement("span");
		face.className = "eval-face";
		face.setAttribute("aria-hidden", "true");
		const icon = card.iconSvg ? markGlyph(card.iconSvg) : null;
		if (icon) face.appendChild(icon);
		else {
			const letter = document.createElement("span");
			letter.className = "eval-fallback";
			letter.textContent = markLetter(card.title);
			face.appendChild(letter);
		}
		const pip = document.createElement("span");
		pip.className = "eval-pip " + verdictPipClass(card.verdict);
		pip.appendChild(pipGlyph(card.verdict));
		face.appendChild(pip);
		mark.appendChild(face);
		const name = document.createElement("span");
		name.className = "eval-name";
		name.textContent = card.title;
		mark.appendChild(name);
		if (card.line !== null) {
			const line = document.createElement("span");
			line.className = "eval-line";
			line.setAttribute("aria-hidden", "true");
			line.textContent = card.line;
			mark.appendChild(line);
		}
		return mark;
	}
	function renderEvaluatorOutputs(run, entry, evaluatorId, container) {
		if (typeof evaluatorId !== "string" || evaluatorId === "" || evaluatorId === "verifier") return;
		const images = [];
		for (const artifact of files.findArtifacts(run, { role: ROLE_EVALUATOR_OUTPUT })) {
			if (artifact.producer !== evaluatorId) continue;
			if (typeof artifact.media_type !== "string" || !artifact.media_type.startsWith("image/")) continue;
			images.push(artifact);
		}
		if (images.length === 0) return;
		const section = document.createElement("section");
		section.className = "evaluator-outputs";
		const heading = document.createElement("h4");
		heading.textContent = "Outputs";
		section.appendChild(heading);
		for (const artifact of images) {
			const figure = document.createElement("figure");
			figure.className = "evaluator-output";
			const img = document.createElement("img");
			img.className = "evaluator-output-image";
			img.src = files.artifactUrl(entry, artifact);
			const title = typeof artifact.title === "string" ? artifact.title : "";
			const description = typeof artifact.description === "string" ? artifact.description : "";
			img.alt = title || artifact.path;
			figure.appendChild(img);
			const captionText = description || title;
			if (captionText !== "") {
				const caption = document.createElement("figcaption");
				caption.className = "evaluator-output-description";
				caption.textContent = captionText;
				figure.appendChild(caption);
			}
			section.appendChild(figure);
		}
		container.appendChild(section);
	}
	async function fillEvaluatorPanel(entry, run, evaluator, body) {
		const open = function(input) {
			const listed = (run.artifacts || []).find(function(artifact) {
				return artifact && input.sha256 !== null && artifact.sha256 === input.sha256;
			});
			return listed ? artifactLink(entry, listed) : null;
		};
		const name = function(input) {
			const listed = (run.artifacts || []).find(function(artifact) {
				return artifact && (input.sha256 !== null && artifact.sha256 === input.sha256 || artifact.path === input.uri);
			});
			return listed ? artifactLabel(run, listed) : null;
		};
		const generic = document.createElement("div");
		generic.className = "eval-generic";
		let card = null;
		let firstResult = null;
		for (const artifact of files.evaluatorResults(run, evaluator.id)) {
			let result = null;
			let problem = null;
			try {
				const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store" });
				if (!response.ok) throw new Error("HTTP " + response.status);
				result = await response.json();
			} catch (err) {
				problem = err.message;
			}
			const shown = evaluatorCard(evaluator, result);
			renderCard(shown, generic, open, name);
			if (problem) addText(generic, "evaluator-error", "Could not load the evaluator result: " + problem);
			if (card === null) {
				card = shown;
				firstResult = result;
			}
		}
		if (card === null) {
			card = evaluatorCard(evaluator, null);
			renderCard(card, generic, open, name);
		}
		renderEvaluatorOutputs(run, entry, evaluator.id, generic);
		const src = firstResult === null ? null : viewEntry(await loadViews(), evaluator.id);
		if (src === null) {
			body.appendChild(generic);
			return card;
		}
		const fields = document.createElement("details");
		fields.className = "eval-fields";
		fields.open = true;
		const label = document.createElement("summary");
		label.textContent = "All stored fields";
		fields.appendChild(label);
		fields.appendChild(generic);
		body.appendChild(fields);
		mountView({
			body,
			fields,
			src,
			title: card.title + " view",
			result: firstResult,
			files: viewFiles(run.artifacts || [], evaluator.id, card.inputs, function(artifact) {
				return new URL(files.artifactUrl(entry, artifact), window.location.href).href;
			})
		});
		return card;
	}
	var viewsPromise = null;
	function loadViews() {
		if (viewsPromise === null) viewsPromise = fetch("evaluators/views.json", { cache: "no-store" }).then((response) => response.ok ? response.json() : null).then((record) => record && typeof record === "object" ? record.views : null).catch(() => null);
		return viewsPromise;
	}
	async function renderEvaluators(entry, run, host) {
		const evaluators = run.evaluators || [];
		if (evaluators.length === 0) return;
		const block = document.createElement("div");
		block.className = "evaluators";
		const label = document.createElement("p");
		label.className = "evaluators-label";
		label.textContent = "Evaluators";
		block.appendChild(label);
		const row = document.createElement("div");
		row.className = "eval-row";
		row.setAttribute("role", "tablist");
		row.setAttribute("aria-label", "Evaluators");
		const panels = document.createElement("div");
		panels.className = "eval-tabpanels";
		block.appendChild(row);
		block.appendChild(panels);
		host.appendChild(block);
		const disclosures = [];
		const marks = [];
		const panelEls = [];
		for (let index = 0; index < evaluators.length; index += 1) {
			const panel = document.createElement("div");
			panel.className = "eval-tabpanel";
			panel.id = "evaluator-panel-" + String(index);
			panel.setAttribute("role", "tabpanel");
			panel.hidden = true;
			const body = document.createElement("div");
			body.className = "eval-panel";
			panel.appendChild(body);
			const mark = evaluatorMark(await fillEvaluatorPanel(entry, run, evaluators[index], body), index, panel.id);
			panel.setAttribute("aria-labelledby", mark.id);
			const disclosure = document.createElement("details");
			disclosure.className = "eval-disclosure";
			disclosure.setAttribute("name", "run-evaluators");
			disclosure.setAttribute("role", "none");
			disclosure.id = "evaluator-" + String(index);
			disclosure.appendChild(mark);
			row.appendChild(disclosure);
			panels.appendChild(panel);
			disclosures.push(disclosure);
			marks.push(mark);
			panelEls.push(panel);
		}
		let current = null;
		function sync() {
			const open = disclosures.findIndex(function(item) {
				return item.open;
			});
			let stop = current !== null ? marks.indexOf(current) : -1;
			if (stop < 0) stop = open >= 0 ? open : 0;
			for (let i = 0; i < marks.length; i += 1) {
				marks[i].setAttribute("aria-selected", disclosures[i].open ? "true" : "false");
				marks[i].tabIndex = i === stop ? 0 : -1;
				panelEls[i].hidden = !disclosures[i].open;
			}
		}
		row.addEventListener("toggle", sync, true);
		row.addEventListener("focusin", function(event) {
			const at = marks.indexOf(event.target);
			if (at >= 0) current = marks[at];
			sync();
		});
		row.addEventListener("keydown", function(event) {
			const at = marks.indexOf(event.target);
			const key = event.key;
			if (at < 0 || key !== "ArrowRight" && key !== "ArrowLeft" && key !== "Home" && key !== "End") return;
			event.preventDefault();
			let next = at;
			if (key === "ArrowRight") next = (at + 1) % marks.length;
			else if (key === "ArrowLeft") next = (at - 1 + marks.length) % marks.length;
			else if (key === "Home") next = 0;
			else next = marks.length - 1;
			marks[next].focus();
		});
		sync();
	}
	function trialsTable(rows) {
		const columns = [];
		if (rows.some(function(row) {
			return row.trial !== null;
		})) columns.push({
			key: "trial",
			label: "Trial"
		});
		if (rows.some(function(row) {
			return row.status !== null;
		})) columns.push({
			key: "status",
			label: "Status"
		});
		if (rows.some(function(row) {
			return row.evidence !== null;
		})) columns.push({
			key: "evidence",
			label: "Evidence"
		});
		const table = document.createElement("table");
		table.className = "trials-table";
		const head = document.createElement("thead");
		const headRow = document.createElement("tr");
		for (const column of columns) {
			const cell = document.createElement("th");
			cell.scope = "col";
			cell.textContent = column.label;
			headRow.appendChild(cell);
		}
		head.appendChild(headRow);
		table.appendChild(head);
		const body = document.createElement("tbody");
		for (const row of rows) {
			const tr = document.createElement("tr");
			if (row.digest !== null) tr.title = "SHA-256 " + row.digest;
			for (const column of columns) {
				const cell = document.createElement("td");
				cell.dataset.label = column.label;
				const value = row[column.key];
				if (column.key === "status" && value !== null && [
					"PASS",
					"FAIL",
					"INCONCLUSIVE",
					"NONE"
				].includes(value)) cell.appendChild(badge(value));
				else cell.textContent = value === null ? "—" : value;
				tr.appendChild(cell);
			}
			body.appendChild(tr);
		}
		table.appendChild(body);
		return table;
	}
	function renderTrialsBlock(section, trialName) {
		const block = document.createElement("section");
		block.className = "trials";
		if (trialName) addText(block, "trials-name", trialName);
		const summary = document.createElement("table");
		summary.className = "meta-table";
		for (const row of trialsSummary(section)) addRow(summary, row.label, row.value);
		if (summary.rows.length > 0) block.appendChild(summary);
		if (section.results !== null && section.results.length > 0) block.appendChild(trialsTable(section.results));
		const omitted = omittedResultsNote(section);
		if (omitted) addText(block, "trials-note", omitted);
		return block;
	}
	async function loadTrialsBlock(entry, run, artifact, namedElsewhere) {
		let manifest = null;
		let problem = null;
		try {
			const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store" });
			if (!response.ok) throw new Error("HTTP " + response.status);
			manifest = await response.json();
		} catch (err) {
			problem = err.message;
		}
		const runFiles = files.findArtifacts(run).map(function(item) {
			return item.path;
		});
		const card = problem === null ? trialCard(manifest, artifact.path, runFiles) : null;
		const section = problem === null ? trialsSection(manifest) : null;
		if (section === null && problem === null) return {
			block: null,
			card
		};
		const trialName = runTrialName(run);
		if (section === null) {
			const block = document.createElement("section");
			block.className = "trials";
			if (trialName && !namedElsewhere) addText(block, "trials-name", trialName);
			addText(block, "evaluator-error", "Could not load the evidence manifest: " + problem);
			return {
				block,
				card: null
			};
		}
		return {
			block: renderTrialsBlock(section, namedElsewhere ? null : trialName),
			card
		};
	}
	function trialRow(table, label, value, note) {
		const tr = document.createElement("tr");
		const th = document.createElement("th");
		th.scope = "row";
		th.textContent = label;
		const td = document.createElement("td");
		if (value === null) {
			const missing = document.createElement("span");
			missing.className = "is-missing";
			missing.textContent = "Not stored";
			td.appendChild(missing);
		} else td.appendChild(value);
		if (note) {
			const small = document.createElement("small");
			small.className = "trial-note";
			small.textContent = note;
			td.appendChild(small);
		}
		tr.appendChild(th);
		tr.appendChild(td);
		table.appendChild(tr);
	}
	function emptyTrialCard() {
		return {
			stem: null,
			suffix: null,
			outcome: null,
			path: null,
			file: null,
			sha256: null
		};
	}
	function renderTrialCard(entry, card, hasFiles, runName) {
		const recorded = card.stem !== null || card.outcome !== null || card.path !== null || card.sha256 !== null;
		const section = sectionCard(RUN_DETAILS_HEADING);
		const table = document.createElement("table");
		table.className = "meta-table";
		const name = card.stem === null ? runName : card.stem + (card.suffix ?? "");
		let nameNode = null;
		if (name !== null) {
			const wrap = document.createElement("span");
			wrap.className = "trial-name name-with-copy";
			const parts = trialNameParts(name);
			wrap.appendChild(document.createTextNode(parts.stem));
			const tail = document.createElement("span");
			tail.className = "name-tail";
			if (parts.suffix !== null) {
				const suffix = document.createElement("span");
				suffix.className = "trial-suffix";
				suffix.textContent = parts.suffix;
				tail.appendChild(suffix);
			}
			tail.appendChild(copyButton(name, "trial name"));
			wrap.appendChild(tail);
			nameNode = wrap;
		}
		trialRow(table, "Trial name", nameNode);
		if (!recorded) {
			section.appendChild(table);
			return section;
		}
		let outcome = null;
		if (card.outcome !== null) {
			const chip = document.createElement("span");
			chip.className = "stored-id trial-outcome";
			chip.textContent = card.outcome;
			outcome = chip;
		}
		trialRow(table, "Outcome", outcome);
		let setup = null;
		if (card.path !== null) {
			if (card.file !== null) {
				const link = artifactLink(entry, { path: card.file });
				link.textContent = fileLabel("trial", null);
				link.title = card.path;
				setup = link;
			} else {
				const plain = document.createElement("span");
				plain.textContent = fileLabel("trial", null);
				plain.title = card.path;
				setup = plain;
			}
		}
		trialRow(table, "Trial setup", setup, card.path !== null && card.file === null ? "This file is not in this report’s files." : void 0);
		section.appendChild(table);
		if (hasFiles) {
			const note = document.createElement("p");
			note.className = "card-note trial-note";
			const link = document.createElement("a");
			link.href = "#evidence";
			link.textContent = "Recorded files for this trial are listed under Files.";
			link.addEventListener("click", function(event) {
				const target = openFiles();
				goToCardInPlace(event, target, target === null ? null : target.querySelector("summary"));
			});
			note.appendChild(link);
			section.appendChild(note);
		}
		return section;
	}
	async function loadDescriptionJson(entry, artifact) {
		try {
			const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store" });
			if (!response.ok) throw new Error("HTTP " + response.status);
			return {
				doc: await response.json(),
				problem: null
			};
		} catch (err) {
			return {
				doc: null,
				problem: err.message
			};
		}
	}
	function appendRefRow(parent, ref) {
		const meta = document.createElement("p");
		meta.className = "description-meta";
		if (ref.id !== null) meta.appendChild(storedId(ref.id));
		if (ref.id !== null && ref.version !== null) meta.appendChild(document.createTextNode(" · "));
		if (ref.version !== null) meta.appendChild(storedId(ref.version));
		parent.appendChild(meta);
	}
	function renderRefTable(ref, primaryLabel) {
		const table = document.createElement("table");
		table.className = "meta-table";
		const rows = [];
		if (ref.id !== null) rows.push([primaryLabel, ref.id]);
		if (ref.version !== null) rows.push(["Version", ref.version]);
		for (const [label, value] of rows) {
			const tr = document.createElement("tr");
			const th = document.createElement("th");
			th.scope = "row";
			th.textContent = label;
			const td = document.createElement("td");
			td.appendChild(storedId(value));
			tr.appendChild(th);
			tr.appendChild(td);
			table.appendChild(tr);
		}
		return table;
	}
	function renderDescriptionCard(desc, problems) {
		if (desc === null && problems.length === 0) return null;
		const section = sectionCard("What this run does");
		section.classList.add("what-this-run-does");
		section.setAttribute("aria-labelledby", "description-heading");
		section.querySelector("h2").id = "description-heading";
		if (desc !== null) {
			const hasScenarioProse = desc.scenarioTitle !== null || desc.scenarioDescription !== null || desc.successCriteria.length > 0;
			if (desc.scenarioTitle !== null) {
				const title = document.createElement("h3");
				title.className = "description-title";
				title.textContent = desc.scenarioTitle;
				section.appendChild(title);
			}
			if (desc.scenarioRef !== null) {
				if (hasScenarioProse) appendRefRow(section, desc.scenarioRef);
				else section.appendChild(renderRefTable(desc.scenarioRef, "Scenario"));
			}
			if (desc.scenarioDescription !== null) addText(section, "description-text", desc.scenarioDescription);
			if (desc.successCriteria.length > 0) {
				addText(section, "description-label", "Success criteria");
				const list = document.createElement("ul");
				list.className = "criteria-list";
				for (const criterion of desc.successCriteria) {
					const li = document.createElement("li");
					li.textContent = criterion;
					list.appendChild(li);
				}
				section.appendChild(list);
			}
			if (desc.world !== null) {
				const worldEl = document.createElement("div");
				worldEl.className = "description-world";
				addText(worldEl, "description-label", "World");
				if (desc.world.title !== null) {
					const worldTitle = document.createElement("h3");
					worldTitle.className = "description-world-title";
					worldTitle.textContent = desc.world.title;
					worldEl.appendChild(worldTitle);
				}
				if (desc.world.ref !== null) appendRefRow(worldEl, desc.world.ref);
				if (desc.world.description !== null) addText(worldEl, "description-text", desc.world.description);
				section.appendChild(worldEl);
			}
		}
		for (const problem of problems) addText(section, "evaluator-error", problem);
		return section;
	}
	function screencastFigure(entry, run) {
		const found = screencast(files.findArtifacts(run));
		if (found === null) return null;
		const url = files.artifactUrl(entry, found.artifact);
		const title = found.title ?? artifactLabel(run, found.artifact);
		const figure = document.createElement("figure");
		figure.className = "screencast";
		const caption = document.createElement("figcaption");
		caption.className = "screencast-title";
		caption.id = "screencast-title";
		caption.textContent = title;
		figure.appendChild(caption);
		const video = document.createElement("video");
		video.className = "screencast-video";
		video.controls = true;
		video.preload = "metadata";
		video.setAttribute("playsinline", "");
		video.setAttribute("aria-labelledby", caption.id);
		const source = document.createElement("source");
		source.src = url;
		source.type = found.mediaType;
		video.appendChild(source);
		const fallback = document.createElement("a");
		fallback.href = url;
		fallback.textContent = title;
		video.appendChild(fallback);
		figure.appendChild(video);
		if (found.description !== null) {
			const description = document.createElement("p");
			description.className = "screencast-description";
			description.id = "screencast-description";
			description.textContent = found.description;
			video.setAttribute("aria-describedby", description.id);
			figure.appendChild(description);
		}
		return figure;
	}
	async function renderTrials(entry, run) {
		const details = [];
		const blocks = [];
		const digests = [];
		const hasFiles = observationRows(files.findArtifacts(run, { role: ROLE_OBSERVATION })).length > 0;
		const name = runTrialName(run);
		for (const artifact of files.findArtifacts(run, { role: ROLE_EVIDENCE_MANIFEST })) {
			const loaded = await loadTrialsBlock(entry, run, artifact, name !== null);
			if (loaded.card) {
				details.push(renderTrialCard(entry, loaded.card, hasFiles, name));
				if (loaded.card.sha256 !== null) digests.push({
					label: fileLabel("trial", null),
					value: loaded.card.sha256
				});
			}
			if (loaded.block) blocks.push(loaded.block);
		}
		if (details.length === 0 && name !== null) details.push(renderTrialCard(entry, emptyTrialCard(), hasFiles, name));
		const video = screencastFigure(entry, run);
		if (video !== null) {
			if (details.length === 0) details.push(sectionCard(RUN_DETAILS_HEADING));
			const heading = details[0].querySelector("h2");
			details[0].insertBefore(video, heading === null ? details[0].firstChild : heading.nextSibling);
		}
		if (blocks.length === 0) return {
			details,
			trials: null,
			digests
		};
		const section = sectionCard("Trials");
		for (const block of blocks) section.appendChild(block);
		return {
			details,
			trials: section,
			digests
		};
	}
	function renderStoredReport(manifestPath, stored) {
		const details = document.createElement("details");
		details.className = "card lossless";
		const summary = document.createElement("summary");
		summary.textContent = "Full lossless report";
		details.appendChild(summary);
		const path = document.createElement("p");
		path.className = "lossless-path";
		path.textContent = "Saved as run.json";
		path.title = manifestPath;
		details.appendChild(path);
		const pre = document.createElement("pre");
		pre.className = "lossless-json";
		pre.textContent = stored;
		details.appendChild(pre);
		return details;
	}
	function shownOpeningTitle(run, entry) {
		const title = openingTitle(run);
		if (title !== "") return title;
		if (typeof entry.id === "string" && entry.id !== "") return entry.id;
		if (typeof entry.trial === "string" && entry.trial !== "") return entry.trial;
		return "Run";
	}
	function collapsedCard(title, className) {
		const details = document.createElement("details");
		details.className = "card lossless collapsed-card " + className;
		const summary = document.createElement("summary");
		summary.textContent = title;
		details.appendChild(summary);
		const body = document.createElement("div");
		body.className = "collapsed-body";
		details.appendChild(body);
		return {
			card: details,
			body
		};
	}
	function openingMeta(startedAt, chipText, suffix) {
		const line = document.createElement("p");
		line.className = "run-time run-meta";
		const parts = [];
		if (chipText !== null) {
			const chip = document.createElement("span");
			chip.className = "repeat-chip";
			chip.textContent = chipText;
			chip.title = "Repeat suffix " + (suffix || "") + " in the trial name";
			parts.push(chip);
		}
		const shown = openingTime(startedAt);
		if (shown.missing || shown.shown === null) {
			line.className = "run-time is-missing";
			const none = document.createElement("span");
			none.textContent = "Time not recorded";
			parts.push(none);
		} else {
			const holder = document.createElement("span");
			const rel = shown.shown.datetime === null ? null : relativeTime(shown.shown.datetime, Date.now());
			if (rel !== null) {
				const relNode = document.createElement("span");
				relNode.className = "run-relative";
				relNode.textContent = rel + " · ";
				holder.appendChild(relNode);
			}
			appendStoredTime(holder, shown.shown.text, shown.shown.datetime);
			parts.push(holder);
		}
		parts.forEach(function(node) {
			line.appendChild(node);
		});
		return line;
	}
	async function renderRunDetail(entry, run, stored) {
		clear(detailEl);
		const summary = sectionCard("Summary");
		summary.setAttribute("aria-labelledby", "summary-title");
		summary.querySelector("h2").id = "summary-title";
		const head = document.createElement("div");
		head.className = "summary-head";
		const who = document.createElement("div");
		const title = document.createElement("h3");
		title.id = "opening-title";
		title.className = "run-title";
		const trialName = run && run.trial && typeof run.trial.name === "string" && run.trial.name !== "" ? run.trial.name : null;
		const scenario = trialName === null ? null : scenarioLabel(trialName);
		title.textContent = scenario === null ? shownOpeningTitle(run, entry) : scenario.words;
		if (trialName !== null) title.title = trialName;
		who.appendChild(title);
		who.appendChild(openingMeta(run && run.started_at, scenario === null ? null : scenario.chip, trialName === null ? null : trialNameParts(trialName).suffix));
		head.appendChild(who);
		const verdict = document.createElement("div");
		verdict.className = "summary-verdict";
		addText(verdict, "verdict-label", "Run verdict");
		verdict.appendChild(badge(run && run.verdict));
		head.appendChild(verdict);
		const pending = [];
		if (typeof entry.id === "string") {
			const id = entry.id;
			pending.push(printableRuns().then(function(ids) {
				if (ids.has(id)) {
					const printable = document.createElement("a");
					printable.className = "printable-link";
					printable.href = "print/" + encodeURIComponent(id) + "/";
					printable.textContent = "Printable version";
					verdict.appendChild(printable);
				}
			}));
		}
		summary.appendChild(head);
		if ((run.evaluators || []).length > 0) {
			const evaluatorsSlot = loadingSlot("Loading evaluators…", "evaluators-loading", false);
			summary.appendChild(evaluatorsSlot);
			pending.push(fillSlot(evaluatorsSlot, async function() {
				const host = document.createElement("div");
				host.className = "evaluators-host";
				await renderEvaluators(entry, run, host);
				return [host];
			}));
		}
		const provenance = collapsedCard("Provenance", "provenance");
		const provenanceTable = document.createElement("table");
		provenanceTable.className = "meta-table";
		addRow(provenanceTable, "Run ID", typeof run.id === "string" ? shortIdNode(run.id, "run id") : run.id);
		addRow(provenanceTable, "Format", run.format);
		for (const row of provenanceRows(run && run.provenance)) if (row.label === "Config Digest" && typeof row.value === "string" && row.value !== "") addRow(provenanceTable, row.label, shortIdNode(row.value, "config digest"));
		else addRow(provenanceTable, row.label, displayValue(row.label, row.value));
		for (const evaluator of run.evaluators || []) if (evaluator && typeof evaluator.id === "string") addRow(provenanceTable, "Evaluator", storedId(evaluator.id + (evaluator.version ? " " + evaluator.version : "")));
		const trialsLoad = renderTrials(entry, run);
		provenance.body.appendChild(provenanceTable);
		pending.push(trialsLoad.then(function(trials) {
			const seenDigests = /* @__PURE__ */ new Set();
			const digestRows = [];
			for (const artifact of files.findArtifacts(run)) if (typeof artifact.sha256 === "string" && artifact.sha256 !== "") {
				seenDigests.add(artifact.sha256);
				digestRows.push({
					label: artifactLabel(run, artifact),
					value: artifact.sha256,
					path: artifact.path
				});
			}
			for (const extra of trials.digests) if (!seenDigests.has(extra.value)) {
				seenDigests.add(extra.value);
				digestRows.push({
					label: extra.label,
					value: extra.value,
					path: null
				});
			}
			const digestLabels = numberRepeats(digestRows.map((row) => row.label + " digest"));
			digestRows.forEach(function(row, index) {
				const node = shortIdNode(row.value, digestLabels[index]);
				if (row.path !== null) node.title = row.path;
				addRow(provenanceTable, digestLabels[index], node);
			});
		}));
		const scenarioArtifact = files.findArtifacts(run, { role: "x-scenario-description" })[0] ?? null;
		const worldArtifact = files.findArtifacts(run, { role: "x-world" })[0] ?? null;
		let descriptionCard = null;
		if (scenarioArtifact !== null || worldArtifact !== null) {
			descriptionCard = loadingSlot("Loading scenario description…", "description-loading");
			pending.push(fillSlot(descriptionCard, async function() {
				const [scenarioLoaded, worldLoaded] = await Promise.all([scenarioArtifact === null ? Promise.resolve({
					doc: null,
					problem: null
				}) : loadDescriptionJson(entry, scenarioArtifact), worldArtifact === null ? Promise.resolve({
					doc: null,
					problem: null
				}) : loadDescriptionJson(entry, worldArtifact)]);
				const problems = [];
				if (scenarioLoaded.problem !== null) problems.push("Could not load the scenario description: " + scenarioLoaded.problem);
				if (worldLoaded.problem !== null) problems.push("Could not load the world document: " + worldLoaded.problem);
				const card = renderDescriptionCard(runDescription(run, scenarioLoaded.doc, worldLoaded.doc), problems);
				return card === null ? [] : [card];
			}));
		} else descriptionCard = renderDescriptionCard(runDescription(run, null, null), []);
		const detailsSlot = loadingSlot("Loading run details…", "run-details-loading");
		pending.push(fillSlot(detailsSlot, async function() {
			const trials = await trialsLoad;
			return trials.trials === null ? trials.details : [...trials.details, trials.trials];
		}));
		const similarSlot = historyEntries.length >= 2 && trialName !== null ? loadingSlot("Loading similar runs…", "similar-loading") : null;
		if (similarSlot !== null) pending.push(fillSlot(similarSlot, async function() {
			const similar = await renderSimilarRuns(entry, run);
			return similar === null ? [] : [similar];
		}));
		const fileCount = files.findArtifacts(run).length;
		const filesDetails = collapsedCard("Files", "files-card");
		const filesCard = filesDetails.card;
		filesCard.id = "evidence";
		const countNode = document.createElement("span");
		countNode.className = "file-count";
		countNode.textContent = " (" + String(fileCount) + ")";
		filesCard.querySelector("summary").appendChild(countNode);
		filesCard.querySelector("summary").setAttribute("aria-label", fileCount === 1 ? "Files, 1 file" : "Files, " + String(fileCount) + " files");
		const list = document.createElement("ul");
		list.className = "file-list";
		for (const artifact of files.findArtifacts(run)) {
			const item = document.createElement("li");
			item.className = "file-item";
			const link = artifactLink(entry, artifact);
			link.textContent = artifactLabel(run, artifact);
			link.title = artifact.path;
			item.appendChild(link);
			const kind = fileKind(typeof artifact.media_type === "string" ? artifact.media_type : null, artifact.path);
			if (kind !== null) {
				const chip = document.createElement("span");
				chip.className = "type-chip";
				chip.textContent = kind;
				if (typeof artifact.media_type === "string") chip.title = artifact.media_type;
				item.appendChild(chip);
			}
			list.appendChild(item);
		}
		filesDetails.body.appendChild(list);
		const manifestPath = typeof entry.manifest === "string" ? entry.manifest : "";
		const cards = {
			summary: [summary],
			"what-this-run-does": descriptionCard === null ? [] : [descriptionCard],
			"run-details": [detailsSlot],
			trials: [],
			similar: similarSlot === null ? [] : [similarSlot],
			evidence: [],
			files: [filesCard],
			"stored-report": [renderStoredReport(manifestPath, stored)],
			provenance: [provenance.card]
		};
		for (const key of RUN_PAGE_ORDER) {
			for (const card of cards[key]) detailEl.appendChild(card);
			if (key === "summary" && !switchEl.hidden) detailEl.appendChild(switchEl);
		}
		await Promise.all(pending);
	}
	function expandForPrint() {
		document.documentElement.dataset.printExpanded = "true";
		for (const details of detailEl.querySelectorAll("details")) {
			details.removeAttribute("name");
			details.open = true;
		}
		for (const panel of detailEl.querySelectorAll(".eval-tabpanel")) panel.hidden = false;
		for (const el of detailEl.querySelectorAll(".file-item > a[title], .evaluator-evidence li > [title], .meta-table td > :is(a, span)[title]:not(.short-id), .lossless-path[title]")) {
			if (el.nextElementSibling?.classList.contains("print-path")) continue;
			const path = document.createElement("span");
			path.className = "print-only print-path";
			path.textContent = el.title.split("\n")[0];
			el.after(path);
		}
		for (const el of detailEl.querySelectorAll(".short-id .stored-id[title]:not(.print-full)")) {
			if (el.nextElementSibling?.classList.contains("print-full")) continue;
			const full = document.createElement("span");
			full.className = "print-only stored-id print-full";
			full.textContent = el.title;
			el.after(full);
		}
		for (const link of detailEl.querySelectorAll("a[href]")) if (!(link.getAttribute("href") || "").startsWith("#") && !link.nextElementSibling?.classList.contains("print-path")) link.dataset.printUrl = link.href;
	}
	window.addEventListener("beforeprint", expandForPrint);
	window.livingproofLabels = Object.freeze({
		scenarioLabel,
		scenarioText,
		runDates
	});
	async function loadRun(entry, button) {
		for (const btn of listEl.querySelectorAll(".run-button")) btn.removeAttribute("aria-current");
		if (button !== null) button.setAttribute("aria-current", "true");
		const entryProblem = files.entryProblem(entry);
		if (entryProblem) {
			showDetailMessage("Cannot show run: " + entryProblem);
			document.documentElement.dataset.runFailed = String(entry.id);
			return;
		}
		showDetailMessage("Loading " + entry.manifest + "…");
		try {
			const response = await fetch(files.manifestUrl(entry), { cache: "no-store" });
			if (!response.ok) throw new Error("HTTP " + response.status);
			const stored = await response.text();
			const run = JSON.parse(stored);
			const problem = files.formatProblem(await loadSchema(), run);
			if (problem) throw new Error(problem);
			await renderRunDetail(entry, run, stored);
			if (window.matchMedia("print").matches) expandForPrint();
			document.documentElement.dataset.runReady = String(entry.id);
		} catch (err) {
			showDetailMessage("Failed to load run: " + err.message);
			document.documentElement.dataset.runFailed = String(entry.id);
		}
	}
	var headerTitleEl = document.querySelector(".page-header h1");
	var headerSubtitleEl = document.querySelector(".page-header .subtitle");
	var siteNavEl = document.querySelector(".site-nav");
	var reportTitle = headerTitleEl ? headerTitleEl.textContent || "" : "";
	var reportSubtitle = headerSubtitleEl ? headerSubtitleEl.textContent || "" : "";
	var HISTORY_TITLE = "Run history";
	var HISTORY_SUBTITLE = "Every run these results hold, newest first, across scenarios. Find a run here, or pick a scenario to compare its runs.";
	var COMPARE_TITLE = "Compare runs";
	var COMPARE_SUBTITLE = "Past runs of one scenario, side by side. Runs of the same scenario are similar runs; a ×10 or ×20 chip tells repeat variants apart.";
	var historyEntries = [];
	var historyLimit = null;
	function cappedNote() {
		if (historyLimit === null) return null;
		const note = document.createElement("p");
		note.className = "history-cap-note";
		note.textContent = "Counted from the latest " + runCountText(historyEntries.length) + "; more runs are available.";
		return note;
	}
	var historyItems = [];
	var historyPromise = null;
	function navCrumb(text, href) {
		if (!siteNavEl) return;
		const sep = document.createElement("span");
		sep.className = "site-nav-sep history-crumb";
		sep.setAttribute("aria-hidden", "true");
		sep.textContent = "/";
		siteNavEl.appendChild(sep);
		if (href === null) {
			const here = document.createElement("span");
			here.className = "site-nav-here history-crumb";
			here.setAttribute("aria-current", "page");
			here.textContent = text;
			siteNavEl.appendChild(here);
			return;
		}
		const link = document.createElement("a");
		link.className = "history-crumb";
		link.href = href;
		link.textContent = text;
		siteNavEl.appendChild(link);
	}
	function setHeader(view) {
		const heading = view === "history" ? HISTORY_TITLE : view === "compare" ? COMPARE_TITLE : reportTitle;
		const subtitle = view === "history" ? HISTORY_SUBTITLE : view === "compare" ? COMPARE_SUBTITLE : reportSubtitle;
		if (headerTitleEl) headerTitleEl.textContent = heading;
		if (headerSubtitleEl) headerSubtitleEl.textContent = subtitle;
		document.title = view === "run" ? reportTitle : heading + " · Living Proof Labs";
		if (!siteNavEl) return;
		for (const added of siteNavEl.querySelectorAll(".history-crumb")) added.remove();
		if (view === "history") {
			navCrumb(HISTORY_TITLE, null);
			return;
		}
		navCrumb(HISTORY_TITLE, "#history");
		if (view === "compare") navCrumb("Compare", null);
	}
	async function fetchStoredRun(entry) {
		if (files.entryProblem(entry)) return null;
		try {
			const response = await fetch(files.manifestUrl(entry), { cache: "no-store" });
			if (!response.ok) return null;
			return await response.json();
		} catch {
			return null;
		}
	}
	async function evaluatorTitle(id, ordered) {
		for (const { entry, run } of ordered) {
			if (run === null) continue;
			const evaluator = (run.evaluators || []).find((item) => item && item.id === id);
			if (!evaluator) continue;
			for (const artifact of files.evaluatorResults(run, evaluator.id)) try {
				const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store" });
				if (response.ok) return evaluatorCard(evaluator, await response.json()).title;
			} catch {}
			return evaluatorCard(evaluator, null).title;
		}
		return id;
	}
	function loadHistory() {
		if (historyPromise === null) historyPromise = (async function() {
			const ordered = newestFirst((await Promise.all(historyEntries.map(async function(entry) {
				return {
					entry,
					run: await fetchStoredRun(entry)
				};
			}))).map(function(item) {
				return {
					id: typeof item.entry.id === "string" ? item.entry.id : "",
					entry: item.entry,
					run: item.run
				};
			}));
			historyItems = ordered;
			const runs = ordered.map((item) => historyRun(item.entry, item.run));
			const titles = /* @__PURE__ */ new Map();
			for (const id of markOrder(runs)) titles.set(id, await evaluatorTitle(id, ordered));
			return {
				runs,
				titles
			};
		})();
		return historyPromise;
	}
	function trialNameNode(name, fallback) {
		const span = document.createElement("span");
		span.className = "trial-name";
		if (name === null) {
			span.appendChild(storedId(fallback));
			return span;
		}
		const parts = trialNameParts(name);
		span.appendChild(document.createTextNode(parts.stem));
		if (parts.suffix !== null) {
			const suffix = document.createElement("span");
			suffix.className = "trial-suffix";
			suffix.textContent = parts.suffix;
			span.appendChild(suffix);
		}
		return span;
	}
	function scenarioNode(name) {
		const label = scenarioLabel(name);
		const span = document.createElement("span");
		span.className = "trial-name scenario-name";
		span.title = name;
		span.appendChild(document.createTextNode(label.words));
		if (label.chip !== null) {
			const chip = document.createElement("span");
			chip.className = "repeat-chip";
			chip.textContent = label.chip;
			span.appendChild(document.createTextNode(" "));
			span.appendChild(chip);
		}
		return span;
	}
	function historyMark(verdict, label) {
		const mark = document.createElement("span");
		mark.className = "history-mark eval-pip " + verdictPipClass(verdict);
		mark.setAttribute("role", "img");
		mark.setAttribute("aria-label", label);
		mark.title = label;
		mark.appendChild(pipGlyph(verdict));
		return mark;
	}
	function marksNode(run, titles, loading = false) {
		const marks = document.createElement("span");
		marks.className = "history-marks";
		if (loading) {
			marks.classList.add("is-loading");
			const skeleton = document.createElement("span");
			skeleton.className = "mark-skeleton";
			skeleton.setAttribute("aria-hidden", "true");
			marks.appendChild(skeleton);
			return marks;
		}
		if (run.marks === null) {
			marks.classList.add("is-missing");
			marks.textContent = "Run file not read";
			return marks;
		}
		for (const mark of run.marks) {
			if (mark.verdict === "NONE") continue;
			const title = titles.get(mark.id) || mark.id;
			marks.appendChild(historyMark(mark.verdict, title + ": " + (mark.verdict || "UNKNOWN")));
		}
		return marks;
	}
	function storedTimeNode(className, iso, shown) {
		if (iso === null || shown === null) {
			const missing = document.createElement("span");
			missing.className = className + " is-missing";
			missing.textContent = iso === null ? "Time not recorded" : iso;
			return missing;
		}
		const time = document.createElement("time");
		time.className = className;
		time.dateTime = iso;
		time.title = iso;
		time.textContent = shown;
		return time;
	}
	function renderTrialNames(data) {
		const section = sectionCard("Scenarios");
		section.classList.add("history-names");
		const names = trialNames(data.runs);
		const days = data.runs.map((run) => storedDayText(run.startedAt)).filter((day) => day !== null);
		const span = document.createElement("p");
		span.className = "history-span";
		let spanText = historyCountText(data.runs.length, historyLimit);
		if (days.length > 0) {
			const newest = days[0];
			const oldest = days[days.length - 1];
			spanText += newest === oldest ? ", " + newest : ", " + oldest + " to " + newest;
		}
		span.textContent = spanText;
		section.appendChild(span);
		const list = document.createElement("ul");
		list.className = "trial-names";
		for (const item of names) {
			const row = document.createElement("li");
			row.className = "trial-name-row";
			const cell = document.createElement("div");
			cell.className = "trial-name-cell";
			cell.appendChild(scenarioNode(item.name));
			const meta = document.createElement("span");
			meta.className = "trial-meta";
			const latestDay = storedDayText(item.latest.startedAt);
			meta.textContent = runCountText(item.count) + (latestDay ? " · latest " + latestDay : "");
			cell.appendChild(meta);
			row.appendChild(cell);
			const marks = marksNode(item.latest, data.titles, data.loading === true);
			marks.setAttribute("aria-label", "Latest run");
			marks.setAttribute("role", "group");
			row.appendChild(marks);
			const link = document.createElement("a");
			link.className = "compare-link";
			link.href = compareHref(item.name);
			link.textContent = "Compare runs";
			link.title = item.name;
			link.setAttribute("aria-label", "Compare runs of " + scenarioText(item.name));
			row.appendChild(link);
			list.appendChild(row);
		}
		section.appendChild(list);
		return section;
	}
	function renderLegend(data) {
		const legend = document.createElement("p");
		legend.className = "history-legend";
		for (const [verdict, label] of [
			["PASS", "passed"],
			["FAIL", "failed"],
			["INCONCLUSIVE", "inconclusive"]
		]) {
			const item = document.createElement("span");
			item.className = "legend-item";
			const mark = historyMark(verdict, label);
			mark.removeAttribute("role");
			mark.removeAttribute("aria-label");
			mark.removeAttribute("title");
			mark.setAttribute("aria-hidden", "true");
			item.appendChild(mark);
			item.appendChild(document.createTextNode(" " + label));
			legend.appendChild(item);
		}
		const order = markOrder(data.runs).map((id) => data.titles.get(id) || id);
		if (order.length > 0) {
			const note = document.createElement("span");
			note.className = "legend-note";
			note.textContent = order.length === 1 ? "One mark per evaluator: " + order[0] + "." : "One mark per evaluator: " + order.slice(0, -1).join(", ") + ", then " + order[order.length - 1] + ".";
			legend.appendChild(note);
		}
		return legend;
	}
	function renderRunRows(container, runs, data, query) {
		while (container.firstChild) container.removeChild(container.firstChild);
		if (runs.length === 0) {
			addText(container, "history-empty", "No runs match “" + query.trim() + "”.");
			return;
		}
		const datesCache = /* @__PURE__ */ new Map();
		const datesFor = (name) => {
			let found = datesCache.get(name);
			if (found === void 0) {
				found = runDates(data.runs.filter((item) => item.trial === name));
				datesCache.set(name, found);
			}
			return found;
		};
		for (const group of dayGroups(runs, storedDayText)) {
			const heading = document.createElement("h3");
			heading.className = "history-day";
			heading.textContent = group.day === null ? "Time not recorded" : group.day;
			container.appendChild(heading);
			const list = document.createElement("ul");
			list.className = "history-list";
			for (const run of group.runs) {
				const row = document.createElement("li");
				row.className = "history-row";
				row.appendChild(storedTimeNode("history-time", run.startedAt, storedClockText(run.startedAt)));
				row.appendChild(run.trial === null ? trialNameNode(null, run.id) : scenarioNode(run.trial));
				row.appendChild(marksNode(run, data.titles, data.loading === true));
				const verdict = badge(run.verdict);
				verdict.classList.add("history-verdict");
				row.appendChild(verdict);
				const link = document.createElement("a");
				link.className = "view-report";
				link.href = runHref(run.id);
				link.textContent = "View report";
				const printable = printableIds.has(run.id) ? document.createElement("a") : null;
				if (printable !== null) {
					printable.className = "printable-link history-printable";
					printable.href = "print/" + encodeURIComponent(run.id) + "/";
					printable.textContent = "Printable";
				}
				const dated = run.trial === null ? void 0 : datesFor(run.trial).get(run.id);
				link.setAttribute("aria-label", "View report: " + (run.trial === null ? run.id : scenarioText(run.trial)) + (dated ? ", " + dated.label : ""));
				row.appendChild(link);
				if (printable !== null) {
					printable.setAttribute("aria-label", "Printable version: " + (run.trial === null ? run.id : scenarioText(run.trial)) + (dated ? ", " + dated.label : ""));
					row.appendChild(printable);
				}
				list.appendChild(row);
			}
			container.appendChild(list);
		}
	}
	function renderAllRuns(data) {
		const section = sectionCard("All runs, newest first");
		section.classList.add("history-runs");
		const find = document.createElement("div");
		find.className = "history-find";
		const label = document.createElement("label");
		label.htmlFor = "history-filter";
		label.textContent = "Find a run";
		const input = document.createElement("input");
		input.type = "search";
		input.id = "history-filter";
		const sample = trialNames(data.runs).slice(-1)[0];
		input.placeholder = "Scenario, e.g. " + (sample === void 0 ? "out and back" : scenarioLabel(sample.name).words.toLowerCase());
		input.autocomplete = "off";
		const count = document.createElement("output");
		count.className = "history-count";
		count.htmlFor.add("history-filter");
		count.setAttribute("aria-live", "polite");
		find.appendChild(label);
		find.appendChild(input);
		find.appendChild(count);
		section.appendChild(find);
		section.appendChild(renderLegend(data));
		const days = document.createElement("div");
		days.className = "history-days";
		section.appendChild(days);
		function update() {
			const shown = filterRuns(data.runs, input.value);
			count.textContent = input.value.trim() === "" ? historyCountText(shown.length, historyLimit) : runCountText(shown.length);
			renderRunRows(days, shown, data, input.value);
		}
		input.addEventListener("input", update);
		update();
		return section;
	}
	var printableIds = /* @__PURE__ */ new Set();
	var printablePromise = null;
	function printableRuns() {
		if (printablePromise === null) printablePromise = (async function() {
			try {
				const response = await fetch("print/index.json", { cache: "no-store" });
				if (response.ok) {
					const listed = await response.json();
					if (listed && Array.isArray(listed.runs)) printableIds = new Set(listed.runs.filter((id) => typeof id === "string"));
				}
			} catch {}
			return printableIds;
		})();
		return printablePromise;
	}
	async function renderHistory() {
		delete document.documentElement.dataset.historyReady;
		clear(detailEl);
		const early = {
			runs: newestFirst(historyEntries.map((entry) => historyRun(entry, null))),
			titles: /* @__PURE__ */ new Map(),
			loading: true
		};
		const names = renderTrialNames(early);
		const all = renderAllRuns(early);
		names.setAttribute("aria-busy", "true");
		all.setAttribute("aria-busy", "true");
		all.insertBefore(loadingSlot("Loading evaluator marks…", "history-loading", false), all.children[1] || null);
		detailEl.appendChild(names);
		detailEl.appendChild(all);
		const data = await loadHistory();
		await printableRuns();
		if (!names.isConnected || !all.isConnected) return;
		const oldInput = all.querySelector("input[type=search]");
		const query = oldInput === null ? "" : oldInput.value;
		const focused = oldInput !== null && document.activeElement === oldInput;
		const fullNames = renderTrialNames(data);
		const fullAll = renderAllRuns(data);
		names.replaceWith(fullNames);
		all.replaceWith(fullAll);
		const input = fullAll.querySelector("input[type=search]");
		if (input !== null && query !== "") {
			input.value = query;
			input.dispatchEvent(new Event("input"));
		}
		if (input !== null && focused) input.focus();
		document.documentElement.dataset.historyReady = "true";
	}
	var findingsCache = /* @__PURE__ */ new Map();
	async function storedFindings(entry, run) {
		if (run === null) return null;
		const loads = [];
		for (const evaluator of run.evaluators || []) for (const artifact of files.evaluatorResults(run, evaluator && evaluator.id)) try {
			const response = await fetch(files.artifactUrl(entry, artifact), { cache: "no-store" });
			if (!response.ok) throw new Error("HTTP " + response.status);
			loads.push({
				findings: evaluatorCard(evaluator, await response.json()).findings.length,
				loaded: true
			});
		} catch {
			loads.push({
				findings: 0,
				loaded: false
			});
		}
		if (loads.length === 0) return 0;
		const counted = countedFindings(loads);
		return counted.loaded ? counted.findings : null;
	}
	function findingsFor(id) {
		let cached = findingsCache.get(id);
		if (!cached) {
			const item = historyItems.find((candidate) => candidate.id === id);
			cached = item ? storedFindings(item.entry, item.run) : Promise.resolve(null);
			findingsCache.set(id, cached);
		}
		return cached;
	}
	function findingsText(count) {
		return count === 1 ? "1 finding" : String(count) + " findings";
	}
	function compareStat(label, value, sub) {
		const stat = document.createElement("div");
		stat.className = "compare-stat";
		addText(stat, "compare-stat-label", label);
		const shown = document.createElement("p");
		shown.className = "compare-stat-value";
		if (typeof value === "string") shown.textContent = value;
		else shown.appendChild(value);
		stat.appendChild(shown);
		if (sub !== null) addText(stat, "compare-stat-sub", sub);
		return stat;
	}
	function subHeading(text) {
		const heading = document.createElement("h3");
		heading.className = "compare-subhead";
		heading.textContent = text;
		return heading;
	}
	function trendSvg(points, measure) {
		const width = 320;
		const height = 96;
		const pad = 8;
		const svg = document.createElementNS(SVG_NS, "svg");
		svg.setAttribute("viewBox", "0 0 320 96");
		svg.setAttribute("class", "trend-svg");
		svg.setAttribute("role", "img");
		const values = points.map((point) => point.value).filter((value) => value !== null);
		const label = measure === "trial-time" ? "Trial time" : "Findings";
		const described = points.map((point) => point.value === null ? "not recorded" : measure === "trial-time" ? durationText(point.value) : String(point.value));
		svg.setAttribute("aria-label", label + " per run, oldest to latest: " + described.join(", ") + ".");
		if (values.length === 0) return svg;
		const low = Math.min(...values);
		const high = Math.max(...values);
		const step = points.length > 1 ? 304 / (points.length - 1) : 0;
		const x = (index) => points.length > 1 ? pad + index * step : width / 2;
		const y = (value) => high === low ? height / 2 : 88 - (value - low) / (high - low) * 80;
		let segment = [];
		const flush = () => {
			if (segment.length > 1) {
				const line = document.createElementNS(SVG_NS, "polyline");
				line.setAttribute("points", segment.join(" "));
				line.setAttribute("class", "trend-line");
				svg.appendChild(line);
			}
			segment = [];
		};
		points.forEach((point, index) => {
			if (point.value === null) {
				flush();
				return;
			}
			segment.push(x(index).toFixed(1) + "," + y(point.value).toFixed(1));
		});
		flush();
		points.forEach((point, index) => {
			if (point.value === null) return;
			const dot = document.createElementNS(SVG_NS, "circle");
			dot.setAttribute("cx", x(index).toFixed(1));
			dot.setAttribute("cy", y(point.value).toFixed(1));
			dot.setAttribute("r", index === points.length - 1 ? "4" : "3");
			const kind = point.failed ? "trend-dot is-failed" : index === points.length - 1 ? "trend-dot is-latest" : "trend-dot";
			dot.setAttribute("class", kind);
			svg.appendChild(dot);
		});
		return svg;
	}
	function renderTrend(rows) {
		const block = document.createElement("div");
		block.className = "compare-trend";
		const top = document.createElement("div");
		top.className = "compare-trend-top";
		top.appendChild(subHeading("Trend"));
		const toggle = document.createElement("div");
		toggle.className = "trend-toggle";
		toggle.setAttribute("role", "group");
		toggle.setAttribute("aria-label", "Trend measure");
		top.appendChild(toggle);
		block.appendChild(top);
		const chart = document.createElement("div");
		chart.className = "trend-chart";
		block.appendChild(chart);
		const caption = document.createElement("p");
		caption.className = "trend-caption";
		block.appendChild(caption);
		const buttons = [];
		const measures = [["trial-time", "Trial time"], ["findings", "Findings"]];
		function show(measure) {
			for (const button of buttons) button.setAttribute("aria-pressed", button.dataset.measure === measure ? "true" : "false");
			while (chart.firstChild) chart.removeChild(chart.firstChild);
			const points = trendPoints(rows, measure);
			chart.appendChild(trendSvg(points, measure));
			caption.textContent = (measure === "trial-time" ? "Trial time" : "Findings") + " per run, oldest → latest. Red dots are runs whose stored verdict is FAIL.";
		}
		for (const [measure, label] of measures) {
			const button = document.createElement("button");
			button.type = "button";
			button.className = "trend-option";
			button.dataset.measure = measure;
			button.textContent = label;
			button.addEventListener("click", () => show(measure));
			buttons.push(button);
			toggle.appendChild(button);
		}
		show("trial-time");
		return block;
	}
	function renderFailureReasons() {
		const block = document.createElement("div");
		block.className = "compare-reasons";
		block.appendChild(subHeading("Most common failure reasons"));
		addText(block, "compare-empty", "Not stored yet. The results have no failure-reason field, so there is nothing to count.");
		return block;
	}
	function variantLine(rows) {
		const summary = compareSummary(rows, storedDayText);
		const parts = [];
		if (summary.passPercent !== null) parts.push(String(summary.passPercent) + "% PASS");
		const medianText = durationText(summary.medianSeconds);
		if (medianText !== null) parts.push("median " + medianText);
		return parts.join(" · ");
	}
	function renderVariants(trial, allRows) {
		const variants = repeatVariants(trial, [...allRows.keys()]);
		if (variants.length === 0) return null;
		const row = document.createElement("div");
		row.className = "compare-variants";
		addText(row, "compare-subhead", "Repeat variants");
		const list = document.createElement("ul");
		list.className = "variant-list";
		for (const name of [...variants, trial].sort()) {
			const item = document.createElement("li");
			const rows = allRows.get(name) || [];
			const chip = scenarioLabel(name).chip || scenarioLabel(name).words;
			if (name === trial) {
				const here = document.createElement("strong");
				here.textContent = chip;
				here.title = name;
				item.appendChild(here);
				item.appendChild(document.createTextNode(" · " + variantLine(rows) + " · this page"));
			} else {
				const link = document.createElement("a");
				link.href = compareHref(name);
				link.textContent = "Compare " + chip + " runs";
				link.title = name;
				link.setAttribute("aria-label", "Compare runs of " + scenarioText(name));
				item.appendChild(link);
				item.appendChild(document.createTextNode(" · " + variantLine(rows)));
			}
			list.appendChild(item);
		}
		row.appendChild(list);
		return row;
	}
	function renderCompareSummary(trial, rows, allRows) {
		const summary = compareSummary(rows, storedDayText);
		const section = sectionCard("Summary of " + runCountText(summary.runs));
		section.classList.add("compare-summary");
		const name = document.createElement("p");
		name.className = "compare-name";
		name.appendChild(scenarioNode(trial));
		section.appendChild(name);
		const capped = cappedNote();
		if (capped !== null) section.appendChild(capped);
		addText(section, "compare-span", (summary.firstDay === null ? "" : summary.firstDay === summary.lastDay ? summary.firstDay + " · " : summary.firstDay + " to " + summary.lastDay + " · ") + "runs ordered by start time");
		const stats = document.createElement("div");
		stats.className = "compare-stats";
		stats.appendChild(compareStat("Pass rate", summary.passPercent === null ? "—" : String(summary.passPercent) + "%", String(summary.passed) + " of " + runCountText(summary.runs) + " stored PASS"));
		const medianText = durationText(summary.medianSeconds);
		let rangeText = null;
		if (summary.minSeconds !== null && summary.maxSeconds !== null) {
			rangeText = "range " + durationText(summary.minSeconds) + " to " + durationText(summary.maxSeconds);
			if (summary.timed < summary.runs) rangeText += " · " + String(summary.timed) + " of " + String(summary.runs) + " runs timed";
		}
		stats.appendChild(compareStat("Trial time, median", medianText ?? "Not recorded", rangeText ?? "No run stores both times"));
		if (summary.latest !== null) {
			const latest = summary.latest;
			const value = document.createElement("a");
			value.href = runHref(latest.id);
			value.setAttribute("aria-label", "Latest run report, stored verdict " + (latest.verdict || "UNKNOWN"));
			value.appendChild(badge(latest.verdict));
			const bits = [runDates(allRows.get(trial) || []).get(latest.id)?.label ?? null];
			bits.push(latest.findings === null ? "findings not read" : findingsText(latest.findings));
			stats.appendChild(compareStat("Latest run", value, bits.filter(Boolean).join(" · ")));
		}
		let findingsSub = "in " + runCountText(summary.runsWithFindings);
		if (summary.findingsRuns < summary.runs) findingsSub += " · " + String(summary.runs - summary.findingsRuns) + " not read";
		stats.appendChild(compareStat("Findings, all runs", String(summary.findings), findingsSub));
		section.appendChild(stats);
		const middle = document.createElement("div");
		middle.className = "compare-middle";
		middle.appendChild(renderFailureReasons());
		middle.appendChild(renderTrend(rows));
		section.appendChild(middle);
		const variants = renderVariants(trial, allRows);
		if (variants !== null) section.appendChild(variants);
		return section;
	}
	function renderCompareTable(rows, titles) {
		const dates = runDates(rows);
		const section = sectionCard("Results, one row per run");
		section.classList.add("compare-results");
		const heading = section.querySelector("h2");
		heading.id = "compare-results-heading";
		const evaluatorIds = markOrder(rows.map((row) => ({
			...row,
			completedAt: null
		})));
		const columns = [
			{
				label: "Run",
				key: "run",
				className: "col-run"
			},
			{
				label: "Started",
				key: "started",
				className: "col-started"
			},
			{
				label: "Trial time",
				key: "trial-time",
				className: "col-num"
			},
			...evaluatorIds.map((id) => ({
				label: titles.get(id) || id,
				key: "evaluator:" + id,
				className: "col-mark"
			})),
			{
				label: "Findings",
				key: "findings",
				className: "col-num"
			},
			{
				label: "Failure reason",
				key: null,
				className: "col-reason"
			}
		];
		const scroll = document.createElement("div");
		scroll.className = "table-scroll";
		scroll.tabIndex = 0;
		scroll.setAttribute("role", "region");
		scroll.setAttribute("aria-label", "Results table, one row per run. Scrolls sideways on narrow screens.");
		const table = document.createElement("table");
		table.className = "compare-table";
		const head = document.createElement("thead");
		const headRow = document.createElement("tr");
		const headCells = [];
		head.appendChild(headRow);
		table.appendChild(head);
		const body = document.createElement("tbody");
		table.appendChild(body);
		scroll.appendChild(table);
		section.appendChild(scroll);
		const note = document.createElement("p");
		note.className = "compare-note";
		section.appendChild(note);
		let sortKey = "run";
		let direction = "descending";
		function fill() {
			for (const { th, column } of headCells) {
				if (column.key === sortKey) th.setAttribute("aria-sort", direction);
				else th.removeAttribute("aria-sort");
				const arrow = th.querySelector(".sort-arrow");
				if (arrow) arrow.textContent = column.key === sortKey ? direction === "ascending" ? "↑" : "↓" : "";
			}
			while (body.firstChild) body.removeChild(body.firstChild);
			for (const row of sortRows(rows, sortKey, direction)) {
				const tr = document.createElement("tr");
				if (row.verdict === "FAIL") tr.className = "is-failed";
				const run = document.createElement("td");
				run.className = "col-run";
				const link = document.createElement("a");
				link.href = runHref(row.id);
				const dated = dates.get(row.id);
				link.title = row.id;
				link.textContent = dated === void 0 ? "Run (time not recorded)" : dated.label;
				run.appendChild(link);
				tr.appendChild(run);
				const started = document.createElement("td");
				started.className = "col-started";
				const shown = storedTimeText(row.startedAt);
				if (shown === null) {
					started.textContent = "Not recorded";
					started.classList.add("is-missing");
				} else appendStoredTime(started, shown.text, shown.datetime);
				tr.appendChild(started);
				const time = document.createElement("td");
				time.className = "col-num";
				const timeText = durationText(row.trialSeconds);
				time.textContent = timeText ?? "Not recorded";
				if (timeText === null) time.classList.add("is-missing");
				tr.appendChild(time);
				for (const id of evaluatorIds) {
					const cell = document.createElement("td");
					cell.className = "col-mark";
					const mark = (row.marks || []).find((item) => item.id === id);
					if (mark) cell.appendChild(historyMark(mark.verdict, (titles.get(id) || id) + ": " + (mark.verdict || "UNKNOWN")));
					else {
						cell.textContent = "—";
						cell.classList.add("is-missing");
					}
					tr.appendChild(cell);
				}
				const findings = document.createElement("td");
				findings.className = "col-num";
				if (row.findings === null) {
					findings.textContent = "Not read";
					findings.classList.add("is-missing");
				} else {
					findings.textContent = String(row.findings);
					if (row.findings > 0) findings.classList.add("has-findings");
				}
				tr.appendChild(findings);
				const reason = document.createElement("td");
				reason.className = "col-reason is-missing";
				reason.textContent = "Not stored";
				tr.appendChild(reason);
				body.appendChild(tr);
			}
			const column = columns.find((item) => item.key === sortKey);
			const order = sortKey === "run" ? direction === "descending" ? "Sorted by run, newest first." : "Sorted by run, oldest first." : "Sorted by " + (column ? column.label.toLowerCase() : sortKey) + ", " + direction + ".";
			note.textContent = order + " Choose a heading to sort. Hover a run for its id. The results store no failure reason, so that column is empty.";
		}
		for (const column of columns) {
			const th = document.createElement("th");
			th.scope = "col";
			th.className = column.className;
			if (column.key === null) th.textContent = column.label;
			else {
				const button = document.createElement("button");
				button.type = "button";
				button.className = "sort-button";
				button.textContent = column.label;
				const arrow = document.createElement("span");
				arrow.className = "sort-arrow";
				arrow.setAttribute("aria-hidden", "true");
				button.appendChild(arrow);
				const key = column.key;
				button.addEventListener("click", () => {
					if (sortKey === key) direction = direction === "ascending" ? "descending" : "ascending";
					else {
						sortKey = key;
						direction = key === "run" || key === "started" ? "descending" : "ascending";
					}
					fill();
				});
				th.appendChild(button);
			}
			headRow.appendChild(th);
			headCells.push({
				th,
				column
			});
		}
		fill();
		return section;
	}
	async function renderCompare(trial) {
		showDetailMessage("Loading runs…");
		const data = await loadHistory();
		const byName = /* @__PURE__ */ new Map();
		for (const run of data.runs) {
			if (run.trial === null) continue;
			const list = byName.get(run.trial) || [];
			list.push(run);
			byName.set(run.trial, list);
		}
		if (!byName.get(trial)) {
			clear(detailEl);
			const note = document.createElement("p");
			note.className = "card card-note";
			note.appendChild(document.createTextNode("index.json lists no runs with the trial name " + trial + ". "));
			const back = document.createElement("a");
			back.href = "#history";
			back.textContent = "Back to run history";
			note.appendChild(back);
			detailEl.appendChild(note);
			return;
		}
		const allRows = /* @__PURE__ */ new Map();
		const variants = repeatVariants(trial, [...byName.keys()]);
		for (const name of [trial, ...variants]) {
			const runs = byName.get(name) || [];
			const rows = await Promise.all(runs.map(async (run) => compareRow(run, await findingsFor(run.id))));
			allRows.set(name, rows);
		}
		const rows = allRows.get(trial);
		clear(detailEl);
		detailEl.appendChild(renderCompareSummary(trial, rows, allRows));
		detailEl.appendChild(renderCompareTable(rows, data.titles));
	}
	async function renderSimilarRuns(entry, run) {
		const trial = run && run.trial && typeof run.trial.name === "string" && run.trial.name !== "" ? run.trial.name : null;
		const id = typeof entry.id === "string" && entry.id !== "" ? entry.id : null;
		if (historyEntries.length < 2 || trial === null || id === null) return null;
		try {
			const data = await loadHistory();
			const byName = /* @__PURE__ */ new Map();
			for (const item of data.runs) if (item.trial !== null) {
				const group = byName.get(item.trial) || [];
				group.push(item);
				byName.set(item.trial, group);
			}
			if ((byName.get(trial) || []).length < 2) return null;
			const rowsFor = async function(name) {
				const group = byName.get(name) || [];
				return Promise.all(group.map(async (item) => compareRow(item, await findingsFor(item.id))));
			};
			const view = similarView(await rowsFor(trial), id);
			if (view === null) return null;
			const datesByName = /* @__PURE__ */ new Map();
			const datesOf = (name) => {
				let found = datesByName.get(name);
				if (found === void 0) {
					found = runDates(byName.get(name) || []);
					datesByName.set(name, found);
				}
				return found;
			};
			const dayOf = (row, name = trial) => {
				const found = datesOf(name).get(row.id);
				return found === void 0 || found.short === "time not recorded" ? null : found.short;
			};
			const labelOf = (row, name = trial) => {
				const found = datesOf(name).get(row.id);
				return found === void 0 ? "Run (time not recorded)" : found.label;
			};
			const markLabel = (row) => {
				return (row.marks === null ? [] : row.marks).map((mark) => (data.titles.get(mark.id) || mark.id) + " " + (mark.verdict || "UNKNOWN")).join(", ");
			};
			const runLink = (row, text, name = trial) => {
				const link = document.createElement("a");
				link.href = runHref(row.id);
				link.textContent = text;
				link.title = labelOf(row, name);
				return link;
			};
			const dayText = (row, name = trial) => dayOf(row, name) || "time not recorded";
			const phrase = (row, name = trial) => {
				const text = labelOf(row, name);
				return text.charAt(0).toLowerCase() + text.slice(1);
			};
			const card = sectionCard("Similar runs");
			card.classList.add("similar-runs");
			const line = document.createElement("p");
			line.className = "sim-line";
			const ownLabel = scenarioLabel(trial);
			line.appendChild(document.createTextNode((view.later === null ? "This is the latest of the " : "This is one of the ") + String(view.total) + " runs stored for this scenario "));
			if (ownLabel.chip !== null) {
				const chip = document.createElement("span");
				chip.className = "repeat-chip";
				chip.textContent = ownLabel.chip;
				chip.title = "Repeat suffix " + trialNameParts(trial).suffix + " in the trial name";
				line.appendChild(chip);
			}
			line.appendChild(document.createTextNode("."));
			if (view.later !== null) {
				line.appendChild(document.createTextNode(" " + (view.later.count === 1 ? "1 later run is stored: the " : String(view.later.count) + " later runs are stored; the latest is the ")));
				line.appendChild(runLink(view.later.latest, phrase(view.later.latest)));
				line.appendChild(document.createTextNode(" "));
				line.appendChild(badge(view.later.latest.verdict));
				line.appendChild(document.createTextNode("."));
			}
			card.appendChild(line);
			const capped = cappedNote();
			if (capped !== null) card.appendChild(capped);
			const table = document.createElement("table");
			table.className = "meta-table sim-table";
			const findings = document.createElement("span");
			if (view.findings.now === null) findings.appendChild(document.createTextNode("Findings not read for this run"));
			else {
				findings.appendChild(document.createTextNode(findingsText(view.findings.now) + " now"));
				if (view.previous !== null) {
					findings.appendChild(document.createTextNode(", "));
					findings.appendChild(document.createTextNode(view.previous.findings === null ? "not read in the " : String(view.previous.findings) + " in the "));
					findings.appendChild(runLink(view.previous, "previous run"));
					findings.appendChild(document.createTextNode(" (" + dayText(view.previous) + ", "));
					findings.appendChild(badge(view.previous.verdict));
					findings.appendChild(document.createTextNode(")"));
					if (view.findings.delta !== null) {
						const delta = document.createElement("strong");
						delta.className = "sim-delta";
						delta.textContent = deltaText(view.findings.delta);
						findings.appendChild(document.createTextNode(": "));
						findings.appendChild(delta);
					}
				}
			}
			addRow(table, "Findings", findings);
			const ownTime = durationText(view.duration.nowSeconds);
			const spent = document.createElement("span");
			spent.appendChild(document.createTextNode(ownTime === null ? "Time not recorded" : ownTime));
			const median = durationText(view.duration.earlierMedianSeconds);
			if (median !== null) {
				const note = document.createElement("span");
				note.className = "sim-muted";
				note.textContent = " · " + earlierTimeText(view.duration.earlierTimed, view.duration.earlierRuns, median);
				spent.appendChild(note);
			}
			addRow(table, "Duration", spent);
			for (const name of repeatVariants(trial, [...byName.keys()])) {
				const sibling = document.createElement("span");
				const link = document.createElement("a");
				link.href = compareHref(name);
				link.textContent = "Compare the " + (scenarioLabel(name).chip || "other") + " variant";
				link.title = name;
				link.setAttribute("aria-label", "Compare runs of " + scenarioText(name));
				sibling.appendChild(link);
				const near = closestEarlier(await rowsFor(name), id);
				if (near === null) sibling.appendChild(document.createTextNode(" · no earlier run"));
				else {
					sibling.appendChild(document.createTextNode(" · closest earlier is the "));
					sibling.appendChild(runLink(near, phrase(near, name), name));
					sibling.appendChild(document.createTextNode(" "));
					sibling.appendChild(badge(near.verdict));
					sibling.appendChild(document.createTextNode(near.findings === null ? " findings not read" : " " + findingsText(near.findings)));
				}
				addRow(table, "Sibling variant", sibling);
			}
			card.appendChild(table);
			const label = document.createElement("p");
			label.className = "sim-label";
			label.textContent = "All " + String(view.total) + " runs, latest first";
			card.appendChild(label);
			const strip = document.createElement("ul");
			strip.className = "sim-strip";
			for (let index = 0; index < view.tiles.length; index += 1) {
				const row = view.tiles[index];
				const here = row.id.toLowerCase() === id.toLowerCase();
				const item = document.createElement("li");
				const tile = document.createElement(here ? "span" : "a");
				tile.className = "sim-tile" + (row.verdict === "FAIL" ? " is-fail" : "") + (here ? " is-this" : "");
				const tag = here ? "This run" : index === 0 ? "Latest" : "";
				if (tile instanceof HTMLAnchorElement) tile.href = runHref(row.id);
				else tile.setAttribute("aria-current", "true");
				const spoken = (tag !== "" ? tag + ", " : "") + labelOf(row) + ", " + (row.verdict || "UNKNOWN") + (markLabel(row) === "" ? "" : ", " + markLabel(row)) + (row.findings === null ? ", findings not read" : ", " + findingsText(row.findings));
				tile.setAttribute("aria-label", spoken);
				const tagEl = document.createElement("span");
				tagEl.className = "sim-tag";
				tagEl.setAttribute("aria-hidden", "true");
				tagEl.textContent = tag;
				const date = document.createElement("span");
				date.className = "sim-date";
				date.setAttribute("aria-hidden", "true");
				date.textContent = dayOf(row) || "No time";
				const marks = document.createElement("span");
				marks.className = "sim-marks";
				marks.setAttribute("aria-hidden", "true");
				for (const mark of row.marks || []) {
					const pip = document.createElement("span");
					pip.className = "mini eval-pip " + verdictPipClass(mark.verdict);
					pip.appendChild(pipGlyph(mark.verdict));
					marks.appendChild(pip);
				}
				const count = document.createElement("span");
				count.className = "sim-f";
				count.setAttribute("aria-hidden", "true");
				count.textContent = row.findings === null ? "not read" : row.findings === 0 ? "no findings" : findingsText(row.findings);
				tile.appendChild(tagEl);
				tile.appendChild(date);
				tile.appendChild(marks);
				tile.appendChild(count);
				item.appendChild(tile);
				strip.appendChild(item);
			}
			card.appendChild(strip);
			if (view.tilesHidden > 0) addText(card, "sim-more", String(view.tilesHidden) + " older runs are on the compare page.");
			const more = document.createElement("p");
			more.className = "sim-link";
			const all = document.createElement("a");
			all.href = compareHref(trial);
			all.textContent = "Compare all " + String(view.total) + " runs";
			all.title = trial;
			more.appendChild(all);
			card.appendChild(more);
			return card;
		} catch {
			return null;
		}
	}
	async function showRoute() {
		const route = parseRoute(window.location.hash);
		if (route.view === "run") {
			setHeader("run");
			const entry = historyEntries.find((item) => item && item.id === route.id);
			if (!entry) {
				showDetailMessage("index.json lists no run with the id " + route.id + ".");
				return;
			}
			await loadRun(entry, null);
			window.scrollTo(0, 0);
			return;
		}
		if (route.view === "compare") {
			setHeader("compare");
			await renderCompare(route.trial);
			window.scrollTo(0, 0);
			return;
		}
		setHeader("history");
		await renderHistory();
	}
	async function init() {
		try {
			const response = await fetch("index.json", { cache: "no-store" });
			if (!response.ok) throw new Error("HTTP " + response.status);
			const index = await response.json();
			const runs = files.listEntries(index);
			if (runs.length === 0) {
				statusEl.hidden = false;
				statusEl.textContent = "No runs listed in index.json.";
				return;
			}
			statusEl.textContent = "";
			statusEl.hidden = true;
			if (runs.length > 1) {
				historyEntries = runs;
				historyLimit = historyCap(index);
				window.addEventListener("hashchange", function(event) {
					if (window.location.hash === "#evidence" && revealFiles()) {
						history.replaceState(null, "", new URL(event.oldURL).hash || "#");
						return;
					}
					showRoute();
				});
				await showRoute();
				return;
			}
			switchEl.hidden = runs.length < 2;
			window.addEventListener("hashchange", function() {
				if (window.location.hash === "#evidence") revealFiles();
			});
			runs.forEach(function(entry, idx) {
				const li = document.createElement("li");
				const button = document.createElement("button");
				button.type = "button";
				button.className = "run-button";
				button.appendChild(runButtonLabel(entry));
				button.appendChild(badge(entry.verdict));
				button.addEventListener("click", function() {
					loadRun(entry, button);
				});
				li.appendChild(button);
				listEl.appendChild(li);
				if (idx === 0) loadRun(entry, button).then(function() {
					if (window.location.hash === "#evidence") revealFiles();
				});
			});
		} catch (err) {
			statusEl.hidden = false;
			statusEl.textContent = "Cannot load index.json: " + err.message;
		}
	}
	init();
})();
