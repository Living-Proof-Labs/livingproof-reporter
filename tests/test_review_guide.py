"""Verify the "How to review this run" section on run and printable pages (#120)."""

import json
import shutil
import subprocess
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "review_guide_probe.mjs"
PRERENDER = ROOT / "tools" / "printable" / "prerender.mjs"
HEALTH = ROOT / "fixtures" / "health"
SCENARIO = ROOT / "fixtures" / "scenario"
HEALTH_RUN = "01a2c2e8-af37-7728-a32f-2a6154289f05"
SCENARIO_RUN = "01a27235-4a0f-7556-809c-1724fec4a7ab"

pytestmark = pytest.mark.usefixtures("node")


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    if __import__("os").environ.get("CI") == "true":
        pytest.fail("Chrome or Chromium is needed to verify rendered and printable pages")
    pytest.skip("Chrome or Chromium is needed to verify rendered and printable pages")


def _probe(payload: dict) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_checklist_points_only_at_parts_the_run_recorded():
    full = {
        "hasScenario": True,
        "hasWorld": True,
        "hasVideo": True,
        "videoTitle": "Trial video",
        "evaluators": [
            {"anchor": "#evaluator-0", "name": ""},
            {"anchor": "#evaluator-1", "name": ""},
        ],
        "fileCount": 23,
        "instructions": [{"anchor": "#review-instructions", "title": "Review instructions"}],
    }
    steps = _probe({"mode": "unit", "checklist": full})["checklist"]
    assert [s["href"] for s in steps] == [
        "#review-scenario",
        "#screencast",
        "#evaluator-0",
        "#evidence",
        "#review-instructions",
    ]
    assert steps[0]["text"].startswith("Read the scenario and world above")
    assert steps[2]["text"] == "Read the findings of the 2 evaluators in Summary."
    assert steps[3]["text"] == "Open the recorded files listed under Files (23 files)."

    empty = dict(
        full, hasScenario=False, hasWorld=False, hasVideo=False, evaluators=[], instructions=[]
    )
    steps = _probe({"mode": "unit", "checklist": empty})["checklist"]
    assert [s["href"] for s in steps] == [None, None, None, "#evidence"]
    assert steps[0]["text"] == "The scenario and the world were not described for this run."
    assert steps[1]["text"] == "No trial video was recorded for this run."
    assert steps[2]["text"] == "No evaluator results were recorded for this run."


def test_leading_licence_comments_are_dropped_and_nothing_else_changes():
    got = _probe(
        {
            "mode": "unit",
            "sources": ["<!-- SPDX -->\n\n# Title\n\nText <!-- kept -->\n", "# Plain\n"],
            "checklist": {
                "hasScenario": True,
                "hasWorld": True,
                "hasVideo": False,
                "videoTitle": None,
                "evaluators": [],
                "fileCount": 0,
                "instructions": [],
            },
        }
    )["stripped"]
    assert got == ["# Title\n\nText <!-- kept -->\n", "# Plain\n"]


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    chrome = _chrome()
    base = tmp_path_factory.mktemp("review-guide")
    reports = {}
    for name, fixture in (("health", HEALTH), ("scenario", SCENARIO)):
        report = base / name
        assemble(fixture, report)
        done = subprocess.run(
            ["node", str(PRERENDER), "--chrome", chrome, "--report", str(report)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        reports[name] = report
    servers = []
    urls = {}
    for name, report in reports.items():
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(_QuietHandler, directory=str(report))
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        urls[name] = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        yield chrome, urls
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


def test_health_run_shows_scenario_world_instructions_and_checklist(pages):
    chrome, urls = pages
    got = _probe(
        {
            "mode": "browser",
            "chrome": chrome,
            "live": [f"{urls['health']}index.html#run={HEALTH_RUN}"],
            "static": [f"{urls['health']}print/{HEALTH_RUN}/index.html"],
        }
    )
    for view in (got["live"][0], got["static"][0]):
        assert view["exists"] is True
        assert view["tag"] == "SECTION"
        assert view["labelledby"] == "how-to-review-heading"
        assert view["heading"] == "How to review this run"
        assert view["order"][0].startswith("Summary")
        assert view["order"][1] == "How to review this run"
        assert view["parts"] == [
            "H3 Scenario",
            "H3 World",
            "H3 Review instructions",
            "H3 What to look at",
        ]
        assert view["missing"] == []
        assert view["fileLinks"] == [
            ["Scenario description", "scenario/description.json"],
            ["World document", "world/world.json"],
        ]
        assert view["instructionsText"] is not None
        assert "Review this run with an AI assistant" in view["instructionsText"]
        assert view["commentShown"] is False
        assert view["brokenAnchors"] == []
        assert [s["href"] for s in view["steps"]] == [
            "#review-scenario",
            "#screencast",
            "#evaluator-0",
            "#evidence",
            "#review-instructions",
        ]
    # The printable page carries the instructions text with JavaScript off,
    # opened for reading, and the "For AI readers" link points at the section.
    static = got["static"][0]
    assert static["scripts"] == 0
    assert static["instructionsOpen"] == [True]
    assert static["aiLink"] == "For AI readers"
    # On the interactive page the long instructions start closed, but are in the page.
    assert got["live"][0]["instructionsOpen"] == [False]


def test_run_without_stored_descriptions_says_what_is_missing(pages):
    chrome, urls = pages
    got = _probe(
        {
            "mode": "browser",
            "chrome": chrome,
            "static": [f"{urls['scenario']}print/{SCENARIO_RUN}/index.html"],
        }
    )
    view = got["static"][0]
    assert view["exists"] is True
    assert view["missing"] == [
        "No scenario description was recorded for this run.",
        "No world file was recorded for this run.",
        "No review instructions were recorded for this run.",
    ]
    assert view["fileLinks"] == []
    assert "No trial video was recorded for this run." in [s["text"] for s in view["steps"]]
    assert view["brokenAnchors"] == []
    assert view["scripts"] == 0
