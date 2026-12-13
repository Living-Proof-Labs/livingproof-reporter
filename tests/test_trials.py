# SPDX-License-Identifier: Apache-2.0
"""The trials section uses the plan and results an evidence manifest stores. The Trial card
uses the one-trial record (`trial: {name, path, sha256, outcome}`) from verifier 12.0.0."""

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
# The saved hallway folder no longer holds a result with integrity.trials, because
# fixtures use made-up evaluators. This is that stored shape, written out by hand.
LEGACY_STATUS_RESULT = {
    "integrity": {
        "trials": [
            {"id": f"trial-0{n}", "test_system_status": "ERROR", "success": False, "percentage": 0}
            for n in (1, 2, 3)
        ]
    }
}
G1_INTEGRITY = [
    {"id": "trial-01", "testSystemStatus": "ERROR"},
    {"id": "trial-02", "testSystemStatus": "ERROR"},
    {"id": "trial-03", "testSystemStatus": "ERROR"},
]

pytestmark = pytest.mark.usefixtures("node")


def _view(
    manifest: object = None,
    *,
    result: object = None,
    send_result: bool = False,
    manifest_path: str | None = None,
    run_files: list[str] | None = None,
) -> dict:
    payload: dict[str, object] = {}
    if manifest_path is not None:
        payload["manifestPath"] = manifest_path
    if run_files is not None:
        payload["runFiles"] = run_files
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


def test_stored_integrity_trials_are_listed_and_the_manifest_is_kept():
    manifest = json.loads(G1_MANIFEST.read_text(encoding="utf-8"))
    result = LEGACY_STATUS_RESULT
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
    assert "findArtifacts(run, { role: ROLE_EVIDENCE_MANIFEST })" in app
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
        assert "not extra trials of this run" in renderer
        assert 'const labels = ["Entry", "Test-system status"]' in renderer
        assert "badge(" not in renderer
        assert "textContent" in renderer
        trials = text[
            text.index("async function renderTrials") : text.index("function renderStoredReport")
        ]
        assert "role: ROLE_EVIDENCE_MANIFEST" in trials
        assert "role: ROLE_EVALUATOR_RESULT" in trials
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


# A manifest as verifier 12.0.0 records it: the one trial replaces the counts and the
# results list. The trial file sits beside the manifest, so `path` is read from there.
DIGEST = "3c3639cc43cdf6d990d1db44163cf9dca86d840924b4f4a08105f6c3d0f2b1bc"
TRIAL_NAME = "unitree-g1-stock-mujoco-out-and-back-10"
MANIFEST_PATH = f"trials/{TRIAL_NAME}/evidence-manifest/manifest.json"
TRIAL_FILE = f"trials/{TRIAL_NAME}/evidence-manifest/trials/{TRIAL_NAME}/trial.json"
RUN_FILES = [MANIFEST_PATH, TRIAL_FILE]


def _recorded(**trial: object) -> dict:
    return {
        "format": "livingproof-fixture-evidence/1.0.0",
        "plan": {"world": {"id": "hallway"}},
        "trial": trial,
    }


def _full_trial(**changes: object) -> dict:
    trial = {
        "name": TRIAL_NAME,
        "path": f"trials/{TRIAL_NAME}/trial.json",
        "sha256": DIGEST,
        "outcome": "time_limit",
    }
    trial.update(changes)
    return trial


def _card(manifest: object, files: list[str] | None = None) -> dict | None:
    path = MANIFEST_PATH
    return _view(manifest, manifest_path=path, run_files=RUN_FILES if files is None else files)[
        "card"
    ]


def test_a_12_0_0_manifest_renders_the_one_trial_record_in_full():
    manifest = _recorded(**_full_trial())
    view = _view(manifest, manifest_path=MANIFEST_PATH, run_files=RUN_FILES)
    assert view["section"] is None
    assert view["card"] == {
        "stem": "unitree-g1-stock-mujoco-out-and-back",
        "suffix": "-10",
        "outcome": "time_limit",
        "path": f"trials/{TRIAL_NAME}/trial.json",
        "file": TRIAL_FILE,
        "sha256": DIGEST,
    }


@pytest.mark.parametrize(
    "name", ["unitree-g1-stock-mujoco-hallway", TRIAL_NAME, "name-with-1-digit-20", "x-1"]
)
def test_the_card_name_is_the_stored_name_with_and_without_a_repeat_suffix(name: str):
    card = _card(_recorded(**_full_trial(name=name)))
    assert card["stem"] + (card["suffix"] or "") == name
    assert (card["suffix"] is None) == (name == "unitree-g1-stock-mujoco-hallway")


@pytest.mark.parametrize("outcome", ["PASS", "FAIL", "ERROR", "example_stop_reason", "time_limit"])
def test_the_card_shows_the_stored_outcome_verbatim_and_adds_no_verdict(outcome: str):
    card = _card(_recorded(**_full_trial(outcome=outcome)))
    assert card["outcome"] == outcome
    assert set(card) == {"stem", "suffix", "outcome", "path", "file", "sha256"}


def test_a_missing_outcome_is_not_stored_and_is_not_a_verdict():
    trial = _full_trial()
    del trial["outcome"]
    card = _card(_recorded(**trial))
    assert card["outcome"] is None
    assert card["stem"] == "unitree-g1-stock-mujoco-out-and-back"
    assert _card(_recorded(**_full_trial(outcome="")))["outcome"] is None
    assert _card(_recorded(**_full_trial(outcome=3)))["outcome"] is None


def test_a_trial_with_only_some_keys_keeps_every_other_key_empty():
    card = _card(_recorded(name="unitree-g1-stock-mujoco-hallway"))
    assert card == {
        "stem": "unitree-g1-stock-mujoco-hallway",
        "suffix": None,
        "outcome": None,
        "path": None,
        "file": None,
        "sha256": None,
    }
    assert _card(_recorded(sha256=DIGEST))["sha256"] == DIGEST
    assert _card(_recorded(sha256=DIGEST))["stem"] is None


def test_extra_keys_inside_trial_stay_off_the_card():
    card = _card(_recorded(**_full_trial(color="red", end="time_limit")))
    assert "color" not in json.dumps(card)
    assert "end" not in card


def test_the_manifest_name_is_shown_as_stored_and_nothing_is_reconciled():
    run_name = "unitree-g1-stock-mujoco-hallway"
    card = _card(_recorded(**_full_trial(name="another-trial-3")))
    assert card["stem"] == "another-trial"
    assert card["suffix"] == "-3"
    assert run_name not in json.dumps(card)


def test_the_trial_file_is_linked_only_when_the_run_lists_it():
    manifest = _recorded(**_full_trial())
    listed = _card(manifest)
    assert listed["file"] == TRIAL_FILE
    unlisted = _card(manifest, files=[MANIFEST_PATH])
    assert unlisted["file"] is None
    assert unlisted["path"] == f"trials/{TRIAL_NAME}/trial.json"
    assert _card(manifest, files=[])["path"] == unlisted["path"]


def test_a_trial_path_is_read_beside_the_manifest_then_from_the_run_folder():
    manifest = _recorded(**_full_trial(path="trials/t/trial.json"))
    beside = f"trials/{TRIAL_NAME}/evidence-manifest/trials/t/trial.json"
    assert _card(manifest, files=[beside])["file"] == beside
    assert _card(manifest, files=["trials/t/trial.json"])["file"] == "trials/t/trial.json"


@pytest.mark.parametrize(
    "path", ["../../../../outside.json", "/etc/passwd", "a\\b.json", "", ".", "trials/../.."]
)
def test_a_trial_path_that_leaves_the_run_folder_is_never_linked(path: str):
    files = ["outside.json", "etc/passwd", "a\\b.json", "a/b.json", "trials"]
    card = _card(_recorded(**_full_trial(path=path)), files=files)
    assert card["file"] is None


def test_the_older_shapes_and_other_manifests_add_no_trial_card():
    manifests = [
        json.loads(G1_MANIFEST.read_text(encoding="utf-8")),
        {"plan": {"trials": {"count": 2}}, "trials": {"results": []}},
        {"trial": "named", "verdict": "PASS"},
        {"trial": {}},
        {"trial": {"color": "red"}},
        {"trial": ["unitree-g1-stock-mujoco-hallway"]},
        {"trial": {"name": "", "path": 4, "sha256": None, "outcome": False}},
        {},
        None,
        [],
    ]
    for manifest in manifests:
        assert _view(manifest, manifest_path=MANIFEST_PATH, run_files=RUN_FILES)["card"] is None
    for case in ("fail", "pass", "advisory"):
        assert _view(_manifest(case))["card"] is None


def test_a_manifest_with_both_shapes_keeps_the_older_section_and_adds_the_card():
    manifest = {
        "plan": {"trials": {"count": 1}},
        "trials": {"results": [{"id": "stock-seed-01", "status": "PASS"}]},
        "trial": _full_trial(),
    }
    view = _view(manifest, manifest_path=MANIFEST_PATH, run_files=RUN_FILES)
    assert view["section"]["results"][0]["trial"] == "stock-seed-01"
    assert view["card"]["outcome"] == "time_limit"


def test_the_one_trial_card_is_headed_run_details():
    view = _view(_recorded(**_full_trial()), manifest_path=MANIFEST_PATH, run_files=RUN_FILES)
    assert view["heading"] == "Run details"


def test_the_run_page_sections_come_in_the_planned_order():
    order = _view({})["order"]
    assert order == [
        "summary",
        "run-details",
        "trials",
        "similar",
        "evidence",
        "files",
        "stored-report",
        "provenance",
    ]
    assert len(order) == len(set(order))


@pytest.mark.parametrize("name", [TRIAL_NAME, "unitree-g1-stock-mujoco-hallway"])
def test_the_name_row_keeps_the_whole_name_and_has_no_repeat_suffix_line(name: str):
    view = _view(
        _recorded(**_full_trial(name=name)), manifest_path=MANIFEST_PATH, run_files=RUN_FILES
    )
    rows = view["rows"]
    assert [row["label"] for row in rows] == [
        "Name",
        "Outcome",
        "Trial file",
        "Digest (SHA-256)",
    ]
    assert rows[0] == {"label": "Name", "kind": "name", "value": name, "note": None}
    assert "Repeat suffix" not in json.dumps(rows)


def test_run_details_rows_say_not_stored_as_null_and_note_only_an_unlisted_file():
    listed = _view(_recorded(**_full_trial()), manifest_path=MANIFEST_PATH, run_files=RUN_FILES)
    assert [row["note"] for row in listed["rows"]] == [None, None, None, None]
    assert [row["value"] for row in listed["rows"]] == [
        TRIAL_NAME,
        "time_limit",
        f"trials/{TRIAL_NAME}/trial.json",
        DIGEST,
    ]
    unlisted = _view(
        _recorded(path=f"trials/{TRIAL_NAME}/trial.json"),
        manifest_path=MANIFEST_PATH,
        run_files=[MANIFEST_PATH],
    )
    rows = {row["label"]: row for row in unlisted["rows"]}
    assert rows["Trial file"]["value"] == f"trials/{TRIAL_NAME}/trial.json"
    assert rows["Trial file"]["note"] == "This file is not in this report\u2019s files."
    assert rows["Name"]["value"] is None
    assert rows["Outcome"]["value"] is None
    assert rows["Digest (SHA-256)"]["value"] is None


EVIDENCE_LINK_PROBE = ROOT / "tests" / "evidence_link_probe.mjs"
RUN_HASH = "#run=01a25f2c-0fd3-7286-9922-c10e236e02be"


def _click_evidence_link(**state: object) -> dict:
    done = subprocess.run(
        ["node", str(EVIDENCE_LINK_PROBE)],
        input=json.dumps({"hash": RUN_HASH, "card": True, "heading": True, **state}),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(done.stdout)


@pytest.mark.parametrize(
    "state",
    [{}, {"card": False, "heading": False}, {"heading": False}, {"tabindex": "0"}],
)
def test_the_evidence_link_never_changes_the_hash_or_leaves_the_run(state: dict):
    clicked = _click_evidence_link(**state)
    assert clicked["hash"] == RUN_HASH
    assert clicked["route"] == {"view": "run", "id": "01a25f2c-0fd3-7286-9922-c10e236e02be"}


def test_the_evidence_link_scrolls_to_the_card_and_focuses_its_heading():
    clicked = _click_evidence_link()
    assert clicked["calls"] == [
        ["scrollIntoView", {"block": "start"}],
        ["setAttribute", "tabindex", "-1"],
        ["focus", {"preventScroll": True}],
    ]
    assert clicked["tabindex"] == "-1"
    kept = _click_evidence_link(tabindex="0")
    assert kept["tabindex"] == "0"
    assert ["focus", {"preventScroll": True}] in kept["calls"]
    assert _click_evidence_link(card=False, heading=False)["calls"] == []
