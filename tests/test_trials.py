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
G1_MANIFEST = (
    DESIGN
    / "runs"
    / "01a25f2c-0fd3-7286-9922-c10e236e02be"
    / "trials"
    / "unitree-g1-stock-mujoco-hallway"
    / "evidence-manifest"
    / "manifest.json"
)

pytestmark = pytest.mark.usefixtures("node")


def _view(manifest: object) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps({"manifest": manifest}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _manifest(case: str) -> dict:
    store = ROOT / "fixtures" / "system-test" / case
    index = json.loads((store / "index.json").read_text(encoding="utf-8"))
    run = json.loads((store / index["runs"][0]["manifest"]).read_text(encoding="utf-8"))
    (artifact,) = [item for item in run["artifacts"] if item["role"] == "evidence-manifest"]
    return json.loads((store / "runs" / run["id"] / artifact["path"]).read_text(encoding="utf-8"))


def test_g1_hallway_manifest_shows_the_plan_and_no_saved_results():
    view = _view(json.loads(G1_MANIFEST.read_text(encoding="utf-8")))
    assert view["section"]["plannedCount"] == 3
    assert view["section"]["storedCount"] == 3
    assert view["section"]["results"] == []
    assert view["section"]["resultEntryCount"] == 0
    assert view["summary"] == [
        {"label": "Planned trials", "value": "3"},
        {"label": "Stored trial count", "value": "3"},
        {"label": "Trial results", "value": "No trial results were saved."},
    ]
    assert view["omitted"] is None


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
    assert view["summary"] == [
        {"label": "Planned trials", "value": "2"},
        {"label": "Stored trial count", "value": "2"},
    ]
    assert view["omitted"] == (
        "2 trial results do not store a trial, a status, an evidence path, or a digest."
    )
    rendered = json.dumps(view)
    assert "not-a-trial" not in rendered
    assert "unrelated" not in rendered


def test_a_plan_without_a_results_list_does_not_invent_rows():
    view = _view({"plan": {"trials": {"count": 1}}})
    assert view["section"]["plannedCount"] == 1
    assert view["section"]["storedCount"] is None
    assert view["section"]["results"] is None
    assert view["summary"] == [
        {"label": "Planned trials", "value": "1"},
        {"label": "Trial results", "value": "This manifest does not store a trial results list."},
    ]


def test_the_shipped_page_draws_trials_from_the_evidence_manifest():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    style = (STATIC / "style.css").read_text(encoding="utf-8")
    source = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    assert 'findArtifacts(run, { role: "evidence-manifest" })' in app
    assert "No trial results were saved." in app
    assert "section === null" in app
    assert "trials-table" in app
    assert "textContent" in app
    assert "innerHTML" not in app
    wrap = ".trials-table th,\n.trials-table td {\n  text-align: left;\n  padding: 0.4rem 0.5rem;\n  border-bottom: 1px solid var(--border);\n  vertical-align: top;\n  overflow-wrap: anywhere;\n}"
    for text in (style, source):
        assert ".trials {" in text
        assert "table-layout: fixed" in text
        assert wrap in text
        assert "content: attr(data-label);" in text
        assert "@media (max-width: 720px)" in text
