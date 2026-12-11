# SPDX-License-Identifier: Apache-2.0
"""The trials section uses the plan and results an evidence manifest stores."""

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "trials_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
DESIGN = ROOT / "fixtures" / "design" / "g1-hallway"
G1_RUN = DESIGN / "runs" / "01a25f2c-0fd3-7286-9922-c10e236e02be"
G1_MANIFEST = (
    G1_RUN / "trials" / "unitree-g1-stock-mujoco-hallway" / "evidence-manifest" / "manifest.json"
)
G1_RESULT = (
    G1_RUN / "evaluators" / "livingproof-run-integrity" / "unitree-g1-stock-mujoco-hallway.json"
)
G1_INTEGRITY = [
    {"id": "trial-01", "testSystemStatus": "ERROR"},
    {"id": "trial-02", "testSystemStatus": "ERROR"},
    {"id": "trial-03", "testSystemStatus": "ERROR"},
]

pytestmark = pytest.mark.usefixtures("node")


def _view(manifest: object = None, *, result: object = None, send_result: bool = False) -> dict:
    payload: dict[str, object] = {}
    if manifest is not None or not send_result:
        payload["manifest"] = manifest
    if send_result:
        payload["result"] = result
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _result_view(result: object) -> dict:
    return _view(send_result=True, result=result)


def _manifest(case: str) -> dict:
    store = ROOT / "fixtures" / "system-test" / case
    index = json.loads((store / "index.json").read_text(encoding="utf-8"))
    run = json.loads((store / index["runs"][0]["manifest"]).read_text(encoding="utf-8"))
    (artifact,) = [item for item in run["artifacts"] if item["role"] == "evidence-manifest"]
    return json.loads((store / "runs" / run["id"] / artifact["path"]).read_text(encoding="utf-8"))


def test_g1_hallway_manifest_reads_the_plan_and_shows_no_saved_results():
    view = _view(json.loads(G1_MANIFEST.read_text(encoding="utf-8")))
    assert view["section"]["plannedCount"] == 3
    assert view["section"]["storedCount"] == 3
    assert view["section"]["results"] == []
    assert view["section"]["resultEntryCount"] == 0
    assert view["summary"] == [
        {"label": "Trial results", "value": "No trial results were saved."},
    ]
    assert view["omitted"] is None
    assert view["integrity"] is None


def test_g1_hallway_lists_stored_integrity_trials_and_keeps_the_manifest():
    manifest = json.loads(G1_MANIFEST.read_text(encoding="utf-8"))
    result = json.loads(G1_RESULT.read_text(encoding="utf-8"))
    view = _view(manifest, result=result, send_result=True)
    assert view["summary"] == [
        {"label": "Trial results", "value": "No trial results were saved."},
    ]
    assert view["section"]["results"] == []
    assert view["integrity"] == G1_INTEGRITY
    rendered = json.dumps(view["integrity"])
    assert "success" not in rendered
    assert "percentage" not in rendered
    assert "false" not in rendered
    assert "PASS" not in rendered
    assert "FAIL" not in rendered
    stored = result["integrity"]["trials"]
    assert [row["id"] for row in stored] == ["trial-01", "trial-02", "trial-03"]
    assert stored[0]["success"] is False
    assert stored[0]["percentage"] == 0


def _evaluator_result(case: str) -> dict:
    store = ROOT / "fixtures" / "system-test" / case
    index = json.loads((store / "index.json").read_text(encoding="utf-8"))
    run = json.loads((store / index["runs"][0]["manifest"]).read_text(encoding="utf-8"))
    (artifact,) = [item for item in run["artifacts"] if item["role"] == "evaluator-result"]
    return json.loads((store / "runs" / run["id"] / artifact["path"]).read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", ["fail", "pass", "advisory"])
def test_system_test_results_store_no_integrity_trials(case: str):
    view = _result_view(_evaluator_result(case))
    assert view["integrity"] is None
    assert view["section"] is None


def test_the_local_fixture_result_stores_no_integrity_trials():
    local = (
        ROOT
        / "fixtures"
        / "local"
        / "runs"
        / "01a24dff-cd13-73cb-8d89-83c148deaabc"
        / "evaluators"
        / "fixture-evaluator"
        / "local-fixture-trial.json"
    )
    view = _result_view(json.loads(local.read_text(encoding="utf-8")))
    assert view["integrity"] is None


def test_a_missing_integrity_trials_list_stays_off():
    assert _result_view({})["integrity"] is None
    assert _result_view({"integrity": {}})["integrity"] is None
    assert _result_view({"integrity": {"trials": "none"}})["integrity"] is None
    assert _result_view({"integrity": []})["integrity"] is None
    assert (
        _result_view({"integrity": {"run": {"test_system_status": "ERROR"}}})["integrity"] is None
    )
    assert _result_view({"scenario": {"verdict": "FAIL"}})["integrity"] is None


def test_integrity_trials_keep_stored_order_and_only_id_and_status():
    view = _result_view(
        {
            "scenario": {"verdict": "PASS", "summary": "not a trial row"},
            "integrity": {
                "run": {"id": "run", "test_system_status": "ERROR", "success": False},
                "trials": [
                    {
                        "id": "trial-02",
                        "test_system_status": "ERROR",
                        "success": False,
                        "percentage": 0,
                    },
                    "not-a-trial",
                    {"success": False, "percentage": 0},
                    {"id": "", "test_system_status": ""},
                    {"id": "trial-01", "test_system_status": 0, "success": True},
                    {"test_system_status": "ERROR"},
                    {"unrelated": True},
                ],
            },
        }
    )
    assert view["integrity"] == [
        {"id": "trial-02", "testSystemStatus": "ERROR"},
        {"id": "trial-01", "testSystemStatus": None},
        {"id": None, "testSystemStatus": "ERROR"},
    ]
    assert view["section"] is None
    rendered = json.dumps(view)
    assert "not-a-trial" not in rendered
    assert "unrelated" not in rendered
    assert "not a trial row" not in rendered
    assert "PASS" not in rendered
    assert "true" not in rendered
    assert "false" not in rendered


def test_an_empty_integrity_trials_list_adds_no_rows():
    assert _result_view({"integrity": {"trials": []}})["integrity"] == []


@pytest.mark.parametrize("case", ["fail", "pass", "advisory"])
def test_system_test_manifests_do_not_add_a_trials_section(case: str):
    view = _view(_manifest(case))
    assert view["section"] is None
    assert view["summary"] == []


def test_an_empty_manifest_and_the_local_fixture_do_not_add_a_trials_section():
    local = (
        ROOT
        / "fixtures"
        / "local"
        / "runs"
        / "01a24dff-cd13-73cb-8d89-83c148deaabc"
        / "trials"
        / "local-fixture-trial"
        / "evidence-manifest"
        / "manifest.json"
    )
    assert _view({})["section"] is None
    assert _view(json.loads(local.read_text(encoding="utf-8")))["section"] is None
    assert _view({"trial": "named", "verdict": "PASS"})["section"] is None
    assert (
        _view({"plan": {"trials": {"count": "3"}}, "trials": {"results": "none"}})["section"]
        is None
    )


def test_stored_trial_results_keep_their_order_and_only_their_fields():
    view = _view(
        {
            "plan": {"trials": {"count": 2}},
            "trials": {
                "count": 2,
                "results": [
                    {
                        "index": 2,
                        "path": "trials/trial-02.json",
                        "sha256": "abc",
                        "verdict": "FAIL",
                    },
                    {
                        "index": 1,
                        "path": "trials/trial-01.json",
                        "sha256": "def",
                        "status": "PASS",
                    },
                    "not-a-trial",
                    {"unrelated": True},
                    {"id": "stock-seed-01", "path": "evidence/trial-1.json"},
                ],
            },
        }
    )
    assert view["section"]["results"] == [
        {
            "trial": "trial 2",
            "status": "FAIL",
            "evidence": "trials/trial-02.json",
            "digest": "abc",
        },
        {
            "trial": "trial 1",
            "status": "PASS",
            "evidence": "trials/trial-01.json",
            "digest": "def",
        },
        {
            "trial": "stock-seed-01",
            "status": None,
            "evidence": "evidence/trial-1.json",
            "digest": None,
        },
    ]
    assert view["summary"] == []
    assert view["omitted"] == (
        "2 trial results do not store a trial, a status, an evidence path, or a digest."
    )
    rendered = json.dumps(view)
    assert "not-a-trial" not in rendered
    assert "unrelated" not in rendered


COUNT_LABELS = ("Planned trials", "Stored trial count")


def test_trial_count_labels_stay_off_the_report():
    manifests = [
        json.loads(G1_MANIFEST.read_text(encoding="utf-8")),
        {"plan": {"trials": {"count": 1}}},
        {
            "plan": {"trials": {"count": 2}},
            "trials": {
                "count": 2,
                "results": [
                    {"id": "unitree-g1-stock-mujoco-hallway", "status": "PASS"},
                ],
            },
        },
    ]
    for manifest in manifests:
        summary = json.dumps(_view(manifest)["summary"])
        for label in COUNT_LABELS:
            assert label not in summary
    page = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    helper = (ROOT / "viewer" / "src" / "trials.ts").read_text(encoding="utf-8")
    shipped = (STATIC / "app.js").read_text(encoding="utf-8")
    for text in (page, helper, shipped):
        for label in COUNT_LABELS:
            assert label not in text
    shown = 'addText(block, "trials-name", trialName)'
    copied = (
        'const trialName = typeof artifact.trial === "string" && '
        'artifact.trial !== "" ? artifact.trial : null;'
    )
    assert shown in page
    assert copied in page
    assert "trialName.slice" not in page
    assert "trialName.substring" not in page
    assert 'if (trialName) addText(block, "trials-name", trialName);' in shipped
    run = json.loads((G1_RUN / "run.json").read_text(encoding="utf-8"))
    (artifact,) = [item for item in run["artifacts"] if item["role"] == "evidence-manifest"]
    assert artifact["trial"] == run["trial"]["name"] == "unitree-g1-stock-mujoco-hallway"


def test_a_plan_without_a_results_list_does_not_invent_rows():
    view = _view({"plan": {"trials": {"count": 1}}})
    assert view["section"]["plannedCount"] == 1
    assert view["section"]["storedCount"] is None
    assert view["section"]["results"] is None
    assert view["summary"] == [
        {"label": "Trial results", "value": "This manifest does not store a trial results list."},
    ]


def test_the_shipped_page_draws_trials_from_the_evidence_manifest():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    page = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    helper = (ROOT / "viewer" / "src" / "trials.ts").read_text(encoding="utf-8")
    style = (STATIC / "style.css").read_text(encoding="utf-8")
    source = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    assert 'findArtifacts(run, { role: "evidence-manifest" })' in app
    assert "No trial results were saved." in app
    assert "section === null" in app
    assert "trials-table" in app
    assert "textContent" in app
    assert "innerHTML" not in app
    for text in (app, page):
        renderer = text[
            text.index("function renderIntegrityTrials") : text.index(
                "function loadIntegrityTrials"
            )
        ]
        assert 'textContent = "Test-system status"' in renderer
        assert 'document.createElement("h3")' in renderer
        assert 'document.createElement("h4")' not in renderer
        assert "Stored on the evaluator result." in renderer
        assert "badge(" not in renderer
        assert "textContent" in renderer
        trials = text[
            text.index("async function renderTrials") : text.index("function renderEvidence")
        ]
        assert 'role: "evidence-manifest"' in trials
        assert 'role: "evaluator-result"' in trials
        assert "rows.length > 0" in trials
        assert "innerHTML" not in text
    body = helper[helper.index("export function integrityTrials") :]
    assert "test_system_status" in body
    assert "PASS" not in body
    assert "FAIL" not in body
    assert "success" not in body
    assert "percentage" not in body
    wrap = ".trials-table th,\n.trials-table td {\n  text-align: left;\n  padding: 0.4rem 0.5rem;\n  border-bottom: 1px solid var(--border);\n  vertical-align: top;\n  overflow-wrap: anywhere;\n}"
    heading = ".trials-status-heading {\n  margin: 1rem 0 0;\n  font-size: 1rem;\n  font-weight: 600;\n  overflow-wrap: anywhere;\n}"
    for text in (style, source):
        assert ".trials {" in text
        assert "table-layout: fixed" in text
        assert wrap in text
        assert heading in text
        assert "content: attr(data-label);" in text
        assert "@media (max-width: 720px)" in text
