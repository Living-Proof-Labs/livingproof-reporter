# SPDX-License-Identifier: Apache-2.0
"""Evaluator cards use the display fields already stored on the run and the result."""

import hashlib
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
    "checks",
    "notChecked",
    "settings",
    "scenarioVerdict",
    "scenarioSummary",
    "origin",
    "line",
    "inputs",
}

DESIGN = ROOT / "fixtures" / "design" / "g1-hallway"
DESIGN_SHA256 = {
    "index.json": "1d2aeb93f31b780f06c5639c7e6d9484fe6f2f885310fdafcbd754c5c7ed8e80",
    "runs/01a25f2c-0fd3-7286-9922-c10e236e02be/run.json": (
        "09c1bb27e5decda20b4b51d3e1b95a2d775cbabe8d5540449e4e1646f7c50e65"
    ),
    "runs/01a25f2c-0fd3-7286-9922-c10e236e02be/evaluators/"
    "example-clearance-check/unitree-g1-stock-mujoco-hallway.json": (
        "2479acf68334f757f9e5c5affe92581f4ee46c2abe5d10a403c534a42df0055f"
    ),
    "runs/01a25f2c-0fd3-7286-9922-c10e236e02be/trials/"
    "unitree-g1-stock-mujoco-hallway/evidence-manifest/manifest.json": (
        "600c923f7a9809ec6afc3e371579adf85a979abe888a940d999204957ccf3c86"
    ),
    "runs/01a25f2c-0fd3-7286-9922-c10e236e02be/trials/"
    "unitree-g1-stock-mujoco-hallway/observation/observations.mcap": (
        "cedcc48bd89ea530c39762248dab5c204878b00b77db0141771e1b11bd5cff5a"
    ),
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


def _assert_no_stored_facts(card: dict) -> None:
    assert card["checks"] == []
    assert card["notChecked"] == []
    assert card["settings"] == []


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
    assert "source" not in result["descriptor"]
    assert result["evaluator"]["publisher"] == "Living Proof Labs (mock)"
    assert result["descriptor"]["tier"] == "verdict"
    assert result["timestamps"]["started_at"] == "2026-12-09T23:41:35Z"
    assert result["timestamps"]["completed_at"] == "2026-12-09T23:41:35Z"
    assert card["origin"] == (
        "Published by Living Proof Labs (mock) · Tier Verdict · Graded 2026-12-09T23:41:35Z"
    )
    assert card["origin"].count("2026-12-09T23:41:35Z") == 1
    assert "Test fixture" not in card["origin"]
    assert "Dec" not in card["origin"]
    _assert_no_stored_facts(card)


def test_pass_card_shows_the_scenario_and_not_the_success_copy():
    _run, evaluator, result = _load("pass")
    card = _card(evaluator, result)
    assert card["title"] == "Mock pass"
    assert card["verdict"] == "PASS"
    assert card["findings"] == []
    assert card["scenarioVerdict"] == "PASS"
    assert card["scenarioSummary"].endswith("Mock pass always passes.")
    assert "source" not in result["descriptor"]
    assert result["timestamps"]["completed_at"] == "2026-12-09T23:41:33Z"
    assert card["origin"] == (
        "Published by Living Proof Labs (mock) · Tier Verdict · Graded 2026-12-09T23:41:33Z"
    )
    assert result["descriptor"]["success_copy"] not in json.dumps(card)
    assert card["iconSvg"].startswith("<svg")
    _assert_no_stored_facts(card)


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
    assert result["descriptor"]["tier"] == "observation"
    assert result["timestamps"]["completed_at"] == "2026-12-09T23:41:33Z"
    assert card["origin"] == (
        "Published by Living Proof Labs (mock) · Tier Observation · Graded 2026-12-09T23:41:33Z"
    )
    assert result["advisory"]["summary"] not in json.dumps(card)
    assert "descriptor" not in card
    _assert_no_stored_facts(card)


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
    assert "publisher" not in result["evaluator"]
    assert "descriptor" not in result
    assert "timestamps" not in result
    assert run["started_at"] == "2026-12-07T00:55:39Z"
    assert run["provenance"]["completed_at"] == "2026-12-07T00:55:39Z"
    assert card["origin"] is None
    assert "2026-12-07" not in json.dumps(card)
    _assert_no_stored_facts(card)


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


def _stored_fact_rows(facts: list[dict], state: str) -> list[dict]:
    return [
        {
            "state": item["state"],
            "label": item["label"],
            "detail": item["detail"],
            "usesDefault": False,
        }
        for item in facts
        if item["state"] == state
    ]


def test_g1_hallway_design_fixture_matches_its_readme_digests():
    files = sorted(
        path.relative_to(DESIGN).as_posix() for path in DESIGN.rglob("*") if path.is_file()
    )
    assert files == sorted(DESIGN_SHA256)
    for rel, digest in DESIGN_SHA256.items():
        assert hashlib.sha256((DESIGN / rel).read_bytes()).hexdigest() == digest


def test_g1_hallway_card_shows_stored_facts_and_no_scenario():
    index = json.loads((DESIGN / "index.json").read_text(encoding="utf-8"))
    (entry,) = index["runs"]
    assert entry["verdict"] == "INCONCLUSIVE"
    assert entry["trial"]["name"] == "unitree-g1-stock-mujoco-hallway"
    run = json.loads((DESIGN / entry["manifest"]).read_text(encoding="utf-8"))
    assert run["verdict"] == "INCONCLUSIVE"
    (evaluator,) = run["evaluators"]
    assert evaluator["id"] == "example-clearance-check"
    result = json.loads((DESIGN / "runs" / run["id"] / evaluator["artifacts"][0]).read_text())
    facts = result["descriptor"]["facts"]
    card = _card(evaluator, result)
    assert card["title"] == "Example Clearance Check"
    assert card["verdict"] == "INCONCLUSIVE"
    assert card["purpose"].startswith("Example data \u2014 fictional runs for design.")
    assert card["checks"] == []
    assert card["notChecked"] == _stored_fact_rows(facts, "not_checked")
    assert len(card["notChecked"]) == 2
    assert card["settings"] == _stored_fact_rows(facts, "setting")
    assert len(card["settings"]) == 1
    assert {item["state"] for item in facts} == {"not_checked", "setting"}
    assert card["findings"] == []
    assert card["scenarioVerdict"] is None
    assert card["scenarioSummary"] is None
    assert result["evaluator"]["publisher"] == "Living Proof Labs (example data)"
    assert result["descriptor"]["source"] == "Living Proof Labs (example data)"
    assert result["timestamps"]["completed_at"] == "2026-12-10T08:57:33Z"
    assert card["origin"] == (
        "Published by Living Proof Labs (example data) \u00b7 Tier Verdict"
        " \u00b7 Graded 2026-12-10T08:57:33Z"
    )
    assert "Dec" not in card["origin"]
    assert "scenario" not in result


def test_facts_keep_stored_rows_and_drop_anything_incomplete():
    card = _card(
        {"id": "example", "version": "1", "verdict": "INCONCLUSIVE"},
        {
            "descriptor": {
                "title": "Example",
                "facts": [
                    {"state": "passed", "label": "One", "detail": "Ran cleanly."},
                    {"state": "failed", "label": "Two", "detail": "It failed."},
                    {"state": "not_checked", "label": "Three", "detail": "Nothing applied."},
                    {
                        "state": "setting",
                        "label": "Longest gap allowed",
                        "detail": "0.05 s",
                        "default": True,
                    },
                    {"state": "mystery", "label": "Drop", "detail": "Unknown state."},
                    {"state": "passed", "label": "", "detail": "Missing label."},
                    {"state": "passed", "label": "Missing detail"},
                    "not-an-object",
                    {"state": "passed", "label": "Four", "detail": "Also ran cleanly."},
                ],
            }
        },
    )
    assert card["checks"] == [
        {
            "state": "failed",
            "label": "Two",
            "detail": "It failed.",
            "usesDefault": False,
        },
        {
            "state": "passed",
            "label": "One",
            "detail": "Ran cleanly.",
            "usesDefault": False,
        },
        {
            "state": "passed",
            "label": "Four",
            "detail": "Also ran cleanly.",
            "usesDefault": False,
        },
    ]
    assert card["notChecked"] == [
        {
            "state": "not_checked",
            "label": "Three",
            "detail": "Nothing applied.",
            "usesDefault": False,
        }
    ]
    assert card["settings"] == [
        {
            "state": "setting",
            "label": "Longest gap allowed",
            "detail": "0.05 s",
            "usesDefault": True,
        }
    ]
    rendered = json.dumps(card)
    assert "Drop" not in rendered
    assert "Missing label" not in rendered
    assert "Missing detail" not in rendered
    assert card["origin"] is None


def test_origin_shows_stored_publisher_and_tier_and_leaves_the_rest_off():
    agreed = _card(
        {"id": "example", "version": "1", "verdict": "PASS"},
        {
            "evaluator": {"publisher": "Same Lab"},
            "descriptor": {"source": "Same Lab", "kind": "Test fixture", "tier": ""},
            "timestamps": {"completed_at": "2026-12-10T08:57:33Z"},
        },
    )
    assert agreed["origin"] == "Published by Same Lab · Graded 2026-12-10T08:57:33Z"
    assert "Test fixture" not in agreed["origin"]

    source_only = _card(
        {"id": "example", "version": "1", "verdict": "PASS"},
        {"descriptor": {"source": "Only Source", "tier": "health_finding"}},
    )
    assert source_only["origin"] == "Published by Only Source · Tier Health finding"

    disagreed = _card(
        {"id": "example", "version": "1", "verdict": "INCONCLUSIVE"},
        {
            "evaluator": {"publisher": "Living Proof Labs", "kind": "integrity"},
            "descriptor": {"source": "Someone else", "tier": "review", "kind": "Test system"},
        },
    )
    assert disagreed["origin"] == (
        "Published by Living Proof Labs · Source Someone else · Tier Review"
    )
    assert "integrity" not in disagreed["origin"]
    assert "Test system" not in disagreed["origin"]

    unknown = _card(
        {"id": "example", "version": "1", "verdict": "PASS"},
        {"descriptor": {"tier": "custom_tier"}},
    )
    assert unknown["origin"] == "Tier custom_tier"

    absent = _card(
        {"id": "example", "version": "1", "verdict": "PASS"},
        {"evaluator": {"publisher": ""}, "descriptor": {"source": "", "tier": 1}},
    )
    assert absent["origin"] is None
    assert _card({"id": "example", "version": "1", "verdict": "PASS"}, None)["origin"] is None


def test_graded_time_is_the_stored_completed_at():
    example = {"id": "example", "version": "1", "verdict": "PASS"}
    graded = _card(example, {"timestamps": {"completed_at": "2026-12-10T08:57:33Z"}})
    assert graded["origin"] == "Graded 2026-12-10T08:57:33Z"

    both = _card(
        example,
        {
            "timestamps": {
                "started_at": "2026-12-10T08:00:00Z",
                "completed_at": "2026-12-10T08:57:33Z",
            }
        },
    )
    assert both["origin"] == "Graded 2026-12-10T08:57:33Z"
    assert "08:00:00Z" not in both["origin"]

    started_only = _card(example, {"timestamps": {"started_at": "2026-12-10T08:57:33Z"}})
    assert started_only["origin"] is None

    with_publisher = _card(
        {"id": "example", "version": "1", "verdict": "INCONCLUSIVE"},
        {
            "evaluator": {"publisher": "Living Proof Labs"},
            "descriptor": {"tier": "test_system_status"},
            "timestamps": {"completed_at": "2026-12-10T08:57:33Z"},
        },
    )
    assert with_publisher["origin"] == (
        "Published by Living Proof Labs · Tier Test-system status · Graded 2026-12-10T08:57:33Z"
    )
    assert "Dec" not in with_publisher["origin"]
    assert "EST" not in with_publisher["origin"]

    raw = _card(example, {"timestamps": {"completed_at": "2026-12-10T08:57:33Z <img>"}})
    assert raw["origin"] == "Graded 2026-12-10T08:57:33Z <img>"

    blank = _card(
        example,
        {"timestamps": {"completed_at": "", "started_at": "2026-12-07T00:55:39Z"}},
    )
    assert blank["origin"] is None
    for value in (None, [], "2026-12-10T08:57:33Z", 1, {"completed_at": None}):
        assert _card(example, {"timestamps": value})["origin"] is None
    number = _card(example, {"timestamps": {"completed_at": 1765357053}})
    assert number["origin"] is None


def test_the_shipped_page_draws_cards_and_stacks_on_a_narrow_screen():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    style = (STATIC / "style.css").read_text(encoding="utf-8")
    source = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    assert "evaluator-card" in app
    assert "evaluator-origin" in app
    assert "Published by " in app
    assert "Graded " in app
    assert "innerHTML" not in app
    assert "json-block" not in app
    assert "Run verdict" in app
    assert "Checks" in app
    assert "Not checked" in app
    assert "Settings used" in app
    assert "rows.length === 0" in app
    assert ".evaluator-card" in style
    fact_wrap = ".fact-label,\n.fact-detail {\n  margin: 0;\n  overflow-wrap: anywhere;\n}"
    origin = ".evaluator-id,\n.evaluator-origin {\n  margin-top: 0.15rem;\n  font-size: 0.85rem;\n}"
    origin_wrap = (
        ".evaluator-id,\n"
        ".evaluator-origin {\n"
        "  margin: 0;\n"
        "  color: var(--muted);\n"
        "  overflow-wrap: anywhere;\n"
        "}"
    )
    for text in (style, source):
        assert fact_wrap in text
        assert origin in text
        assert origin_wrap in text
    banner = (STATIC / "run-files.js").read_bytes()
    assert banner.startswith(b"// SPDX-License-Identifier: Apache-2.0\n")
    page = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    for text in (app, page):
        assert 'className = "eval-row"' in text
        assert 'mark.className = "eval-mark"' in text
        assert 'document.createElement("summary")' in text
        assert 'className = "eval-face"' in text
        assert 'className = "eval-name"' in text
        assert "eval-pip" in text
        assert 'setAttribute("role", "tablist")' in text
        assert 'setAttribute("role", "tab")' in text
        assert 'const title = document.createElement("h3");' in text
        assert 'document.createElement("h5")' not in text
        assert "innerHTML" not in text
    face = (
        ".eval-face {\n"
        "  position: relative;\n"
        "  width: 2.35rem;\n"
        "  height: 2.35rem;\n"
        "  display: grid;\n"
        "  place-items: center;\n"
        "  border-radius: 999px;\n"
    )
    for text in (style, source):
        assert face in text
        assert ".eval-pip.pip-INCONCLUSIVE" in text
        assert ".eval-tabpanel[hidden]" in text
    wrap = ".meta-table td,\n.card a,\n.finding-severity,\n.badge {\n  overflow-wrap: anywhere;\n}"
    column = ".report > .card,\n.report-cards,\n.report-cards > .card {\n  min-width: 0;\n}"
    for text in (style, source):
        assert "@media (max-width: 720px)" in text
        assert "minmax(260px, 1fr) minmax(0, 2fr)" not in text
        assert column in text
        assert wrap in text


def test_the_card_keeps_the_evaluator_line_and_the_files_it_read():
    history = ROOT / "fixtures" / "design" / "history-example"
    run_id = "01a257b4-5208-7ea2-9d26-934b484e73cf"
    run = json.loads((history / "runs" / run_id / "run.json").read_text(encoding="utf-8"))
    failed = next(item for item in run["evaluators"] if item["verdict"] == "FAIL")
    result = json.loads(
        (history / "runs" / run_id / failed["artifacts"][0]).read_text(encoding="utf-8")
    )
    card = _card(failed, result)
    # A failed result's line is its first stored finding, word for word.
    assert card["line"] == result["descriptor"]["findings"][0]["text"]
    assert card["inputs"]
    assert all(set(item) == {"role", "uri", "sha256"} for item in card["inputs"])
    assert [item["uri"] for item in card["inputs"]] == [item["uri"] for item in result["inputs"]]
    quiet = next(item for item in run["evaluators"] if item["verdict"] == "PASS")
    quiet_result = json.loads(
        (history / "runs" / run_id / quiet["artifacts"][0]).read_text(encoding="utf-8")
    )
    assert _card(quiet, quiet_result)["line"] == quiet_result["descriptor"]["success_copy"]
    assert _card(quiet, None)["line"] is None
    assert _card(quiet, None)["inputs"] == []
