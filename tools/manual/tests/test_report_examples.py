# SPDX-License-Identifier: Apache-2.0
"""Follow the rendered example and gallery links in a preview and at the Pages project path."""

import json
import os
import re
import shutil
import subprocess
from functools import partial
from html import unescape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urljoin
from urllib.request import urlopen

import pytest

ROOT = Path(__file__).resolve().parents[3]
HTML = ROOT / "artifacts/manual/html"
FICTION_LABEL = "Example data — fictional runs for design"
SYSTEM_CASES = (
    ("pass", "Passing"),
    ("fail", "Failing"),
    ("advisory", "Advisory"),
)
# slug, link text, fixture dir relative to ROOT, whether the published report is labelled example data
GALLERY = (
    ("g1-hallway", "G1 hallway report", "fixtures/design/g1-hallway", True),
    ("history-example", "History example report", "fixtures/design/history-example", True),
    ("evaluator-views", "Evaluator views example report", "fixtures/design/evaluator-views", True),
    ("run-integrity", "Run Integrity report", "fixtures/run-integrity", False),
    ("scenario", "Scenario report", "fixtures/scenario", False),
    ("g1-hallway-baseline", "G1 hallway baseline report", "fixtures/g1-hallway-baseline", False),
    (
        "g1-hallway-deliberate-failure",
        "G1 hallway, deliberate failure (tightened exit-crossing limit) report",
        "fixtures/g1-hallway-deliberate-failure",
        False,
    ),
    ("go1-hallway", "Go1 hallway report", "fixtures/go1-hallway", False),
    ("t1-hallway", "Booster T1 hallway report", "fixtures/t1-hallway", False),
    ("health", "Health report", "fixtures/health", False),
)


def _open_report(home: str, links: dict[str, str], label: str, expected: str) -> str:
    (href,) = [href for href, text in links.items() if text == label]
    report = urljoin(home, href)
    assert report == urljoin(home, expected)
    with urlopen(report) as response:
        page = response.read()
    assert b"app.js" in page
    assert b'id="runs-list"' in page
    return report


def _published_runs(report: str, fixture: Path) -> list[dict]:
    with urlopen(urljoin(report, "index.json")) as response:
        index = response.read()
    runs = json.loads(index)["runs"]
    # Assemble adds the index descriptor (producer, generated_at, limit, source),
    # so the published index matches the fixture by its runs, not byte for byte.
    assert runs == json.loads((fixture / "index.json").read_bytes())["runs"]
    assert runs
    for entry in runs:
        manifest = entry["manifest"]
        with urlopen(urljoin(report, manifest)) as response:
            assert response.read() == (fixture / manifest).read_bytes()
    return runs


def _assert_fiction_label(report: str, fixture: Path, runs: list[dict]) -> None:
    found = False
    for entry in runs:
        folder = str(entry["manifest"]).rsplit("/", 1)[0]
        run = json.loads((fixture / entry["manifest"]).read_text(encoding="utf-8"))
        results = [
            artifact
            for artifact in run.get("artifacts", [])
            if artifact.get("role") == "evaluator-result"
        ]
        assert results
        for artifact in results:
            rel = f"{folder}/{artifact['path']}"
            with urlopen(urljoin(report, rel)) as response:
                body = response.read()
            assert body == (fixture / rel).read_bytes()
            found = found or FICTION_LABEL.encode() in body
    assert found


def _assert_printable(report: str, runs: list[dict]) -> None:
    """The CI step wrote a script-free printable page for every published run."""
    with urlopen(urljoin(report, "print/index.json")) as response:
        listed = json.loads(response.read())["runs"]
    assert sorted(listed) == sorted(entry["id"] for entry in runs)
    for run_id in listed:
        with urlopen(urljoin(report, f"print/{run_id}/")) as response:
            page = response.read()
        assert b"<script" not in page
        assert b"Provenance" in page
    # A reader without JavaScript finds print/ from the report itself, and
    # print/ links every run's page.
    with urlopen(report) as response:
        front = response.read().decode("utf-8")
    assert '<a href="print/">Printable version for reading without JavaScript</a>' in front
    assert '<link rel="alternate" type="text/html" href="print/"' in front
    with urlopen(urljoin(report, "print/")) as response:
        index = response.read().decode("utf-8")
    assert "<script" not in index
    for run_id in listed:
        assert f'<a href="{run_id}/">Run on ' in index


@pytest.mark.parametrize("prefix", ["", "livingproof-reporter/"])
def test_home_links_to_saved_results(tmp_path, prefix):
    if prefix:
        (tmp_path / prefix).symlink_to(HTML, target_is_directory=True)
    directory = tmp_path if prefix else HTML
    handler = partial(SimpleHTTPRequestHandler, directory=directory)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            home = f"http://127.0.0.1:{server.server_port}/{prefix}"
            with urlopen(home) as response:
                page = unescape(response.read().decode())
            links = dict(re.findall(r'<a href="([^"]+)">([^<]+ report)</a>', page))
            for case, label in SYSTEM_CASES:
                report = _open_report(home, links, f"{label} report", f"examples/{case}/")
                runs = _published_runs(report, ROOT / "fixtures/system-test" / case)
                _assert_printable(report, runs)
            assert FICTION_LABEL in page
            for slug, label, fixture_rel, fiction in GALLERY:
                report = _open_report(home, links, label, f"gallery/{slug}/")
                runs = _published_runs(report, ROOT / fixture_rel)
                _assert_printable(report, runs)
                if fiction:
                    _assert_fiction_label(report, ROOT / fixture_rel, runs)
        finally:
            server.shutdown()
            thread.join()


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


def _run_gallery_view_probe(tmp_path: Path, report: Path, checks: list[dict[str, str]]) -> None:
    node = shutil.which("node")
    chrome = next(
        (
            candidate
            for candidate in (
                os.environ.get("CHROME_BIN"),
                shutil.which("google-chrome"),
                shutil.which("google-chrome-stable"),
                shutil.which("chromium"),
                shutil.which("chromium-browser"),
            )
            if candidate and Path(candidate).exists()
        ),
        None,
    )
    assert node and chrome, "Node and Chrome are required to verify evaluator gallery views"

    profile_dir = tmp_path / "chrome-profile"
    profile_dir.mkdir(exist_ok=True)
    probe = """
import { spawn } from "node:child_process";

const [chromePath, baseUrl, checksJson, profileDir] = process.argv.slice(1);
const checks = JSON.parse(checksJson);
let chrome = null;
let ws = null;
const cleanExit = () => {
  if (chrome && chrome.exitCode === null) chrome.kill("SIGKILL");
};
process.on("exit", cleanExit);
try {
  chrome = spawn(chromePath, [
    "--headless=new",
    "--no-sandbox",
    "--disable-gpu",
    "--no-first-run",
    "--no-default-browser-check",
    "--remote-debugging-port=0",
    "--window-size=1280,900",
    "--disable-features=IsolateSandboxedIframes",
    "--disable-site-isolation-trials",
    "--user-data-dir=" + profileDir,
    "about:blank",
  ], { stdio: ["ignore", "ignore", "pipe"] });
  const wsUrl = await new Promise((resolve, reject) => {
    let buf = "";
    chrome.stderr.on("data", (d) => {
      buf += d;
      const m = /DevTools listening on (ws:\\/\\/\\S+)/.exec(buf);
      if (m) resolve(m[1]);
    });
    chrome.on("exit", (code) => reject(new Error("chrome exited early: " + code + " " + buf)));
  });
  ws = new WebSocket(wsUrl);
  await new Promise((res, rej) => {
    ws.addEventListener("open", res, { once: true });
    ws.addEventListener("error", rej, { once: true });
  });
  let seq = 0;
  const pending = new Map();
  ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id !== undefined && pending.has(m.id)) {
      const p = pending.get(m.id);
      pending.delete(m.id);
      if (m.error) p.rej(new Error(m.error.message)); else p.res(m.result);
    }
  });
  const call = (method, params = {}, sessionId) => new Promise((res, rej) => {
    const id = ++seq;
    pending.set(id, { res, rej });
    ws.send(JSON.stringify(sessionId ? { id, method, params, sessionId } : { id, method, params }));
  });
  const { targetId } = await call("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await call("Target.attachToTarget", { targetId, flatten: true });
  await call("Page.enable", {}, sessionId);
  await call("Runtime.enable", {}, sessionId);

  for (const check of checks) {
    await call("Page.navigate", { url: "about:blank" }, sessionId);
    await call("Page.navigate", { url: `${baseUrl}/index.html#run=${check.runId}` }, sessionId);
    let opened = false;
    for (let i = 0; i < 120; i++) {
      const res = await call("Runtime.evaluate", {
        expression: `(() => {
          if (document.querySelector(".evaluator-scenario, .trials-status-heading")) return "legacy";
          const b = document.querySelector("[role=tab]");
          if (!b) return "wait";
          if (b.getAttribute("aria-selected") !== "true") { b.click(); return "clicked"; }
          const f = document.querySelector("iframe.eval-view");
          return f && parseInt(f.style.height || "0", 10) > 150 ? "ready" : "resizing";
        })()`,
        returnByValue: true,
      }, sessionId);
      if (res.result.value === "legacy") {
        throw new Error(`Legacy evaluator-specific DOM rendered for ${check.runId}`);
      }
      if (res.result.value === "ready") { opened = true; break; }
      await new Promise((r) => setTimeout(r, 100));
    }
    if (!opened) throw new Error(`Timed out waiting for view iframe for ${check.runId}`);
    const tree = await call("Page.getFrameTree", {}, sessionId);
    const child = (tree.frameTree.childFrames || [])
      .map((node) => node.frame)
      .find((frame) => (frame.url || "").includes(check.framePath));
    if (!child) throw new Error(`Expected child iframe ${check.framePath} for ${check.runId}`);
    const world = await call("Page.createIsolatedWorld", { frameId: child.id, worldName: "inspect" }, sessionId);
    let view = null;
    for (let i = 0; i < 40; i++) {
      const r = await call("Runtime.evaluate", {
        expression: check.probeExpr,
        contextId: world.executionContextId,
        returnByValue: true,
      }, sessionId);
      view = r.result.value;
      if (view && view.ok) break;
      await new Promise((r) => setTimeout(r, 50));
    }
    if (!view || !view.ok) {
      throw new Error(`Unexpected iframe content for ${check.runId}: ${JSON.stringify(view)}`);
    }
  }
} finally {
  process.off("exit", cleanExit);
  try { ws?.close(); } catch {}
  if (chrome && chrome.exitCode === null) {
    const exited = new Promise((resolve) => chrome.once("exit", resolve));
    chrome.kill("SIGTERM");
    await Promise.race([exited, new Promise((r) => setTimeout(r, 2000))]);
    if (chrome.exitCode === null) chrome.kill("SIGKILL");
  }
}
"""
    handler = partial(_QuietHandler, directory=str(report))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        port = server.server_address[1]
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            done = subprocess.run(
                [
                    node,
                    "--input-type=module",
                    "-e",
                    probe,
                    chrome,
                    f"http://127.0.0.1:{port}",
                    json.dumps(checks),
                    str(profile_dir),
                ],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            assert done.returncode == 0, f"Chrome probe failed:\n{done.stdout}\n{done.stderr}"
        finally:
            server.shutdown()
            thread.join()


def test_run_integrity_gallery_shows_view_and_printable_page(tmp_path: Path) -> None:
    report = HTML / "gallery" / "run-integrity"
    run_id = "01a27a00-0000-7000-8000-000000000001"
    views_doc = json.loads((report / "evaluators" / "views.json").read_text(encoding="utf-8"))
    view_entry = views_doc["views"]["livingproof-run-integrity"]
    assert view_entry["entry"] == "evaluators/livingproof-run-integrity/view/index.html"
    assert view_entry["package"] == "livingproof-evaluator-run"
    for name in ("index.html", "view.css", "view.js"):
        assert (report / "evaluators" / "livingproof-run-integrity" / "view" / name).is_file()

    print_page = report / "print" / run_id / "index.html"
    html = print_page.read_text(encoding="utf-8")
    assert "<script" not in html.lower()
    assert "<iframe" not in html.lower()
    for expected in (
        "Trial evidence is complete",
        "Trials ended for allowed reasons",
        "Recordings are usable",
        "The trial has its observation file.",
        "Every recording read is a usable MCAP file that matches media.json.",
    ):
        assert expected in html
    rel_svg = (
        f"../../runs/{run_id}/evaluators/livingproof-run-integrity/output/recording-timeline.svg"
    )
    assert f'src="{rel_svg}"' in html
    assert (print_page.parent / rel_svg).resolve().is_file()
    # SVG charts carry an extra class that keeps them legible on dark surfaces.
    assert re.search(r'class="evaluator-output-image(?: [^"]*)?"', html)
    assert 'class="evaluator-output-description"' in html
    assert "Primary simulator recording timeline across 11.5 s" in html

    _run_gallery_view_probe(
        tmp_path,
        report,
        [
            {
                "runId": run_id,
                "framePath": "evaluators/livingproof-run-integrity/view/index.html",
                "probeExpr": (
                    "(() => { const s = document.querySelector('svg[aria-labelledby]'); "
                    "const text = document.body.innerText; "
                    "const title = s?.querySelector('title')?.textContent || null; "
                    "const hasChannels = Boolean(s && s.textContent.includes('/base_pose') && s.textContent.includes('/joint_states')); "
                    "const ok = Boolean(text.includes('The trial ran to the end, stopped at the exit as planned, and its recording is complete.') && s && hasChannels && title === 'Recording over time'); "
                    "return { ok, text, title, hasSvg: Boolean(s), hasChannels }; })()"
                ),
            }
        ],
    )


def test_scenario_gallery_shows_pass_and_fail_views_and_printable_pages(tmp_path: Path) -> None:
    report = HTML / "gallery" / "scenario"
    views_doc = json.loads((report / "evaluators" / "views.json").read_text(encoding="utf-8"))
    view_entry = views_doc["views"]["livingproof-scenario"]
    assert view_entry["entry"] == "evaluators/livingproof-scenario/view/index.html"
    assert view_entry["package"] == "livingproof-evaluator-scenario"
    for name in ("index.html", "view.css", "view.js"):
        assert (report / "evaluators" / "livingproof-scenario" / "view" / name).is_file()

    cases = (
        (
            "01a27235-4a0f-7556-809c-1724fec4a7ab",
            "evaluators/livingproof-scenario/output/path-map.svg",
            (
                "Checks each step of the scenario against the limits in its spec.",
                "Top-down path from (0.00, 0.00) m to (3.01, -0.08) m over 5.32 s; Crossed exit (5.32 s).",
                "All 4 scenario checks passed.",
            ),
            (
                "All scenario checks met",
                "Every scenario check passed (4 of 4).",
                "exit at 5.32 s",
            ),
        ),
        (
            "01a1ce2b-1b70-7000-8000-000000000001",
            "evaluators/livingproof-scenario/output/stock-seed-01-path-map.svg",
            (
                "Checks each step of the scenario against the limits in its spec.",
                "Missed checks:",
                "(1) Stays near the route at 10.46 s: lateral 0.60 m > 0.49 m at 10.46 s",
                "(2) Keeps clear of the walls at 10.54 s: wall contact depth 0.05 m at 10.54 s.",
            ),
            (
                "Scenario checks missed",
                "Missed: 1. Stays near the route; 2. Keeps clear of the walls.",
                "wall contact depth 0.05 m at 10.54 s",
            ),
        ),
    )

    for run_id, svg_rel, print_texts, _view_texts in cases:
        print_page = report / "print" / run_id / "index.html"
        raw_html = print_page.read_text(encoding="utf-8")
        plain = unescape(raw_html)
        assert "<script" not in raw_html.lower()
        assert "<iframe" not in raw_html.lower()
        for expected in print_texts:
            assert expected in plain
        rel_svg = f"../../runs/{run_id}/{svg_rel}"
        assert f'src="{rel_svg}"' in raw_html
        assert (print_page.parent / rel_svg).resolve().is_file()
        # SVG charts carry an extra class that keeps them legible on dark surfaces.
        assert re.search(r'class="evaluator-output-image(?: [^"]*)?"', raw_html)
        assert 'class="evaluator-output-description"' in raw_html

    _run_gallery_view_probe(
        tmp_path,
        report,
        [
            {
                "runId": run_id,
                "framePath": "evaluators/livingproof-scenario/view/index.html",
                "probeExpr": (
                    f"(() => {{ const expected = {json.dumps(list(view_texts))}; "
                    "const text = document.body.innerText; "
                    "const hasSvg = Boolean(document.querySelector('figure.map-figure svg')); "
                    "const ok = Boolean(hasSvg && expected.every((t) => text.includes(t))); "
                    "return { ok, text, hasSvg }; })()"
                ),
            }
            for run_id, _svg_rel, _print_texts, view_texts in cases
        ],
    )


def test_deliberate_failure_printable_page_says_why_in_the_evaluators_words() -> None:
    report = HTML / "gallery" / "g1-hallway-deliberate-failure"
    print_page = report / "print" / "01a284a3-5870-749e-b0c2-7b838763a804" / "index.html"
    raw_html = print_page.read_text(encoding="utf-8")
    assert "<script" not in raw_html.lower()
    plain = unescape(raw_html)
    assert "exit at 9.50 s > 8.00 s" in plain
