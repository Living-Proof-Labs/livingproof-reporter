# SPDX-License-Identifier: Apache-2.0
"""Verify the "What this run does" card across unit logic, live Chrome, and printable HTML."""

from __future__ import annotations

import functools
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from livingproof_results import assert_conforms

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
DESCRIPTION_TS = ROOT / "viewer" / "src" / "description.ts"
PROBE = ROOT / "tests" / "description_probe.mjs"
PRERENDER = ROOT / "tools" / "printable" / "prerender.mjs"
DESIGN_FIXTURE = ROOT / "fixtures" / "design" / "scenario-description"
SCENARIO_FIXTURE = ROOT / "fixtures" / "scenario"

FULL_RUN_ID = "01a27b00-0000-7000-8000-000000000001"
WORLD_ONLY_RUN_ID = "01a27b00-0000-7000-8000-000000000002"
UNDESCRIBED_RUN_ID = "01a27b00-0000-7000-8000-000000000003"
REAL_SCENARIO_REF_ONLY_ID = "01a27235-4a0f-7556-809c-1724fec4a7ab"
REAL_SCENARIO_BARE_ID = "01a1ce2b-1b70-7000-8000-000000000001"

pytestmark = pytest.mark.usefixtures("node")


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    message = "Chrome or Chromium is needed to render the viewer"
    if os.environ.get("CI") == "true":
        pytest.fail(message + " (the GitHub ubuntu runner ships Google Chrome)")
    pytest.skip(message)


def _node_eval(cases: list[dict]) -> list:
    script = (
        f"import {{ runDescription }} from {json.dumps(DESCRIPTION_TS.as_uri())};\n"
        'let raw = "";\n'
        'process.stdin.on("data", (c) => (raw += c));\n'
        'process.stdin.on("end", () => {\n'
        "  const cases = JSON.parse(raw);\n"
        "  const out = cases.map((c) => runDescription(c.run, c.scenarioDoc, c.worldDoc));\n"
        "  process.stdout.write(JSON.stringify(out));\n"
        "});\n"
    )
    done = subprocess.run(
        ["node", "--experimental-strip-types", "--input-type=module", "-e", script],
        input=json.dumps(cases),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_description_helper_resolves_verbatim_fields_and_fallbacks():
    cases = [
        # 1. Full livingproof-scenario-description/0.1 + world + run.json refs
        {
            "run": {
                "scenario": {"id": "walk-hallway", "version": "0.2.0"},
                "world": {"id": "hallway-open", "version": "0.2.0"},
            },
            "scenarioDoc": {
                "schema": "livingproof-scenario-description/0.1",
                "scenario": {"id": "from-doc-ignored", "revision": "9.9.9"},
                "mission": {
                    "title": "  Preserve leading/trailing spacing verbatim ",
                    "description": "Line 1\nLine 2",
                    "success_criteria": [
                        {"evaluator": "scenario", "text": "Reach finish marker."},
                        {"evaluator": "health", "text": "No critical alert."},
                        {"text": "   "},
                        "Plain string criterion.",
                    ],
                },
                "world": {
                    "id": "hallway-open",
                    "content_version": "0.2.0",
                    "title": "Open hallway (10 m)",
                    "description": "Flat walls 2.4 m apart.",
                },
            },
            "worldDoc": {
                "id": "hallway-open",
                "content_version": "0.2.0",
                "title": "Should not override matching docWorld title",
                "description": "Fallback ignored here.",
            },
        },
        # 2. x-world differs from scenarioDoc.world -> x-world wins cleanly
        {
            "run": {
                "scenario": {"id": "walk-hallway", "version": "0.2.0"},
                "world": {"id": "hallway-tight", "version": "0.3.0"},
            },
            "scenarioDoc": {
                "mission": {"title": "Walk hallway"},
                "world": {
                    "id": "hallway-open",
                    "content_version": "0.2.0",
                    "title": "Stale world title",
                    "description": "Stale world desc",
                },
            },
            "worldDoc": {
                "id": "hallway-tight",
                "content_version": "0.3.0",
                "title": "Tight hallway (0.9 m)",
                "description": "Narrower test lane.",
            },
        },
        # 3. Generic flat x-scenario-description without mission wrapper and without run.scenario
        {
            "run": {},
            "scenarioDoc": {
                "scenario": {"id": "must-not-leak", "revision": "1.0.0"},
                "title": "Top-level title",
                "description": "Top-level description",
            },
            "worldDoc": None,
        },
        # 4. x-world only, no scenarioDoc, run.scenario present
        {
            "run": {"scenario": {"id": "free-walk", "version": "0.1.0"}},
            "scenarioDoc": None,
            "worldDoc": {"title": "Lab bay", "description": "8 m square test bay."},
        },
        # 5. No stored description, run.scenario present -> id/version card only
        {
            "run": {
                "scenario": {"id": "walk-hallway", "version": "0.1.0"},
                "world": {"id": "hallway-open", "version": "0.2.0"},
            },
            "scenarioDoc": None,
            "worldDoc": None,
        },
        # 6. No stored description and no run.scenario -> null (no empty card)
        {
            "run": {"world": {"id": "hallway-open", "version": "0.2.0"}},
            "scenarioDoc": {"mission": {"title": "   ", "description": ""}},
            "worldDoc": {"title": ""},
        },
        # 7. Stale docWorld disagreeing with run.world when worldDoc is absent -> ignored cleanly
        {
            "run": {
                "scenario": {"id": "walk-hallway"},
                "world": {"id": "hallway-tight", "version": "0.3.0"},
            },
            "scenarioDoc": {
                "mission": {"title": "Walk tight hallway"},
                "world": {
                    "id": "hallway-open",
                    "content_version": "0.2.0",
                    "title": "Stale open hallway",
                    "description": "Must not pair with hallway-tight.",
                },
            },
            "worldDoc": None,
        },
        # 8. Partial version-only scenario ref and verbatim HTML metacharacters
        {
            "run": {"scenario": {"version": "0.9.0"}},
            "scenarioDoc": {
                "title": "<script>alert(1)</script> & <img onerror=x>",
                "description": "Keep <angle> & ampersands verbatim.",
            },
            "worldDoc": None,
        },
    ]

    results = _node_eval(cases)

    assert results[0] == {
        "scenarioTitle": "  Preserve leading/trailing spacing verbatim ",
        "scenarioDescription": "Line 1\nLine 2",
        "successCriteria": [
            "Reach finish marker.",
            "No critical alert.",
            "Plain string criterion.",
        ],
        "scenarioRef": {"id": "walk-hallway", "version": "0.2.0"},
        "world": {
            "title": "Open hallway (10 m)",
            "description": "Flat walls 2.4 m apart.",
            "ref": {"id": "hallway-open", "version": "0.2.0"},
        },
    }
    assert results[1]["world"] == {
        "title": "Tight hallway (0.9 m)",
        "description": "Narrower test lane.",
        "ref": {"id": "hallway-tight", "version": "0.3.0"},
    }
    # run.json has no scenario -> scenarioRef stays null even if scenarioDoc carries scenario.{id, revision}.
    assert results[2] == {
        "scenarioTitle": "Top-level title",
        "scenarioDescription": "Top-level description",
        "successCriteria": [],
        "scenarioRef": None,
        "world": None,
    }
    assert results[3] == {
        "scenarioTitle": None,
        "scenarioDescription": None,
        "successCriteria": [],
        "scenarioRef": {"id": "free-walk", "version": "0.1.0"},
        "world": {"title": "Lab bay", "description": "8 m square test bay.", "ref": None},
    }
    assert results[4] == {
        "scenarioTitle": None,
        "scenarioDescription": None,
        "successCriteria": [],
        "scenarioRef": {"id": "walk-hallway", "version": "0.1.0"},
        "world": None,
    }
    assert results[5] is None
    assert results[6] == {
        "scenarioTitle": "Walk tight hallway",
        "scenarioDescription": None,
        "successCriteria": [],
        "scenarioRef": {"id": "walk-hallway", "version": None},
        "world": None,
    }
    assert results[7] == {
        "scenarioTitle": "<script>alert(1)</script> & <img onerror=x>",
        "scenarioDescription": "Keep <angle> & ampersands verbatim.",
        "successCriteria": [],
        "scenarioRef": {"id": None, "version": "0.9.0"},
        "world": None,
    }


def test_design_fixture_conforms_and_regenerates_deterministically(tmp_path: Path):
    assert_conforms(DESIGN_FIXTURE)
    script = (
        "from pathlib import Path; import importlib.util; "
        f"spec = importlib.util.spec_from_file_location('gen', {str(DESIGN_FIXTURE / 'generate.py')!r}); "
        "mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); "
        f"mod.build_fixture(Path({str(tmp_path)!r}))"
    )
    import sys

    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    for path in sorted(DESIGN_FIXTURE.rglob("*")):
        if path.is_file() and path.name in {
            "run.json",
            "description.json",
            "world.json",
            "manifest.json",
            "result.json",
            "index.json",
        }:
            rel = path.relative_to(DESIGN_FIXTURE)
            assert (tmp_path / rel).read_bytes() == path.read_bytes(), (
                f"Drifted fixture file: {rel}"
            )


def _serve_with_gate(
    directory: Path,
    *,
    hold_suffix: str | None = None,
    fail_suffix: str | None = None,
):
    gate = threading.Event()
    if hold_suffix is None:
        gate.set()

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            if fail_suffix and self.path.endswith(fail_suffix):
                self.send_error(500, "Simulated read failure")
                return
            if hold_suffix and self.path.endswith(hold_suffix):
                gate.wait(timeout=10)
            super().do_GET()

        def do_POST(self) -> None:
            if self.path == "/__release__":
                gate.set()
                self.send_response(204)
                self.end_headers()
                return
            self.send_error(404)

    handler = functools.partial(Handler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


def _run_probe(payload: dict) -> dict:
    chrome = _chrome()
    with tempfile.TemporaryDirectory() as profile:
        done = subprocess.run(
            ["node", str(PROBE)],
            input=json.dumps({**payload, "chrome": chrome, "profile": profile}),
            capture_output=True,
            text=True,
            check=False,
        )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_chrome_renders_card_and_printable_pages_for_design_and_scenario_fixtures(tmp_path: Path):
    design_report = tmp_path / "design-report"
    assemble(DESIGN_FIXTURE, design_report)
    scenario_report = tmp_path / "scenario-report"
    assemble(SCENARIO_FIXTURE, scenario_report)

    chrome = _chrome()
    for report in (design_report, scenario_report):
        done = subprocess.run(
            ["node", str(PRERENDER), "--chrome", chrome, "--report", str(report)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr

    design_server, design_base = _serve_with_gate(design_report)
    scenario_server, scenario_base = _serve_with_gate(scenario_report)
    try:
        got = _run_probe(
            {
                "cases": [
                    {
                        "name": "full",
                        "url": f"{design_base}index.html#run={FULL_RUN_ID}",
                        "runId": FULL_RUN_ID,
                    },
                    {
                        "name": "full-mobile",
                        "url": f"{design_base}index.html#run={FULL_RUN_ID}",
                        "runId": FULL_RUN_ID,
                        "width": 375,
                        "height": 844,
                    },
                    {
                        "name": "world-only",
                        "url": f"{design_base}index.html#run={WORLD_ONLY_RUN_ID}",
                        "runId": WORLD_ONLY_RUN_ID,
                    },
                    {
                        "name": "undescribed",
                        "url": f"{design_base}index.html#run={UNDESCRIBED_RUN_ID}",
                        "runId": UNDESCRIBED_RUN_ID,
                    },
                    {
                        "name": "real-ref-only",
                        "url": f"{scenario_base}index.html#run={REAL_SCENARIO_REF_ONLY_ID}",
                        "runId": REAL_SCENARIO_REF_ONLY_ID,
                    },
                    {
                        "name": "real-bare",
                        "url": f"{scenario_base}index.html#run={REAL_SCENARIO_BARE_ID}",
                        "runId": REAL_SCENARIO_BARE_ID,
                    },
                ],
                "staticCases": [
                    {
                        "name": "print-full",
                        "url": f"{design_base}print/{FULL_RUN_ID}/index.html",
                    },
                    {
                        "name": "print-world-only",
                        "url": f"{design_base}print/{WORLD_ONLY_RUN_ID}/index.html",
                    },
                    {
                        "name": "print-undescribed",
                        "url": f"{design_base}print/{UNDESCRIBED_RUN_ID}/index.html",
                    },
                    {
                        "name": "print-real-ref-only",
                        "url": f"{scenario_base}print/{REAL_SCENARIO_REF_ONLY_ID}/index.html",
                    },
                ],
            }
        )
    finally:
        design_server.shutdown()
        design_server.server_close()
        scenario_server.shutdown()
        scenario_server.server_close()

    by_name = {c["name"]: c for c in got["cases"]}
    full = by_name["full"]
    assert full["h2Headings"][:3] == ["Summary", "How to review this run", "Run details"]
    assert full["hasCard"] is True
    assert full["card"]["visible"] is True
    # h2 section; h3 parts (Scenario, World, Review instructions, What to look at);
    # h4 stored scenario and world titles and the instructions file title.
    levels = full["card"]["headingLevels"]
    assert levels[:6] == [2, 3, 4, 3, 4, 3]
    assert levels[-1] == 3
    assert all(level in (5, 6) for level in levels[6:-1])
    assert full["card"]["title"] == "Walk along a fictional corridor"
    assert full["card"]["meta"] == ["example-hallway-pass", "0.2.0"]
    assert full["card"]["description"].startswith(
        "Example data — fictional runs for design. Walk smoothly"
    )
    assert full["card"]["criteriaLabel"] == "Success criteria"
    assert full["card"]["criteria"] == [
        "The robot reaches the turnaround zone within the corridor without touching either wall.",
        "No health telemetry check reports a critical fault during the trial.",
    ]
    assert full["card"]["world"] == {
        "label": "World",
        "title": "Fictional straight corridor (10 m by 2.4 m)",
        "meta": ["example-hallway-world", "0.2.0"],
        "description": (
            "Example data — fictional runs for design. A level indoor corridor "
            "10 m long with flat walls 2.4 m apart and clear sight lines."
        ),
    }
    assert full["card"]["errors"] == []
    assert "Scenario description" in full["files"]
    assert "World document" in full["files"]
    assert full["horizontalOverflow"] is False

    mobile = by_name["full-mobile"]
    assert mobile["hasCard"] is True
    assert mobile["horizontalOverflow"] is False

    world_only = by_name["world-only"]
    assert world_only["h2Headings"][:3] == ["Summary", "How to review this run", "Run details"]
    assert world_only["card"]["title"] is None
    assert world_only["card"]["metaTable"] == [
        ["Scenario", "example-hallway-world-only"],
        ["Version", "0.1.0"],
    ]
    assert world_only["card"]["criteria"] == []
    assert world_only["card"]["world"] == {
        "label": "World",
        "title": "Fictional open courtyard (12 m by 12 m)",
        "meta": ["example-courtyard-world", "0.1.0"],
        "description": (
            "Example data — fictional runs for design. Square level "
            "outdoor pad bounded by low curbs with no interior obstacles."
        ),
    }

    undescribed = by_name["undescribed"]
    # The section is always drawn; a run with nothing stored says so in each part.
    assert undescribed["hasCard"] is True
    assert "No scenario description was recorded for this run." in undescribed["card"]["text"]
    assert undescribed["h2Headings"][:3] == ["Summary", "How to review this run", "Run details"]

    ref_only = by_name["real-ref-only"]
    assert ref_only["h2Headings"][:3] == ["Summary", "How to review this run", "Run details"]
    assert ref_only["card"]["metaTable"] == [["Scenario", "walk-hallway"], ["Version", "0.2.0"]]
    assert ref_only["card"]["title"] is None
    assert ref_only["card"]["description"] is None
    assert ref_only["card"]["world"] is None

    bare = by_name["real-bare"]
    assert bare["hasCard"] is True
    assert "No world file was recorded for this run." in bare["card"]["text"]
    assert bare["h2Headings"][:3] == ["Summary", "How to review this run", "Run details"]

    # Static printable pages must be script-free and keep the exact card content.
    static_by_name = {c["name"]: c for c in got["staticCases"]}
    assert static_by_name["print-full"]["card"]["title"] == full["card"]["title"]
    assert static_by_name["print-full"]["card"]["criteria"] == full["card"]["criteria"]
    assert static_by_name["print-full"]["card"]["world"] == full["card"]["world"]
    assert static_by_name["print-full"]["h2Headings"][:3] == [
        "Summary",
        "How to review this run",
        "Run details",
    ]
    assert static_by_name["print-world-only"]["card"]["world"] == world_only["card"]["world"]
    assert static_by_name["print-undescribed"]["hasCard"] is True
    assert (
        static_by_name["print-real-ref-only"]["card"]["metaTable"] == ref_only["card"]["metaTable"]
    )

    for run_id in (FULL_RUN_ID, WORLD_ONLY_RUN_ID, UNDESCRIBED_RUN_ID):
        html = (design_report / "print" / run_id / "index.html").read_text(encoding="utf-8")
        assert not re.search(r"<script\b", html, re.IGNORECASE)
    full_html = (design_report / "print" / FULL_RUN_ID / "index.html").read_text(encoding="utf-8")
    assert "How to review this run" in full_html
    assert "Walk along a fictional corridor" in full_html
    assert "Fictional straight corridor (10 m by 2.4 m)" in full_html


def test_loading_placeholder_and_fetch_error_display(tmp_path: Path):
    report = tmp_path / "report"
    assemble(DESIGN_FIXTURE, report)

    hold_server, hold_base = _serve_with_gate(
        report,
        hold_suffix=f"runs/{FULL_RUN_ID}/scenario/description.json",
    )
    try:
        held = _run_probe(
            {
                "cases": [
                    {
                        "name": "held",
                        "url": f"{hold_base}index.html#run={FULL_RUN_ID}",
                        "runId": FULL_RUN_ID,
                        "holdFile": True,
                        "releaseUrl": f"{hold_base}__release__",
                    }
                ]
            }
        )["cases"][0]
    finally:
        hold_server.shutdown()
        hold_server.server_close()

    assert held["loadingSeen"] == {
        "exists": True,
        "note": "Loading how to review this run…",
        "busy": "true",
    }
    assert held["hasCard"] is True
    assert held["card"]["title"] == "Walk along a fictional corridor"

    err_server, err_base = _serve_with_gate(
        report,
        fail_suffix=f"runs/{FULL_RUN_ID}/scenario/description.json",
    )
    try:
        errored = _run_probe(
            {
                "cases": [
                    {
                        "name": "errored",
                        "url": f"{err_base}index.html#run={FULL_RUN_ID}",
                        "runId": FULL_RUN_ID,
                    }
                ]
            }
        )["cases"][0]
    finally:
        err_server.shutdown()
        err_server.server_close()

    assert errored["hasCard"] is True
    assert errored["card"]["errors"] == ["Could not load the scenario description: HTTP 500"]
    # World document and run.json scenario ref still display alongside the read error.
    assert errored["card"]["meta"] == []
    assert errored["card"]["metaTable"] == [
        ["Scenario", "example-hallway-pass"],
        ["Version", "0.2.0"],
    ]
    assert errored["card"]["world"]["title"] == "Fictional straight corridor (10 m by 2.4 m)"

    world_err_server, world_err_base = _serve_with_gate(
        report,
        fail_suffix=f"runs/{WORLD_ONLY_RUN_ID}/world/world.json",
    )
    try:
        world_errored = _run_probe(
            {
                "cases": [
                    {
                        "name": "world-errored",
                        "url": f"{world_err_base}index.html#run={WORLD_ONLY_RUN_ID}",
                        "runId": WORLD_ONLY_RUN_ID,
                    }
                ]
            }
        )["cases"][0]
    finally:
        world_err_server.shutdown()
        world_err_server.server_close()

    assert world_errored["hasCard"] is True
    assert world_errored["card"]["errors"] == ["Could not load the world document: HTTP 500"]
    assert world_errored["card"]["metaTable"] == [
        ["Scenario", "example-hallway-world-only"],
        ["Version", "0.1.0"],
    ]
