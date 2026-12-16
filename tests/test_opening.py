# SPDX-License-Identifier: Apache-2.0
"""The run summary opens on its stored name and time, with no sentence of the reporter's own."""

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "opening_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
G1 = ROOT / "fixtures" / "design" / "g1-hallway"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
PASS = ROOT / "fixtures" / "system-test" / "pass"
# An out-and-back-20 run whose example path check stores four findings.
FAILED_RUN = "01a257b4-5208-7ea2-9d26-934b484e73cf"

pytestmark = pytest.mark.usefixtures("node")


def _page(payload: dict) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _open(run: dict | None, started_at: object) -> dict:
    return _page({"run": run, "time": started_at})


def _failed_card() -> tuple[dict, dict, dict]:
    run = json.loads((HISTORY / "runs" / FAILED_RUN / "run.json").read_text(encoding="utf-8"))
    evaluator = next(item for item in run["evaluators"] if item["verdict"] == "FAIL")
    result = json.loads(
        (
            HISTORY
            / "runs"
            / FAILED_RUN
            / next(
                artifact["path"]
                for artifact in run["artifacts"]
                if artifact["role"] == "evaluator-result"
                and artifact["producer"] == evaluator["id"]
            )
        ).read_text(encoding="utf-8")
    )
    return run, evaluator, result


def _run(store: Path) -> dict:
    index = json.loads((store / "index.json").read_text(encoding="utf-8"))
    manifest = index["runs"][0]["manifest"]
    return json.loads((store / manifest).read_text(encoding="utf-8"))


def test_the_opening_uses_the_stored_name_and_start_time():
    hallway = _run(G1)
    opened = _open(hallway, hallway["started_at"])
    assert opened["title"] == "unitree-g1-stock-mujoco-hallway"
    assert opened["time"]["missing"] is False
    assert opened["time"]["shown"]["datetime"] == "2026-12-10T08:57:32Z"
    assert opened["time"]["shown"]["text"]

    named = _open({"id": "run-id", "trial": {"name": "named-trial"}}, None)
    assert named["title"] == "named-trial"
    assert named["time"]["missing"] is True
    assert named["time"]["shown"] is None

    id_only = _open({"id": "run-id", "trial": {}}, "")
    assert id_only["title"] == "run-id"
    blank = _open({}, None)
    assert blank["title"] == ""

    raw = _open(hallway, "not-a-time")
    assert raw["time"]["missing"] is False
    assert raw["time"]["shown"]["datetime"] is None
    assert raw["time"]["shown"]["text"] == "not-a-time"


def test_the_page_counts_stored_findings_and_adds_no_satisfaction_line():
    hallway, evaluator, result = _failed_card()
    counted = _page({"card": {"evaluator": evaluator, "result": result}})
    assert counted["cardFindings"] == 4
    page_count = _page({"results": [{"findings": counted["cardFindings"], "loaded": True}]})
    assert page_count["counted"] == {"findings": 4, "loaded": True}
    # The opening reports only the stored name and time.
    opened = _page({"run": hallway, "time": hallway["started_at"]})
    assert set(opened) == {"title", "time", "cardFindings", "counted"}
    passed = _run(PASS)
    passed_result = json.loads(
        (
            PASS
            / "runs"
            / passed["id"]
            / next(
                artifact["path"]
                for artifact in passed["artifacts"]
                if artifact["role"] == "evaluator-result"
                and artifact["producer"] == passed["evaluators"][0]["id"]
            )
        ).read_text(encoding="utf-8")
    )
    passed_count = _page({"card": {"evaluator": passed["evaluators"][0], "result": passed_result}})
    assert passed_count["cardFindings"] == 0


def test_a_result_that_did_not_load_is_not_counted_as_read():
    partial = _page(
        {"results": [{"findings": 4, "loaded": True}, {"findings": 3, "loaded": False}]}
    )
    assert partial["counted"]["findings"] == 4
    assert partial["counted"]["loaded"] is False
    assert _page({"results": [{"findings": 0, "loaded": False}]})["counted"]["loaded"] is False
    summed = _page({"results": [{"findings": 4, "loaded": True}, {"findings": 3, "loaded": True}]})
    assert summed["counted"] == {"findings": 7, "loaded": True}
    assert _page({"results": []})["counted"] == {"findings": 0, "loaded": False}


def test_the_page_opens_on_the_run_and_keeps_a_run_switch():
    pages = [
        (ROOT / "viewer" / "index.html").read_text(encoding="utf-8"),
        (STATIC / "index.html").read_text(encoding="utf-8"),
    ]
    source = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    built = (STATIC / "app.js").read_text(encoding="utf-8")
    source_css = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    built_css = (STATIC / "style.css").read_text(encoding="utf-8")
    helper = (ROOT / "viewer" / "src" / "opening.ts").read_text(encoding="utf-8")
    for page in pages:
        main = page[page.index("<main") : page.index("</main>")]
        assert main.index('id="run-detail"') < main.index('id="run-switch"')
        assert 'id="run-switch" class="card run-switch" hidden' in main
        assert 'id="runs-list"' in main
        assert 'id="runs-heading">Runs</h2>' in main
        assert '<h2 id="runs-heading">Runs</h2>\n      <div id="runs-status"' not in page
    detail_at = source.index("async function renderRunDetail")
    detail = source[detail_at : source.index("async function loadRun", detail_at)]
    assert 'sectionCard("Summary")' in detail
    assert 'className = "summary-head"' in detail
    assert 'id = "opening-title"' in detail
    assert 'className = "run-title"' in detail
    assert 'textContent = "Time not recorded"' in source
    assert 'className = "run-time is-missing"' in source
    assert "openingMeta(run && run.started_at" in detail
    # The evaluator row is inside Summary, not a card of its own.
    assert detail.index('sectionCard("Summary")') < detail.index("renderEvaluators")
    assert 'sectionCard("Evaluators")' not in detail
    assert 'className = "card opening"' not in source
    assert "switchEl.hidden = runs.length < 2" in source
    assert 'className = "evaluators-label"' in source
    assert 'textContent = "Evaluators"' in source
    assert "countedFindings" in source
    assert "panel.hidden = true" in source
    assert 'disclosure.setAttribute("name", "run-evaluators")' in source
    evaluators = source[
        source.index("async function renderEvaluators") : source.index("function trialsTable")
    ]
    assert evaluators.index("appendChild(row)") < evaluators.index("appendChild(panels)")
    assert 'className = "eval-glyph"' in source
    assert "--mark-icon" in source
    for text in (source, built):
        assert "Time not recorded" in text
        assert "Evaluators" in text
        assert "callout-ok" not in text
        assert "callout-headline" not in text
        assert "satisfactionFromLoads" not in text
        assert "satisfactionLine" not in text
        assert "innerHTML" not in text
    assert ".summary-head .run-title" in source_css
    assert "text-transform: none" in source_css
    assert ".run-time.is-missing" in source_css
    assert ".evaluators-label" in source_css
    assert "text-transform: uppercase" in source_css
    for text in (source_css, built_css):
        assert ".callout-ok" not in text
        assert ".callout-headline" not in text
        assert ".verdict-banner" not in text
    assert ".summary-head .run-title" in built_css
    assert ".run-time.is-missing" in built_css
    assert ".evaluators-label" in built_css
    assert "satisfied" not in helper
    assert "evaluators are" not in helper
    assert "reported " not in helper
    assert "innerHTML" not in helper
