# SPDX-License-Identifier: Apache-2.0
"""Evaluator cards use the display fields already stored on the run and the result."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest
from livingproof_results import RunWriter, save_run

from livingproof_reporter.server import create_server

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "evaluator_cards_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
CARD_FIELDS = {
    "id",
    "version",
    "verdict",
    "participation",
    "title",
    "purpose",
    "iconSvg",
    "findings",
    "checks",
    "notChecked",
    "settings",
    "origin",
    "line",
    "advisorySummary",
    "advisoryDetails",
    "inputs",
}

DESIGN = ROOT / "fixtures" / "design" / "g1-hallway"

# Skips without node locally, but fails in CI (see conftest.require_node).
pytestmark = pytest.mark.usefixtures("node")


def _load(case: str) -> tuple[dict, dict, dict]:
    store = ROOT / "fixtures" / "system-test" / case
    index = json.loads((store / "index.json").read_text(encoding="utf-8"))
    manifest = index["runs"][0]["manifest"]
    run = json.loads((store / manifest).read_text(encoding="utf-8"))
    (evaluator,) = run["evaluators"]
    result_path = (
        store
        / "runs"
        / run["id"]
        / next(
            artifact["path"]
            for artifact in run["artifacts"]
            if artifact["role"] == "evaluator-result" and artifact["producer"] == evaluator["id"]
        )
    )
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
    assert card["line"] == card["findings"][0]["text"]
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


def test_pass_card_uses_the_stored_success_copy_and_ignores_any_scenario_block():
    _run, evaluator, result = _load("pass")
    card = _card(evaluator, result)
    assert card["title"] == "Mock pass"
    assert card["verdict"] == "PASS"
    assert card["findings"] == []
    assert card["line"] == result["descriptor"]["success_copy"]
    assert "Mock pass always passes." not in json.dumps(card)
    assert "source" not in result["descriptor"]
    assert result["timestamps"]["completed_at"] == "2026-12-09T23:41:33Z"
    assert card["origin"] == (
        "Published by Living Proof Labs (mock) · Tier Verdict · Graded 2026-12-09T23:41:33Z"
    )
    assert card["iconSvg"].startswith("<svg")
    _assert_no_stored_facts(card)


def test_advisory_card_renders_advisory_summary_and_details_while_keeping_stored_fields():
    run, evaluator, result = _load("advisory")
    card = _card(evaluator, result)
    assert run["verdict"] == "INCONCLUSIVE"
    assert card["title"] == "Mock advisory"
    assert card["verdict"] == "INCONCLUSIVE"
    assert card["purpose"].endswith("It checks nothing.")
    assert card["findings"] == []
    assert card["advisorySummary"] == result["advisory"]["summary"]
    assert card["advisoryDetails"] == result["advisory"]["details"]
    assert card["line"] == result["advisory"]["summary"]
    assert result["descriptor"]["tier"] == "observation"
    assert result["timestamps"]["completed_at"] == "2026-12-09T23:41:33Z"
    assert card["origin"] == (
        "Published by Living Proof Labs (mock) · Tier Observation · Graded 2026-12-09T23:41:33Z"
    )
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
            / "result.json"
        ).read_text(encoding="utf-8")
    )
    (evaluator,) = run["evaluators"]
    card = _card(evaluator, result)
    assert card["id"] == "fixture-evaluator"
    assert card["version"] == "1.0.0"
    assert card["verdict"] == "PASS"
    # No descriptor title: the card falls back to the run's stored evaluator title.
    assert evaluator["title"] == "Fixture evaluator"
    assert card["title"] == "Fixture evaluator"
    assert card["purpose"] is None
    assert card["iconSvg"] is None
    assert card["findings"] == []
    assert card["line"] is None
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
    assert card["line"] is None
    assert "Stopped." not in json.dumps(card)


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


def test_g1_hallway_card_shows_stored_facts_and_no_scenario():
    index = json.loads((DESIGN / "index.json").read_text(encoding="utf-8"))
    (entry,) = index["runs"]
    assert entry["verdict"] == "INCONCLUSIVE"
    assert entry["trial"]["name"] == "unitree-g1-stock-mujoco-hallway"
    run = json.loads((DESIGN / entry["manifest"]).read_text(encoding="utf-8"))
    assert run["verdict"] == "INCONCLUSIVE"
    (evaluator,) = run["evaluators"]
    assert evaluator["id"] == "example-clearance-check"
    result_rel = next(
        artifact["path"]
        for artifact in run["artifacts"]
        if artifact["role"] == "evaluator-result" and artifact["producer"] == evaluator["id"]
    )
    result = json.loads((DESIGN / "runs" / run["id"] / result_rel).read_text())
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
    assert "scenarioVerdict" not in card
    assert "scenarioSummary" not in card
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
    page = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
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
    assert "rows.length === 0" in page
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
    assert fact_wrap in source
    assert origin in source
    assert origin_wrap in source
    assert ".evaluator-origin" in style
    banner = (STATIC / "run-files.js").read_bytes()
    assert banner.startswith(b"// SPDX-License-Identifier: Apache-2.0\n")
    assert 'className = "eval-row"' in page
    assert 'mark.className = "eval-mark"' in page
    assert 'document.createElement("summary")' in page
    assert 'className = "eval-face"' in page
    assert 'className = "eval-name"' in page
    assert 'setAttribute("role", "tablist")' in page
    assert 'setAttribute("role", "tab")' in page
    assert 'const title = document.createElement("h3");' in page
    for text in (app, page):
        assert "eval-row" in text
        assert "eval-mark" in text
        assert "eval-face" in text
        assert "eval-name" in text
        assert "eval-pip" in text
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
    assert face in source
    assert ".eval-pip.pip-INCONCLUSIVE" in source
    assert ".eval-tabpanel[hidden]" in source
    wrap = ".meta-table td,\n.card a,\n.finding-severity,\n.badge {\n  overflow-wrap: anywhere;\n}"
    column = ".report > .card,\n.report-cards,\n.report-cards > .card {\n  min-width: 0;\n}"
    assert "@media (max-width: 720px)" in source
    assert "minmax(260px, 1fr) minmax(0, 2fr)" not in source
    assert column in source
    assert wrap in source
    assert ".eval-face{" in style
    assert ".eval-pip.pip-INCONCLUSIVE" in style
    assert ".eval-tabpanel[hidden]" in style
    assert "@media (width<=720px)" in style
    assert "minmax(260px, 1fr) minmax(0, 2fr)" not in style


def test_the_card_keeps_the_evaluator_line_and_the_files_it_read():
    history = ROOT / "fixtures" / "design" / "history-example"
    run_id = "01a257b4-5208-7ea2-9d26-934b484e73cf"
    run = json.loads((history / "runs" / run_id / "run.json").read_text(encoding="utf-8"))
    failed = next(item for item in run["evaluators"] if item["verdict"] == "FAIL")
    result = json.loads(
        (
            history
            / "runs"
            / run_id
            / next(
                artifact["path"]
                for artifact in run["artifacts"]
                if artifact["role"] == "evaluator-result" and artifact["producer"] == failed["id"]
            )
        ).read_text(encoding="utf-8")
    )
    card = _card(failed, result)
    # A failed result's line is its first stored finding, word for word.
    assert card["line"] == result["descriptor"]["findings"][0]["text"]
    assert card["inputs"]
    assert all(set(item) == {"role", "uri", "sha256"} for item in card["inputs"])
    assert [item["uri"] for item in card["inputs"]] == [item["uri"] for item in result["inputs"]]
    quiet = next(item for item in run["evaluators"] if item["verdict"] == "PASS")
    quiet_result = json.loads(
        (
            history
            / "runs"
            / run_id
            / next(
                artifact["path"]
                for artifact in run["artifacts"]
                if artifact["role"] == "evaluator-result" and artifact["producer"] == quiet["id"]
            )
        ).read_text(encoding="utf-8")
    )
    assert _card(quiet, quiet_result)["line"] == quiet_result["descriptor"]["success_copy"]
    assert _card(quiet, None)["line"] is None
    assert _card(quiet, None)["inputs"] == []


FORBIDDEN_VIEWER_PATTERNS = (
    r"\blivingproof-run-integrity\b",
    r"\blivingproof-scenario\b",
    r"\blivingproof-health\b",
    r"\blivingproof-mcp\b",
    r"\bexample-lantern-check\b",
    r"\bexample-path-check\b",
    r"\bexample-timing-check\b",
    r"\bexample-clearance-check\b",
    r"\bmock-evaluator\b",
    r"\bstored\.scenario\b",
    r"\brecord\.integrity\b",
    r"\bintegrity\.trials\b",
    r"\bscenarioVerdict\b",
    r"\bscenarioSummary\b",
    r"\bintegrityTrials\b",
    r"\brenderIntegrityTrials\b",
    r"\bloadIntegrityTrials\b",
    r"\bevaluator-scenario\b",
    r"\bscenario-summary\b",
    r"\btrials-status-heading\b",
)


def test_viewer_contains_no_evaluator_ids_or_evaluator_specific_result_fields():
    targets = [
        ROOT / "viewer" / "index.html",
        ROOT / "viewer" / "style.css",
        *sorted((ROOT / "viewer" / "src").glob("*.ts")),
        *(STATIC / name for name in ("index.html", "style.css", "app.js", "run-files.js")),
        *sorted((ROOT / "src" / "livingproof_reporter").glob("*.py")),
        *sorted((ROOT / "tools" / "printable").glob("*.py")),
        *sorted((ROOT / "tools" / "printable").glob("*.mjs")),
        *sorted((ROOT / "tools" / "printable").glob("*.sh")),
    ]
    offenders: list[str] = []
    compiled = [re.compile(pattern) for pattern in FORBIDDEN_VIEWER_PATTERNS]
    for path in targets:
        text = path.read_text(encoding="utf-8")
        for regex in compiled:
            if regex.search(text):
                offenders.append(f"{path.relative_to(ROOT)} matched {regex.pattern}")
    assert offenders == []


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    message = "Chrome or Chromium is needed to verify the generic card rendering"
    if os.environ.get("CI") == "true":
        pytest.fail(message + " (the GitHub ubuntu runner ships Google Chrome)")
    pytest.skip(message)


def _render_single_run(
    tmp_path: Path,
    name: str,
    result_doc: dict,
    *,
    verdict: str = "PASS",
    manifest_doc: dict | None = None,
) -> dict:
    run_id = "01a26c00-0000-7000-8000-000000000001"
    src_dir = tmp_path / f"src-{name}"
    src_dir.mkdir()
    result_file = src_dir / "result.json"
    result_file.write_text(json.dumps(result_doc, indent=2) + "\n", encoding="utf-8")
    writer = RunWriter(tmp_path / f"work-{name}", run_id=run_id)
    if manifest_doc is not None:
        manifest_file = src_dir / "manifest.json"
        manifest_file.write_text(json.dumps(manifest_doc, indent=2) + "\n", encoding="utf-8")
        writer.add_file(
            manifest_file,
            "evidence-manifest",
            title="Evidence index",
            description="Stored manifest.",
            producer="verifier",
            dest="evidence-manifest/manifest.json",
        )
    writer.add_file(
        result_file,
        "evaluator-result",
        title="Custom check result",
        description="Stored evaluator result.",
        producer="custom-check",
        dest="evaluators/custom-check/result.json",
    )
    writer.add_evaluator(
        "custom-check",
        title="Custom check",
        version="1.0.0",
        verdict=verdict,
        result_format="livingproof-evaluator-result/2.0.0",
    )
    writer.finish(
        trial="custom-trial",
        verdict=verdict,
        started_at="2026-12-10T08:57:33Z",
    )
    store = tmp_path / f"store-{name}"
    save_run(store, tmp_path / f"work-{name}")

    chrome = _chrome()
    server = create_server(store, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    try:
        done = subprocess.run(
            ["node", str(ROOT / "tests" / "visible_probe.mjs")],
            input=json.dumps(
                {
                    "chrome": chrome,
                    "profile": profile,
                    "base": f"http://127.0.0.1:{server.server_address[1]}/",
                }
            ),
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile, ignore_errors=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_scenario_block_and_integrity_trials_never_change_generic_card_or_page(tmp_path):
    manifest_doc = {
        "plan": {"trials": {"count": 1}},
        "trials": {"results": [{"index": 1, "path": "trials/trial-a.json"}]},
    }
    cases = (
        (
            "pass",
            "PASS",
            {
                "id": "custom-check",
                "title": "Custom check",
                "version": "1.0.0",
                "verdict": "PASS",
            },
            {
                "format": "livingproof-evaluator-result/2.0.0",
                "evaluator": {
                    "id": "custom-check",
                    "version": "1.0.0",
                    "publisher": "Living Proof Labs",
                },
                "descriptor": {
                    "title": "Custom check",
                    "purpose": "Checks generic stored fields.",
                    "tier": "verdict",
                    "success_copy": "All generic checks passed.",
                    "facts": [
                        {"state": "passed", "label": "Generic check", "detail": "Within limits."},
                    ],
                },
                "timestamps": {"completed_at": "2026-12-10T08:57:33Z"},
            },
        ),
        (
            "fail",
            "FAIL",
            {
                "id": "custom-check",
                "title": "Custom check",
                "version": "1.0.0",
                "verdict": "FAIL",
            },
            {
                "format": "livingproof-evaluator-result/2.0.0",
                "evaluator": {
                    "id": "custom-check",
                    "version": "1.0.0",
                    "publisher": "Living Proof Labs",
                },
                "descriptor": {
                    "title": "Custom check",
                    "purpose": "Checks generic stored fields.",
                    "tier": "verdict",
                    "facts": [
                        {"state": "failed", "label": "Generic check", "detail": "Over limit."},
                    ],
                },
                "timestamps": {"completed_at": "2026-12-10T08:57:33Z"},
            },
        ),
    )

    for label, verdict, evaluator, baseline_result in cases:
        augmented_result = {
            **baseline_result,
            "scenario": {
                "verdict": "FAIL" if verdict == "PASS" else "PASS",
                "summary": "Legacy scenario summary that must stay ignored.",
                "trial_id": "custom-trial",
                "steps": [{"id": "step-1", "verdict": "FAIL", "summary": "Should not appear"}],
            },
            "integrity": {
                "run": {"id": "run", "test_system_status": "ERROR", "success": False},
                "trials": [
                    {"id": "trial-01", "test_system_status": "ERROR", "success": False},
                ],
            },
        }

        assert _card(evaluator, augmented_result) == _card(evaluator, baseline_result)

        base_view = _render_single_run(
            tmp_path,
            f"base-{label}",
            baseline_result,
            verdict=verdict,
            manifest_doc=manifest_doc,
        )
        extra_view = _render_single_run(
            tmp_path,
            f"extra-{label}",
            augmented_result,
            verdict=verdict,
            manifest_doc=manifest_doc,
        )
        assert extra_view["rest"] == base_view["rest"]
        assert extra_view["evaluators"] == base_view["evaluators"]
        assert extra_view["cards"] == base_view["cards"]
        assert "trials/trial-a.json" in extra_view["rest"]
        assert "Legacy scenario summary" not in extra_view["evaluators"][0]
        assert "Test-system status" not in extra_view["rest"]
        assert "trial-01" not in extra_view["rest"]
