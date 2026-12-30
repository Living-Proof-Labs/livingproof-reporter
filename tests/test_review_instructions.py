# SPDX-License-Identifier: Apache-2.0
"""Verify near-top review-instructions linking on run and printable pages."""

import json
import os
import shutil
import subprocess
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen

import pytest
from livingproof_results import (
    ROLE_EVALUATOR_RESULT,
    ROLE_REVIEW_INSTRUCTIONS,
    RunWriter,
    save_run,
)

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "viewer"
PROBE = ROOT / "tests" / "review_instructions_probe.mjs"
PRERENDER = ROOT / "tools" / "printable" / "prerender.mjs"

pytestmark = pytest.mark.usefixtures("node")


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    message = "Chrome or Chromium is needed to verify rendered and printable pages"
    if os.environ.get("CI") == "true":
        pytest.fail(message)
    pytest.skip(message)


def _probe_unit(artifacts: list[dict]) -> list[dict]:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps({"mode": "unit", "artifacts": artifacts}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)["items"]


def test_review_instructions_helper_extracts_verbatim_titles_and_filters_unsafe():
    artifacts = [
        {
            "role": "evaluator-output",
            "path": "evaluators/eval-one/output/chart.png",
            "title": "Chart",
        },
        {"role": "x-scenario-description", "path": "scenario.json", "title": "Scenario"},
        {
            "role": "review-instructions",
            "path": "evaluators/eval-one/output/review-instructions-v3.md",
            "title": "  Preserve stored spacing  ",
            "description": "How to review this run and approve an exact submission.",
        },
        {
            "role": "review-instructions",
            "path": "evaluators/eval-one/output/review-instructions-v3.md",
            "title": "Duplicate path should be skipped",
        },
        {
            "role": "review-instructions",
            "path": "evaluators/eval-two/review-instructions/checklist.md",
            "title": "   ",
            "description": "",
        },
        {"role": "review-instructions", "path": "../escape.md", "title": "Escape"},
        {"role": "review-instructions", "path": "/etc/passwd", "title": "Abs"},
        {"role": "review-instructions", "path": "https://example.com/guide.md", "title": "URL"},
        {"role": "review-instructions", "path": " javascript:alert(1)", "title": "Leading space"},
        {"role": "review-instructions", "path": "javascript:alert(1)", "title": "Scheme"},
        {"role": "review-instructions", "path": "guide.md\n", "title": "Control char"},
        {"role": "review-instructions", "path": "sub\\win.md", "title": "Backslash"},
    ]
    assert _probe_unit(artifacts) == [
        {
            "path": "evaluators/eval-one/output/review-instructions-v3.md",
            "title": "  Preserve stored spacing  ",
            "description": "How to review this run and approve an exact submission.",
        },
        {
            "path": "evaluators/eval-two/review-instructions/checklist.md",
            "title": "evaluators/eval-two/review-instructions/checklist.md",
            "description": None,
        },
    ]


def test_review_instructions_contract_and_viewer_wiring():
    roles_src = (VIEWER / "src" / "roles.ts").read_text(encoding="utf-8")
    trials_src = (VIEWER / "src" / "trials.ts").read_text(encoding="utf-8")
    app_src = (VIEWER / "src" / "app.ts").read_text(encoding="utf-8")
    css_src = (VIEWER / "style.css").read_text(encoding="utf-8")

    assert 'ROLE_REVIEW_INSTRUCTIONS = "review-instructions"' in roles_src
    assert '"review-instructions"' in trials_src
    assert trials_src.index('"what-this-run-does"') < trials_src.index('"review-instructions"')
    assert trials_src.index('"review-instructions"') < trials_src.index('"run-details"')
    assert "ROLE_REVIEW_INSTRUCTIONS" in app_src
    assert "reviewInstructions(" in app_src
    assert "review-guide-part review-instructions" in app_src
    assert ".review-instructions-title > a[title]" in app_src
    assert "innerHTML" not in app_src
    assert ".review-instructions-title" in css_src
    assert ".review-instructions-title .print-path" in css_src


def _write_run(
    store: Path,
    work: Path,
    run_id: str,
    *,
    with_instructions: bool,
) -> Path:
    src = work.parent / f"src-{run_id}"
    src.mkdir(parents=True, exist_ok=True)
    result_file = src / "result.json"
    result_file.write_text(
        json.dumps(
            {
                "format": "livingproof-evaluator-result/2.0.0",
                "verdict": "PASS",
                "summary": "All checks passed.",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    scenario_file = src / "scenario.json"
    scenario_file.write_text(
        json.dumps(
            {
                "title": "Hallway walk",
                "description": "Walk cleanly down the hallway.",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    writer = RunWriter(work, run_id=run_id)
    writer.add_file(
        scenario_file,
        "x-scenario-description",
        title="Hallway walk",
        description="Walk cleanly down the hallway.",
        producer="verifier",
        dest="scenario.json",
    )
    writer.add_file(
        result_file,
        ROLE_EVALUATOR_RESULT,
        title="Evaluator result",
        description="Stored evaluator decision.",
        producer="eval-one",
        dest="evaluators/eval-one/result.json",
    )
    writer.add_evaluator(
        "eval-one",
        title="Evaluator One",
        version="1.0.0",
        verdict="PASS",
        result_format="livingproof-evaluator-result/2.0.0",
    )
    if with_instructions:
        guide_file = src / "review-instructions-v3.md"
        guide_file.write_bytes(
            b"# Review Instructions\n\nInspect the evidence and record the verdict.\n"
        )
        writer.add_file(
            guide_file,
            ROLE_REVIEW_INSTRUCTIONS,
            title="  Review guide  ",
            description="How to review this run and approve an exact submission.",
            producer="eval-one",
            dest="evaluators/eval-one/output/review-instructions-v3.md",
        )
        second_result = src / "result-two.json"
        second_result.write_text(result_file.read_text(encoding="utf-8"), encoding="utf-8")
        writer.add_file(
            second_result,
            ROLE_EVALUATOR_RESULT,
            title="Second evaluator result",
            description="Stored second evaluator decision.",
            producer="eval-two",
            dest="evaluators/eval-two/result.json",
        )
        writer.add_evaluator(
            "eval-two",
            title="Evaluator Two",
            version="1.0.0",
            verdict="PASS",
            result_format="livingproof-evaluator-result/2.0.0",
        )
        second_file = src / "checklist.md"
        second_file.write_text("# Checklist\n", encoding="utf-8")
        writer.add_file(
            second_file,
            ROLE_REVIEW_INSTRUCTIONS,
            title="Second evaluator checklist",
            description="Use these checks alongside the first guide.",
            producer="eval-two",
            dest="evaluators/eval-two/review-instructions/checklist.md",
        )
    writer.finish(
        trial="hallway-walk",
        verdict="PASS",
        started_at="2026-12-10T09:00:00Z",
    )
    return save_run(store, work)


def test_review_instructions_render_near_top_on_live_and_nojs_printable_pages(tmp_path: Path):
    chrome = _chrome()
    run_with = "01a29000-0000-7000-8000-000000000001"
    run_without = "01a29000-0000-7000-8000-000000000002"
    store = tmp_path / "results"
    _write_run(store, tmp_path / "work-with", run_with, with_instructions=True)
    _write_run(store, tmp_path / "work-without", run_without, with_instructions=False)

    report = tmp_path / "report"
    assemble(store, report)
    prerender = subprocess.run(
        ["node", str(PRERENDER), "--chrome", chrome, "--report", str(report)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert prerender.returncode == 0, prerender.stderr

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        partial(_QuietHandler, directory=str(report)),
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        payload = {
            "mode": "browser",
            "chrome": chrome,
            "live": [
                f"{base}index.html#run={run_with}",
                f"{base}index.html#run={run_without}",
            ],
            "static": [
                f"{base}print/{run_with}/index.html",
                f"{base}print/{run_without}/index.html",
            ],
        }
        done = subprocess.run(
            ["node", "--experimental-strip-types", str(PROBE)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
            timeout=90,
        )
        assert done.returncode == 0, done.stderr
        got = json.loads(done.stdout)

        live_with, live_without = got["live"]
        static_with, static_without = got["static"]

        for view in (live_with, static_with):
            assert view["hasCard"] is True
            assert view["cardLabelCount"] == 0
            assert view["cardKinds"][:3] == [
                "Summary",
                "what-this-run-does",
                "Run details",
            ]
            assert view["guideHeading"] == "How to review this run"
            assert len(view["items"]) == 2
            assert view["items"][0]["headingId"] == "review-instructions"
            assert view["items"][0]["text"] == "  Review guide  "
            assert (
                view["items"][0]["titleAttr"]
                == "evaluators/eval-one/output/review-instructions-v3.md"
            )
            assert (
                view["items"][0]["description"]
                == "How to review this run and approve an exact submission."
            )
            assert view["items"][1]["headingId"] == "review-instructions-2"
            assert view["items"][1]["text"] == "Second evaluator checklist"
            assert (
                view["items"][1]["titleAttr"]
                == "evaluators/eval-two/review-instructions/checklist.md"
            )
            assert view["items"][1]["description"] == "Use these checks alongside the first guide."

        assert (
            live_with["items"][0]["href"]
            == f"runs/{run_with}/evaluators/eval-one/output/review-instructions-v3.md"
        )
        assert static_with["scripts"] == 0
        assert static_with["frames"] == 0
        assert (
            static_with["items"][0]["printPath"]
            == "evaluators/eval-one/output/review-instructions-v3.md"
        )
        static_href = static_with["items"][0]["href"]
        assert static_href
        target_url = urljoin(f"{base}print/{run_with}/index.html", static_href)
        with urlopen(target_url) as resp:
            assert resp.status == 200
            assert b"# Review Instructions" in resp.read()

        # Without stored instructions the part stays and says so.
        assert live_without["hasCard"] is True
        assert static_without["hasCard"] is True
        assert live_without["items"] == []
        assert live_without["cardKinds"][:3] == ["Summary", "what-this-run-does", "Run details"]
        assert static_without["cardKinds"][:3] == ["Summary", "what-this-run-does", "Run details"]
    finally:
        server.shutdown()
        server.server_close()
