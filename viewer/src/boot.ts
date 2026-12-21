// SPDX-License-Identifier: Apache-2.0
// Fast first-card bootstrap bundled into run-files.js so initial layout and
// loading placeholders render from prefetched index.json / run.json before
// app.js finishes downloading on slow connections.
import { compareRow, compareSummary, repeatVariants, sortRows, type CompareRow, type SortDirection, type SortKey } from "./compare";
import { relativeTime, runDates, scenarioLabel, scenarioText, type RunDate } from "./friendly";
import { dayGroups, filterRuns, historyCap, historyCountText, historyRun, newestFirst, parseRoute, runCountText, runHref, trialNameParts, trialNames, type HistoryRun } from "./history";
import { openingTime, openingTitle } from "./opening";
import { entryProblem, listEntries, manifestUrl } from "./run-files";
import { originalAutomatedVerdict } from "./participation";
import { storedClockText, storedDayText, storedTimeText } from "./time";

export interface BootRunResult {
  route: "run";
  hash: string;
  entryId: string;
  entry: any;
  run: any;
  stored: string;
  summaryCard: HTMLElement;
  tailSlots: HTMLElement[];
}
export interface BootHistoryResult {
  route: "history";
  hash: string;
  namesCard: HTMLElement;
  allCard: HTMLElement;
  historyState: { failed: boolean };
}
export interface BootCompareResult {
  route: "compare";
  hash: string;
  trial: string;
  summaryCard: HTMLElement;
  tableCard: HTMLElement;
  sortState: { key: SortKey; direction: SortDirection };
  trendState: { measure: "trial-time" | "findings" };
  compareState: { failed: boolean };
}
export type BootResult = BootRunResult | BootHistoryResult | BootCompareResult;

interface BootWindow extends Window {
  __lpAppStarted?: boolean;
  __lpIndex?: Promise<any>;
  __lpRunUrl?: string;
  __lpRunText?: Promise<string>;
  __lpOrigHeader?: { title: string; subtitle: string };
  __lpBootResult?: BootResult;
}

const HISTORY_TITLE = "Run history";
const HISTORY_SUB = "Every run these results hold, newest first, across scenarios. Find a run here, or pick a scenario to compare its runs.";
const COMPARE_TITLE = "Compare runs";
const COMPARE_SUB = "Past runs of one scenario, side by side. Runs of the same scenario are similar runs; a \u00d710 or \u00d720 chip tells repeat variants apart.";

function mk<K extends keyof HTMLElementTagNameMap>(tag: K, cls?: string, text?: string | null): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

function sectionCard(title: string, cls?: string): HTMLElement {
  const s = mk("section", cls ? "card " + cls : "card");
  s.appendChild(mk("h2", undefined, title));
  return s;
}

function badge(v: string | null | undefined): HTMLSpanElement {
  const span = document.createElement("span");
  const known = v !== null && v !== undefined && ["PASS", "FAIL", "INCONCLUSIVE", "NONE"].includes(v);
  const safe = known ? v : "INCONCLUSIVE";
  span.className = "badge badge-" + safe;
  span.textContent = v || "UNKNOWN";
  return span;
}

function loadingSlot(text: string, cls: string, card = true): HTMLElement {
  const slot = mk("div", (card ? "card " : "") + "loading-slot " + cls);
  slot.setAttribute("aria-busy", "true");
  const inner = mk("div", "loading-inner");
  const spin = mk("span", "spinner");
  spin.setAttribute("aria-hidden", "true");
  const note = mk("p", "loading-note", text);
  note.setAttribute("role", "status");
  inner.append(spin, note);
  slot.appendChild(inner);
  return slot;
}

function appendTime(parent: HTMLElement, text: string, dt: string | null): void {
  const h = mk("span", "stored-time");
  if (dt === null) h.textContent = text;
  else {
    const t = mk("time", undefined, text);
    t.dateTime = dt;
    t.title = dt;
    h.appendChild(t);
  }
  parent.appendChild(h);
}

function scenarioNode(trial: string): HTMLSpanElement {
  const l = scenarioLabel(trial);
  const w = mk("span", "trial-name scenario-name");
  w.title = trial;
  w.appendChild(document.createTextNode(l.words));
  if (l.chip !== null) {
    const chip = mk("span", "repeat-chip", l.chip);
    chip.title = "Repeat suffix " + (trialNameParts(trial).suffix || "") + " in the trial name";
    w.append(document.createTextNode(" "), chip);
  }
  return w;
}

function setHeader(win: BootWindow, view: "history" | "run" | "compare", h1: HTMLElement | null, sub: HTMLElement | null, nav: HTMLElement | null): void {
  const orig = win.__lpOrigHeader || { title: h1?.textContent || "", subtitle: sub?.textContent || "" };
  win.__lpOrigHeader = orig;
  const heading = view === "history" ? HISTORY_TITLE : view === "compare" ? COMPARE_TITLE : orig.title;
  if (h1) h1.textContent = heading;
  if (sub) sub.textContent = view === "history" ? HISTORY_SUB : view === "compare" ? COMPARE_SUB : orig.subtitle;
  document.title = view === "run" ? orig.title : heading + " \u00b7 Living Proof Labs";
  if (!nav) return;
  for (const el of nav.querySelectorAll(".history-crumb")) el.remove();
  const crumb = (txt: string, href: string | null) => {
    const sep = mk("span", "site-nav-sep history-crumb", "/");
    sep.setAttribute("aria-hidden", "true");
    nav.appendChild(sep);
    if (href === null) {
      const here = mk("span", "site-nav-here history-crumb", txt);
      here.setAttribute("aria-current", "page");
      nav.appendChild(here);
    } else {
      const a = mk("a", "history-crumb", txt);
      a.href = href;
      nav.appendChild(a);
    }
  };
  if (view === "history") crumb(HISTORY_TITLE, null);
  else {
    crumb(HISTORY_TITLE, "#history");
    if (view === "compare") crumb("Compare", null);
  }
}

function renderRunHero(entry: any, run: any): HTMLElement {
  const summary = sectionCard("Summary");
  summary.setAttribute("aria-labelledby", "summary-title");
  summary.querySelector("h2")!.id = "summary-title";
  const head = mk("div", "summary-head");
  const who = mk("div");
  const trialName = run?.trial && typeof run.trial.name === "string" && run.trial.name !== "" ? run.trial.name : null;
  const sc = trialName === null ? null : scenarioLabel(trialName);
  const title = mk("h3", "run-title", sc ? sc.words : openingTitle(run) || entry.id || entry.trial || "Run");
  title.id = "opening-title";
  if (trialName !== null) title.title = trialName;
  const line = mk("p", "run-time run-meta");
  if (sc?.chip !== null && sc?.chip !== undefined) {
    const chip = mk("span", "repeat-chip", sc.chip);
    chip.title = "Repeat suffix " + (trialNameParts(trialName!).suffix || "") + " in the trial name";
    line.appendChild(chip);
  }
  const shown = openingTime(run?.started_at);
  if (shown.missing || shown.shown === null) {
    line.className = "run-time is-missing";
    line.appendChild(mk("span", undefined, "Time not recorded"));
  } else {
    const holder = mk("span");
    const rel = shown.shown.datetime ? relativeTime(shown.shown.datetime, Date.now()) : null;
    if (rel !== null) holder.appendChild(mk("span", "run-relative", rel + " \u00b7 "));
    appendTime(holder, shown.shown.text, shown.shown.datetime);
    line.appendChild(holder);
  }
  who.append(title, line);
  const verdict = mk("div", "summary-verdict");
  verdict.append(mk("p", "verdict-label", "Run verdict"), badge(run?.verdict));
  const automated = originalAutomatedVerdict(run);
  if (automated !== null) {
    const note = mk("p", "automated-verdict");
    note.append(document.createTextNode("Automated verdict: "), badge(automated));
    verdict.appendChild(note);
  }
  head.append(who, verdict);
  summary.appendChild(head);
  if ((run.evaluators || []).length > 0) summary.appendChild(loadingSlot("Loading evaluators\u2026", "evaluators-loading", false));
  return summary;
}

function renderBootHistory(entries: any[], limit: number | null, detailEl: HTMLElement): { namesCard: HTMLElement; allCard: HTMLElement; historyState: { failed: boolean } } {
  const runs = newestFirst(entries.map((e) => historyRun(e, null)));
  const historyState = { failed: false };
  const datesByTrial = new Map<string, Map<string, RunDate>>();
  const datesFor = (t: string) => {
    let f = datesByTrial.get(t);
    if (!f) {
      f = runDates(runs.filter((r) => r.trial === t));
      datesByTrial.set(t, f);
    }
    return f;
  };
  const namesCard = sectionCard("Scenarios", "history-names");
  namesCard.setAttribute("aria-busy", "true");
  const shown = trialNames(runs);
  const daysList = runs.map((r) => storedDayText(r.startedAt)).filter((d) => d !== null) as string[];
  let spanText = historyCountText(runs.length, limit);
  if (daysList.length > 0) spanText += daysList[0] === daysList[daysList.length - 1] ? ", " + daysList[0] : ", " + daysList[daysList.length - 1] + " to " + daysList[0];
  namesCard.appendChild(mk("p", "history-span", spanText));
  const list = mk("ul", "trial-names");
  for (const item of shown) {
    const row = mk("li", "trial-name-row");
    const cell = mk("div", "trial-name-cell");
    const latestDay = storedDayText(item.latest.startedAt);
    cell.append(scenarioNode(item.name), mk("span", "trial-meta", runCountText(item.count) + (latestDay ? " \u00b7 latest " + latestDay : "")));
    const marks = mk("span", "history-marks is-loading");
    marks.setAttribute("aria-hidden", "true");
    marks.setAttribute("aria-label", "Latest run");
    marks.setAttribute("role", "group");
    marks.append(mk("span", "mark-skeleton"), mk("span", "mark-skeleton"));
    const a = mk("a", "compare-link", "Compare runs");
    a.href = "#compare=" + encodeURIComponent(item.name);
    a.title = item.name;
    a.setAttribute("aria-label", "Compare runs of " + scenarioText(item.name));
    row.append(cell, marks, a);
    list.appendChild(row);
  }
  namesCard.appendChild(list);

  const allCard = sectionCard("All runs, newest first", "history-runs");
  allCard.setAttribute("aria-busy", "true");
  const find = mk("div", "history-find");
  const lbl = mk("label", undefined, "Find a run");
  lbl.htmlFor = "history-filter";
  const input = mk("input");
  input.type = "search";
  input.id = "history-filter";
  const sample = shown.slice(-1)[0];
  input.placeholder = "Scenario, e.g. " + (sample ? scenarioLabel(sample.name).words.toLowerCase() : "out and back");
  input.autocomplete = "off";
  const count = mk("output", "history-count");
  count.htmlFor.add("history-filter");
  count.setAttribute("aria-live", "polite");
  find.append(lbl, input, count);
  const days = mk("div", "history-days");
  allCard.append(find, loadingSlot("Loading evaluator marks\u2026", "history-loading", false), days);
  allCard.insertBefore(allCard.children[2], find);

  const draw = () => {
    while (days.firstChild) days.removeChild(days.firstChild);
    const visible = filterRuns(runs, input.value);
    count.textContent = input.value.trim() === "" ? historyCountText(visible.length, limit) : runCountText(visible.length);
    if (visible.length === 0) {
      days.appendChild(mk("p", "history-empty", "No runs match \u201c" + input.value.trim() + "\u201d."));
      return;
    }
    for (const g of dayGroups(visible, storedDayText)) {
      days.appendChild(mk("h3", "history-day", g.day === null ? "Time not recorded" : g.day));
      const ul = mk("ul", "history-list");
      for (const r of g.runs) {
        const li = mk("li", "history-row");
        const ct = storedClockText(r.startedAt);
        let clk: HTMLElement;
        if (r.startedAt === null || ct === null) {
          clk = mk("span", "history-time is-missing", r.startedAt === null ? "Time not recorded" : r.startedAt);
        } else {
          const t = mk("time", "history-time", ct);
          t.dateTime = r.startedAt;
          t.title = r.startedAt;
          clk = t;
        }
        const nm = r.trial === null ? mk("span", "trial-name is-missing", r.id) : scenarioNode(r.trial);
        const ms = historyState.failed
          ? mk("span", "history-marks is-missing", "Run file not read")
          : mk("span", "history-marks is-loading");
        if (!historyState.failed) {
          ms.setAttribute("aria-hidden", "true");
          ms.append(mk("span", "mark-skeleton"), mk("span", "mark-skeleton"));
        }
        const ve = badge(r.verdict);
        ve.classList.add("history-verdict");
        const link = mk("a", "view-report", "View report");
        link.href = runHref(r.id);
        const dated = r.trial ? datesFor(r.trial).get(r.id) : undefined;
        link.setAttribute("aria-label", "View report: " + (r.trial === null ? r.id : scenarioText(r.trial)) + (dated ? ", " + dated.label : ""));
        li.append(clk, nm, ms, ve, link);
        ul.appendChild(li);
      }
      days.appendChild(ul);
    }
  };
  input.addEventListener("input", draw);
  draw();
  while (detailEl.firstChild) detailEl.removeChild(detailEl.firstChild);
  detailEl.append(namesCard, allCard);
  return { namesCard, allCard, historyState };
}

function renderBootCompare(trial: string, entries: any[], limit: number | null, detailEl: HTMLElement): BootCompareResult | null {
  const earlyRuns = newestFirst(entries.map((e) => historyRun(e, null)));
  const byName = new Map<string, HistoryRun[]>();
  for (const r of earlyRuns) {
    if (r.trial === null) continue;
    const list = byName.get(r.trial) || [];
    list.push(r);
    byName.set(r.trial, list);
  }
  if (!byName.has(trial)) return null;
  const variants = repeatVariants(trial, [...byName.keys()]);
  const allRows = new Map<string, CompareRow[]>();
  for (const n of [trial, ...variants]) allRows.set(n, (byName.get(n) || []).map((r) => compareRow(r, null)));
  const rows = allRows.get(trial) as CompareRow[];
  const summary = compareSummary(rows, storedDayText);

  const summaryCard = sectionCard("Summary of " + runCountText(summary.runs), "compare-summary");
  summaryCard.setAttribute("aria-busy", "true");
  const nameEl = mk("p", "compare-name");
  nameEl.appendChild(scenarioNode(trial));
  summaryCard.appendChild(nameEl);
  if (limit !== null) summaryCard.appendChild(mk("p", "history-cap-note", "Counted from the latest " + runCountText(entries.length) + "; more runs are available."));
  const span = summary.firstDay === null ? "" : summary.firstDay === summary.lastDay ? summary.firstDay + " \u00b7 " : summary.firstDay + " to " + summary.lastDay + " \u00b7 ";
  summaryCard.appendChild(mk("p", "compare-span", span + "runs ordered by start time"));

  const trendState: { measure: "trial-time" | "findings" } = { measure: "trial-time" };
  const compareState = { failed: false };
  const stats = mk("div", "compare-stats");
  const addStat = (label: string, val: Node | string, sub: Node | string, loading = false) => {
    const s = mk("div", "compare-stat");
    s.appendChild(mk("p", "compare-stat-label", label));
    const v = mk("p", loading ? "compare-stat-value is-loading" : "compare-stat-value");
    if (typeof val === "string") v.textContent = val;
    else v.appendChild(val);
    const subEl = mk("p", loading ? "compare-stat-sub is-loading" : "compare-stat-sub");
    if (typeof sub === "string") subEl.textContent = sub;
    else subEl.appendChild(sub);
    s.append(v, subEl);
    stats.appendChild(s);
  };
  addStat("Pass rate", summary.passPercent === null ? "\u2014" : String(summary.passPercent) + "%", String(summary.passed) + " of " + runCountText(summary.runs) + " stored PASS");
  addStat("Trial time, median", "Loading\u2026", "Reading run times\u2026", true);
  const dates = runDates(rows);
  if (summary.latest !== null) {
    const l = summary.latest;
    const val = mk("a");
    val.href = runHref(l.id);
    val.setAttribute("aria-label", "Latest run report, stored verdict " + (l.verdict || "UNKNOWN"));
    val.appendChild(badge(l.verdict));
    const subWrap = document.createDocumentFragment();
    const dateLabel = dates.get(l.id)?.label ?? null;
    if (dateLabel !== null) subWrap.appendChild(document.createTextNode(dateLabel + " \u00b7 "));
    subWrap.appendChild(mk("span", "compare-findings-status is-loading", "Loading findings\u2026"));
    addStat("Latest run", val, subWrap);
  }
  addStat("Findings, all runs", "Loading\u2026", "Reading evaluator results\u2026", true);
  summaryCard.appendChild(stats);

  const mid = mk("div", "compare-middle");
  const reasons = mk("div", "compare-reasons");
  reasons.append(mk("h3", "compare-subhead", "Most common failure reasons"), mk("p", "compare-empty", "Not stored yet. The results have no failure-reason field, so there is nothing to count."));
  const trend = mk("div", "compare-trend");
  const top = mk("div", "compare-trend-top");
  top.appendChild(mk("h3", "compare-subhead", "Trend"));
  const toggle = mk("div", "trend-toggle");
  toggle.setAttribute("role", "group");
  toggle.setAttribute("aria-label", "Trend measure");
  const trendButtons: HTMLButtonElement[] = [];
  for (const [measure, label] of [
    ["trial-time", "Trial time"],
    ["findings", "Findings"],
  ] as const) {
    const b = mk("button", "trend-option", label);
    b.type = "button";
    b.dataset.measure = measure;
    b.setAttribute("aria-pressed", trendState.measure === measure ? "true" : "false");
    b.addEventListener("click", () => {
      trendState.measure = measure;
      for (const other of trendButtons) {
        other.setAttribute("aria-pressed", other.dataset.measure === measure ? "true" : "false");
      }
    });
    trendButtons.push(b);
    toggle.appendChild(b);
  }
  top.appendChild(toggle);
  const chart = mk("div", "trend-chart");
  chart.appendChild(loadingSlot("Loading trend\u2026", "trend-loading", false));
  trend.append(top, chart);
  mid.append(reasons, trend);
  summaryCard.appendChild(mid);

  if (variants.length > 0) {
    const vr = mk("div", "compare-variants");
    vr.appendChild(mk("p", "compare-subhead", "Repeat variants"));
    const ul = mk("ul", "variant-list");
    for (const vn of [...variants, trial].sort()) {
      const li = mk("li");
      const vs = compareSummary(allRows.get(vn) || [], storedDayText);
      const pct = vs.passPercent === null ? "" : String(vs.passPercent) + "% PASS";
      const chip = scenarioLabel(vn).chip || scenarioLabel(vn).words;
      if (vn === trial) {
        const strong = mk("strong", undefined, chip);
        strong.title = vn;
        li.append(strong, document.createTextNode((pct ? " \u00b7 " + pct : "") + " \u00b7 this page"));
      } else {
        const a = mk("a", undefined, "Compare " + chip + " runs");
        a.href = "#compare=" + encodeURIComponent(vn);
        a.title = vn;
        a.setAttribute("aria-label", "Compare runs of " + scenarioText(vn));
        li.appendChild(a);
        if (pct) li.appendChild(document.createTextNode(" \u00b7 " + pct));
      }
      ul.appendChild(li);
    }
    vr.appendChild(ul);
    summaryCard.appendChild(vr);
  }

  const sortState: { key: SortKey; direction: SortDirection } = { key: "run", direction: "descending" };
  const tableCard = sectionCard("Results, one row per run", "compare-results");
  tableCard.setAttribute("aria-busy", "true");
  tableCard.querySelector("h2")!.id = "compare-results-heading";
  const scroll = mk("div", "table-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("role", "region");
  scroll.setAttribute("aria-label", "Results table, one row per run. Scrolls sideways on narrow screens.");
  const table = mk("table", "compare-table");
  const headRow = mk("tr");
  const thead = mk("thead");
  thead.appendChild(headRow);
  const tbody = mk("tbody");
  table.append(thead, tbody);
  scroll.appendChild(table);
  const note = mk("p", "compare-note");
  tableCard.append(loadingSlot("Loading run details\u2026", "compare-loading", false), scroll, note);

  const cols: [string, SortKey | null, string][] = [
    ["Run", "run", "col-run"],
    ["Started", "started", "col-started"],
    ["Trial time", "trial-time", "col-num"],
    ["Findings", "findings", "col-num"],
    ["Failure reason", null, "col-reason"],
  ];
  const headCells: { th: HTMLTableCellElement; key: SortKey | null; label: string }[] = [];
  const fillTable = () => {
    for (const c of headCells) {
      if (c.key === sortState.key) c.th.setAttribute("aria-sort", sortState.direction);
      else c.th.removeAttribute("aria-sort");
      const arrow = c.th.querySelector(".sort-arrow");
      if (arrow) arrow.textContent = c.key === sortState.key ? (sortState.direction === "ascending" ? "\u2191" : "\u2193") : "";
    }
    while (tbody.firstChild) tbody.removeChild(tbody.firstChild);
    for (const row of sortRows(rows, sortState.key, sortState.direction)) {
      const tr = mk("tr", row.verdict === "FAIL" ? "is-failed" : undefined);
      const rtd = mk("td", "col-run");
      const a = mk("a", undefined, dates.get(row.id)?.label ?? "Run (time not recorded)");
      a.href = runHref(row.id);
      a.title = row.id;
      rtd.appendChild(a);
      const std = mk("td", "col-started");
      const shown = storedTimeText(row.startedAt);
      if (shown === null) {
        std.textContent = "Not recorded";
        std.classList.add("is-missing");
      } else appendTime(std, shown.text, shown.datetime);
      tr.append(rtd, std);
      for (let i = 0; i < 2; i += 1) {
        if (compareState.failed) {
          tr.appendChild(mk("td", "col-num is-missing", "Not read"));
        } else {
          const td = mk("td", "col-num is-loading");
          const sk = mk("span", "mark-skeleton");
          sk.setAttribute("aria-hidden", "true");
          td.appendChild(sk);
          tr.appendChild(td);
        }
      }
      tr.appendChild(mk("td", "col-reason is-missing", "Not stored"));
      tbody.appendChild(tr);
    }
    const active = cols.find((c) => c[1] === sortState.key);
    const ord = sortState.key === "run" ? (sortState.direction === "descending" ? "Sorted by run, newest first." : "Sorted by run, oldest first.") : "Sorted by " + (active ? active[0].toLowerCase() : sortState.key) + ", " + sortState.direction + ".";
    note.textContent = ord + " Choose a heading to sort. Hover a run for its id. The results store no failure reason, so that column is empty.";
  };

  for (const [label, key, cls] of cols) {
    const th = mk("th", cls);
    th.scope = "col";
    if (key === null) th.textContent = label;
    else {
      const btn = mk("button", "sort-button", label);
      btn.type = "button";
      btn.dataset.sortKey = key;
      const arrow = mk("span", "sort-arrow");
      arrow.setAttribute("aria-hidden", "true");
      btn.appendChild(arrow);
      btn.addEventListener("click", () => {
        sortState.direction = sortState.key === key ? (sortState.direction === "ascending" ? "descending" : "ascending") : (key === "run" || key === "started" ? "descending" : "ascending");
        sortState.key = key;
        fillTable();
      });
      th.appendChild(btn);
    }
    headRow.appendChild(th);
    headCells.push({ th, key, label });
  }
  fillTable();
  while (detailEl.firstChild) detailEl.removeChild(detailEl.firstChild);
  detailEl.append(summaryCard, tableCard);
  return { route: "compare", hash: window.location.hash, trial, summaryCard, tableCard, sortState, trendState, compareState };
}

export async function startBoot(): Promise<void> {
  if (typeof window === "undefined" || typeof document === "undefined") return;
  const win = window as BootWindow;
  if (win.__lpAppStarted || !win.__lpIndex) return;
  const statusEl = document.getElementById("runs-status") as HTMLElement | null;
  const detailEl = document.getElementById("run-detail") as HTMLElement | null;
  if (!statusEl || !detailEl) return;
  const h1 = document.querySelector(".page-header h1") as HTMLElement | null;
  const sub = document.querySelector(".page-header .subtitle") as HTMLElement | null;
  const nav = document.querySelector(".site-nav") as HTMLElement | null;
  win.__lpOrigHeader = { title: h1?.textContent || "", subtitle: sub?.textContent || "" };

  let usedPrefetchUrl: string | undefined;
  try {
    const index = await win.__lpIndex;
    if (win.__lpAppStarted) return;
    const runs = listEntries(index);
    if (runs.length === 0) return;
    const bootHash = window.location.hash;
    const limit = historyCap(index);

    if (runs.length > 1) {
      const route = parseRoute(bootHash);
      if (route.view === "history") {
        statusEl.textContent = "";
        statusEl.hidden = true;
        setHeader(win, "history", h1, sub, nav);
        const built = renderBootHistory(runs, limit, detailEl);
        win.__lpBootResult = { route: "history", hash: bootHash, ...built };
        return;
      }
      if (route.view === "compare") {
        statusEl.textContent = "";
        statusEl.hidden = true;
        setHeader(win, "compare", h1, sub, nav);
        const built = renderBootCompare(route.trial, runs, limit, detailEl);
        if (built !== null) win.__lpBootResult = built;
        return;
      }
    }

    const route = runs.length > 1 ? parseRoute(bootHash) : null;
    const entry = route && route.view === "run" ? runs.find((item) => item && item.id === route.id) : runs[0];
    if (!entry || entryProblem(entry)) return;
    const url = manifestUrl(entry);
    const usePrefetch = Boolean(win.__lpRunText && win.__lpRunUrl === url);
    if (usePrefetch) usedPrefetchUrl = url;
    const runPromise = usePrefetch
      ? (win.__lpRunText as Promise<string>)
      : fetch(url, { cache: "no-store" }).then((r) => {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.text();
        });
    const stored = await runPromise;
    if (win.__lpAppStarted || window.location.hash !== bootHash) return;
    const run = JSON.parse(stored);
    statusEl.textContent = "";
    statusEl.hidden = true;
    if (runs.length > 1) setHeader(win, "run", h1, sub, nav);
    const summaryCard = renderRunHero(entry, run);
    const detailsSlot = loadingSlot("Loading run details\u2026", "run-details-loading");
    while (detailEl.firstChild) detailEl.removeChild(detailEl.firstChild);
    detailEl.append(summaryCard, detailsSlot);
    win.__lpBootResult = { route: "run", hash: bootHash, entryId: entry.id, entry, run, stored, summaryCard, tailSlots: [detailsSlot] };
  } catch {
    if (usedPrefetchUrl !== undefined && win.__lpRunUrl === usedPrefetchUrl) {
      win.__lpRunText = undefined;
      win.__lpRunUrl = undefined;
    }
    // Full app.ts handles error reporting and status fallback cleanly.
  }
}
