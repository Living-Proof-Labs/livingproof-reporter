# SPDX-License-Identifier: Apache-2.0
"""Evaluator cards use the display fields already stored on the run and the result."""

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "evaluator_cards_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
CARD_FIELDS = {
    "id",
    "version",
    "verdict",
    "title",
    "purpose",
    "iconSvg",
    "findings",
    "scenarioVerdict",
    "scenarioSummary",
}

# Skips without node locally, but fails in CI (see conftest.require_node).
pytestmark = pytest.mark.usefixtures("node")


def _load(case: str) -> tuple[dict, dict, dict]:
    store = ROOT / "fixtures" / "system-test" / case
    index = json.loads((store / "index.json").read_text(encoding="utf-8"))
    manifest = index["runs"][0]["manifest"]
    run = json.loads((store / manifest).read_text(encoding="utf-8"))
    (evaluator,) = run["evaluators"]
    result_path = store / "runs" / run["id"] / evaluator["artifacts"][0]
    result = json.loads(result_path.read_text(encoding="utf-8"))
    return run, evaluator, result


def _card(evaluator: dict, result: dict | None) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps({"evaluator": evaluator, "result": result}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_fail_card_uses_the_stored_display_fields():
    run, evaluator, result = _load("fail")
    card = _card(evaluator, result)
    assert set(card) == CARD_FIELDS
    assert run["verdict"] == "FAIL"
    assert card["id"] == "mock-evaluator-fail"
    assert card["version"] == "0.0.0"
    assert card["verdict"] == "FAIL"
    assert card["title"] == "Mock fail"
    assert card["purpose"].startswith("Test fixture only.")
    assert card["iconSvg"].startswith("<svg")
    assert card["iconSvg"].endswith("</svg>")
    assert card["findings"] == [
        {
            "text": "Test fixture only. Mock evaluators check nothing. Mock fail always fails.",
            "severity": "Needs attention",
        }
    ]
    assert card["scenarioVerdict"] == "FAIL"
    assert card["scenarioSummary"].endswith("Mock fail always fails.")


def test_pass_card_shows_the_scenario_and_not_the_success_copy():
    _run, evaluator, result = _load("pass")
    card = _card(evaluator, result)
    assert card["title"] == "Mock pass"
    assert card["verdict"] == "PASS"
    assert card["findings"] == []
    assert card["scenarioVerdict"] == "PASS"
    assert card["scenarioSummary"].endswith("Mock pass always passes.")
    assert result["descriptor"]["success_copy"] not in json.dumps(card)
    assert card["iconSvg"].startswith("<svg")


def test_advisory_card_has_no_scenario_and_skips_the_advisory_text():
    run, evaluator, result = _load("advisory")
    card = _card(evaluator, result)
    assert run["verdict"] == "INCONCLUSIVE"
    assert card["title"] == "Mock advisory"
    assert card["verdict"] == "INCONCLUSIVE"
    assert card["purpose"].endswith("It checks nothing.")
    assert card["findings"] == []
    assert card["scenarioVerdict"] is None
    assert card["scenarioSummary"] is None
    assert result["advisory"]["summary"] not in json.dumps(card)
    assert "descriptor" not in card


def test_a_result_without_a_descriptor_keeps_the_run_fields():
    run = json.loads(
        (
            ROOT
            / "fixtures"
            / "local"
            / "runs"
            / "01a24dff-cd13-73cb-8d89-83c148deaabc"
            / "run.json"
        ).read_text(encoding="utf-8")
    )
    result = json.loads(
        (
            ROOT
            / "fixtures"
            / "local"
            / "runs"
            / "01a24dff-cd13-73cb-8d89-83c148deaabc"
            / "evaluators"
            / "fixture-evaluator"
            / "local-fixture-trial.json"
        ).read_text(encoding="utf-8")
    )
    (evaluator,) = run["evaluators"]
    card = _card(evaluator, result)
    assert card["id"] == "fixture-evaluator"
    assert card["version"] == "1.0.0"
    assert card["verdict"] == "PASS"
    assert card["title"] == "fixture-evaluator"
    assert card["purpose"] is None
    assert card["iconSvg"] is None
    assert card["findings"] == []
    assert card["scenarioVerdict"] is None
    assert "conclusion" not in card


def test_an_icon_with_a_script_is_not_a_picture():
    card = _card(
        {"id": "example", "version": "1", "verdict": "FAIL"},
        {
            "descriptor": {
                "title": "Example",
                "icon": "<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
            },
            "scenario": {"verdict": "FAIL", "summary": "Stopped."},
        },
    )
    assert card["title"] == "Example"
    assert card["iconSvg"] is None
    assert card["scenarioSummary"] == "Stopped."


def test_the_shipped_page_draws_cards_and_stacks_on_a_narrow_screen():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    style = (STATIC / "style.css").read_text(encoding="utf-8")
    source = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    assert "evaluator-card" in app
    assert "json-block" not in app
    assert "Run verdict" in app
    assert ".evaluator-card" in style
    banner = (STATIC / "run-files.js").read_bytes()
    assert banner.startswith(b"// SPDX-License-Identifier: Apache-2.0\n")
    wrap = ".meta-table td,\n.panel a,\n.finding-severity,\n.badge {\n  overflow-wrap: anywhere;\n}"
    for text in (style, source):
        assert "@media (max-width: 720px)" in text
        assert "grid-template-columns: minmax(260px, 1fr) minmax(0, 2fr)" in text
        assert "grid-template-columns: minmax(0, 1fr)" in text
        assert ".layout > .panel {\n  min-width: 0;\n}" in text
        assert wrap in text
