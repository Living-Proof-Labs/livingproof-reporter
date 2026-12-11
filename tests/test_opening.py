# SPDX-License-Identifier: Apache-2.0
"""The first card of a run opens on its stored name, time, and evaluators."""

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "opening_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
G1 = ROOT / "fixtures" / "design" / "g1-hallway"
PASS = ROOT / "fixtures" / "system-test" / "pass"

pytestmark = pytest.mark.usefixtures("node")


def _open(run: dict | None, started_at: object, finding_counts: list[int]) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps({"run": run, "time": started_at, "findingCounts": finding_counts}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _run(store: Path) -> dict:
    index = json.loads((store / "index.json").read_text(encoding="utf-8"))
    manifest = index["runs"][0]["manifest"]
    return json.loads((store / manifest).read_text(encoding="utf-8"))


def _finding_count(result: dict) -> int:
    descriptor = result.get("descriptor")
    findings = descriptor.get("findings") if isinstance(descriptor, dict) else None
    if not isinstance(findings, list):
        return 0
    return sum(1 for item in findings if isinstance(item, dict) and item.get("text"))


def test_the_opening_uses_the_stored_name_and_start_time():
    hallway = _run(G1)
    opened = _open(hallway, hallway["started_at"], [7])
    assert opened["title"] == "unitree-g1-stock-mujoco-hallway"
    assert opened["time"]["missing"] is False
    assert opened["time"]["shown"]["datetime"] == "2026-12-10T08:57:32Z"
    assert opened["time"]["shown"]["text"]

    named = _open({"id": "run-id", "trial": {"name": "named-trial"}}, None, [])
    assert named["title"] == "named-trial"
    assert named["time"]["missing"] is True
    assert named["time"]["shown"] is None
    assert named["line"] is None

    id_only = _open({"id": "run-id", "trial": {}}, "", [])
    assert id_only["title"] == "run-id"
    blank = _open({}, None, [])
    assert blank["title"] == ""

    raw = _open(hallway, "not-a-time", [])
    assert raw["time"]["missing"] is False
    assert raw["time"]["shown"]["datetime"] is None
    assert raw["time"]["shown"]["text"] == "not-a-time"


def test_the_satisfaction_line_counts_stored_findings():
    quiet = _open(None, None, [0, 0])
    assert quiet["line"] == {
        "quiet": True,
        "text": "All 2 evaluators are satisfied.",
    }
    one = _open(None, None, [0])
    assert one["line"]["text"] == "The evaluator is satisfied."
    several = _open(None, None, [0, 0, 0])
    assert several["line"]["text"] == "All 3 evaluators are satisfied."
    single = _open(None, None, [1])
    assert single["line"] == {
        "quiet": False,
        "text": "1 evaluator reported 1 problem.",
    }
    mixed = _open(None, None, [2, 1])
    assert mixed["line"]["text"] == "2 evaluators reported 3 problems."
    hallway = _run(G1)
    result_path = G1 / "runs" / hallway["id"] / hallway["evaluators"][0]["artifacts"][0]
    result = json.loads(result_path.read_text(encoding="utf-8"))
    count = _finding_count(result)
    assert count == 7
    problems = _open(hallway, hallway["started_at"], [count])
    assert problems["line"] == {
        "quiet": False,
        "text": "1 evaluator reported 7 problems.",
    }
    passed = _run(PASS)
    passed_result = json.loads(
        (PASS / "runs" / passed["id"] / passed["evaluators"][0]["artifacts"][0]).read_text(
            encoding="utf-8"
        )
    )
    assert _finding_count(passed_result) == 0
    assert _open(passed, passed.get("started_at"), [0])["line"]["text"] == (
        "The evaluator is satisfied."
    )


def test_the_page_opens_on_the_run_and_keeps_a_run_switch():
    pages = [
        (ROOT / "viewer" / "index.html").read_text(encoding="utf-8"),
        (STATIC / "index.html").read_text(encoding="utf-8"),
    ]
    sources = [
        (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8"),
        (STATIC / "app.js").read_text(encoding="utf-8"),
    ]
    styles = [
        (ROOT / "viewer" / "style.css").read_text(encoding="utf-8"),
        (STATIC / "style.css").read_text(encoding="utf-8"),
    ]
    helper = (ROOT / "viewer" / "src" / "opening.ts").read_text(encoding="utf-8")
    for page in pages:
        main = page[page.index("<main") : page.index("</main>")]
        assert main.index('id="run-detail"') < main.index('id="run-switch"')
        assert 'id="run-switch" class="card run-switch" hidden' in main
        assert 'id="runs-list"' in main
        assert 'id="runs-heading">Runs</h2>' in main
        assert '<h2 id="runs-heading">Runs</h2>\n      <div id="runs-status"' not in page
    for text in sources:
        detail_at = text.index("function renderRunDetail")
        detail = text[detail_at : text.index("function loadRun", detail_at)]
        assert 'className = "card opening"' in detail
        assert 'id = "opening-title"' in detail
        assert 'className = "run-title"' in detail
        assert 'textContent = "Time not recorded"' in text
        assert 'className = "run-time is-missing"' in text
        assert "openingTimeLine(run && run.started_at)" in detail
        assert detail.index("renderEvaluators") < detail.index('sectionCard("Summary")')
        assert 'sectionCard("Evaluators")' not in detail
        assert "switchEl.hidden = runs.length < 2" in text
        assert 'className = "evaluators-label"' in text
        assert 'textContent = "Evaluators"' in text
        assert 'className = line.quiet ? "callout-ok" : "callout-headline"' in text
        assert "satisfactionLine" in text
        assert "chosen = -1" in text
        assert "panel.hidden = true" in text
        assert "chosen === index ? -1 : index" in text
        assert "select(chosen)" not in text
        evaluators = text[
            text.index("function renderEvaluators") : text.index("function trialsTable")
        ]
        assert evaluators.index("appendChild(panels)") < evaluators.index("appendChild(note)")
        assert "insertBefore(note, panels)" not in evaluators
        assert 'className = "eval-glyph"' in text
        assert "--mark-icon" in text
        assert "innerHTML" not in text
    for text in styles:
        assert ".card > h2.run-title" in text
        assert "text-transform: none" in text
        assert ".run-time.is-missing" in text
        assert ".evaluators-label" in text
        assert "text-transform: uppercase" in text
        assert ".callout-ok" in text
        assert ".callout-headline" in text
        assert "border: 1px solid color-mix(in srgb, var(--link) 70%, var(--border));" in text
        assert "border: 1px solid transparent" not in text
    assert "The evaluator is satisfied." in helper
    assert "All " in helper
    assert "evaluators are satisfied." in helper
    assert "reported " in helper
    assert "innerHTML" not in helper
