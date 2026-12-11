# SPDX-License-Identifier: Apache-2.0
"""The history, compare, and run pages render in a real browser from the assembled fixture."""

import hashlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from livingproof_reporter.server import create_server

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "rendered_probe.mjs"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
TWENTY = "unitree-g1-stock-mujoco-out-and-back-20"
# The out-and-back-20 run that gets a 12.0.0-shaped trial record in the copy.
RUN_ID = "01a257b4-5208-7ea2-9d26-934b484e73cf"
# A stopped run: its one evaluator stored INCONCLUSIVE and no findings.
QUIET_ID = "01a2644a-bb88-7c1c-8997-24caf4941d40"
# Not the trial file the example stores, so it is not in the run's files.
TRIAL_PATH = f"trials/{TWENTY}/trial-not-listed.json"

pytestmark = pytest.mark.usefixtures("node")


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    message = "Chrome or Chromium is needed to render the viewer"
    if os.environ.get("CI") == "true":
        pytest.fail(message + " (the GitHub ubuntu runner ships Google Chrome)")
    pytest.skip(message)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _results_with_a_trial_record(dest: Path) -> Path:
    """Copy the history example and give one run a verifier 12.0.0 trial record.

    The record stores name, path, and outcome but no sha256, and the trial file
    is not in the run's files: the card should show "Not stored" and the path as
    plain text. The other 23 runs are unchanged, so the report stays multi-run.
    """
    results = dest / "history-example"
    shutil.copytree(HISTORY, results)
    run_dir = results / "runs" / RUN_ID
    manifest_rel = f"trials/{TWENTY}/evidence-manifest/manifest.json"
    manifest = run_dir / manifest_rel
    record = json.loads(manifest.read_text(encoding="utf-8"))
    record["trial"] = {"name": TWENTY, "path": TRIAL_PATH, "outcome": "time_limit"}
    manifest.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    run_json = run_dir / "run.json"
    run = json.loads(run_json.read_text(encoding="utf-8"))
    for artifact in run["artifacts"]:
        if artifact["path"] == manifest_rel:
            artifact["sha256"] = _sha256(manifest)
    run_json.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    return results


def _stop_group(probe: subprocess.Popen) -> None:
    # The probe leads its own process group, so Chrome goes with it even when
    # the probe was killed or timed out before its own cleanup ran.
    try:
        os.killpg(probe.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    probe.wait()


@pytest.fixture(scope="module")
def rendered(tmp_path_factory) -> dict:
    chrome = _chrome()
    results = _results_with_a_trial_record(tmp_path_factory.mktemp("rendered"))
    server = create_server(results, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # The probe removes this folder itself; the finally below covers a probe
    # that was killed before it could.
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    probe = None
    try:
        payload = {
            "chrome": chrome,
            "profile": profile,
            "base": f"http://127.0.0.1:{server.server_address[1]}/",
            "trial": TWENTY,
            "filter": "out-and-back-20",
            "run": RUN_ID,
            "quiet": QUIET_ID,
        }
        probe = subprocess.Popen(
            ["node", str(PROBE)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            process_group=0,
        )
        try:
            stdout, stderr = probe.communicate(json.dumps(payload), timeout=90)
        except subprocess.TimeoutExpired:
            pytest.fail("the rendered-page probe timed out")
    finally:
        if probe is not None:
            _stop_group(probe)
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile, ignore_errors=True)
    assert probe.returncode == 0, stderr
    return json.loads(stdout)


def test_history_page_renders_every_run_with_its_breadcrumb(rendered):
    history = rendered["history"]
    assert history["title"] == "Run history"
    assert history["crumbs"][-1] == {"text": "Run history", "href": None, "current": "page"}
    assert history["rows"] == 24
    assert history["count"] == "24 runs"
    assert len(history["names"]) == 3
    assert f"#compare={TWENTY}" in history["names"]


def test_find_a_run_narrows_the_rendered_list(rendered):
    filtered = rendered["filtered"]
    assert filtered["rows"] == 10
    assert filtered["count"] == "10 runs"
    assert filtered["trials"] == [TWENTY]


def test_compare_route_renders_the_compare_view(rendered):
    compare = rendered["compare"]
    assert compare["title"] == "Compare runs"
    texts = [crumb["text"] for crumb in compare["crumbs"]]
    assert texts[-2:] == ["Run history", "Compare"]
    assert compare["crumbs"][-2]["href"] == "#history"
    assert compare["crumbs"][-1]["current"] == "page"
    assert compare["name"] == TWENTY
    assert compare["rows"] == 10
    assert compare["failedRows"] == 6
    assert compare["passRate"] == "40%"
    assert compare["runSort"] == "descending"


def test_scroll_region_is_named_and_marks_sit_under_their_headings(rendered):
    compare = rendered["compare"]
    assert compare["regionRole"] == "region"
    assert compare["regionFocusable"]
    assert compare["regionLabel"]
    assert compare["viewport"] == 1280
    assert compare["markOffset"] < 2


def test_headings_sort_the_rendered_table(rendered):
    sorted_view = rendered["sorted"]
    assert sorted_view["findingsSort"] == "descending"
    assert sorted_view["runSort"] is None
    counts = [int(cell) for cell in sorted_view["findings"]]
    assert counts == sorted(counts, reverse=True)


def test_breadcrumb_route_returns_to_history(rendered):
    assert rendered["back"] == {"title": "Run history", "rows": 24}


def test_run_details_card_sits_right_after_summary(rendered):
    card = rendered["run"]["card"]
    assert card["found"], card["order"]
    order = card["order"]
    assert order[order.index("Summary") + 1] == "Run details"
    assert order.index("Run details") < order.index("Provenance")
    assert list(card["rows"]) == ["Name", "Outcome", "Trial file", "Digest (SHA-256)"]
    assert {row["scope"] for row in card["rows"].values()} == {"row"}


def test_run_details_name_carries_the_repeat_suffix_as_a_pill(rendered):
    card = rendered["run"]["card"]
    assert card["rows"]["Name"]["text"] == TWENTY
    assert card["pill"] == "-20"
    assert card["pillInName"]
    assert "Repeat suffix" not in json.dumps(card)


def test_run_details_outcome_is_a_neutral_chip(rendered):
    chip = rendered["run"]["card"]["chip"]
    assert chip["text"] == "time_limit"
    # No verdict badge class and no verdict colour: the chip uses the table's text colour.
    assert sorted(chip["classes"]) == ["stored-id", "trial-outcome"]
    assert chip["color"] == rendered["run"]["card"]["cellColor"]


def test_run_details_says_not_stored_for_a_missing_key(rendered):
    digest = rendered["run"]["card"]["rows"]["Digest (SHA-256)"]
    assert digest["text"] == "Not stored"
    assert digest["missing"]


def test_run_details_shows_an_unlisted_trial_file_as_plain_text(rendered):
    row = rendered["run"]["card"]["rows"]["Trial file"]
    assert row["text"].startswith(TRIAL_PATH)
    assert row["links"] == 0


def test_the_evaluators_block_adds_no_verdict_wording(rendered):
    # The page once counted findings and wrote "The evaluator is satisfied."
    # beside an INCONCLUSIVE evaluator. The block now holds only its label,
    # the marks and the stored panels.
    quiet = rendered["quiet"]
    assert quiet["marks"] == ["Example Clearance Check, INCONCLUSIVE"]
    for block in (quiet["evaluators"], rendered["run"]["evaluators"]):
        assert block["notes"] == ["Evaluators"]
        assert "satisfied" not in block["text"]
        assert "reported" not in block["text"]


def test_evidence_note_scrolls_in_place_without_changing_the_route(rendered):
    run = rendered["run"]
    assert run["card"]["noteHref"] == "#evidence"
    before, after = run["before"], run["after"]
    assert before["hash"] == f"#run={RUN_ID}"
    assert after["hash"] == before["hash"]
    assert after["hashChanges"] == 0
    assert after["title"] == before["title"]
    assert after["title"] != "Run history"
    assert after["historyRows"] == 0
    assert after["runDetails"]
    assert after["scrollY"] > before["scrollY"]
    assert -2 <= after["evidenceTop"] <= 2
    assert after["focusIsEvidenceHeading"]
