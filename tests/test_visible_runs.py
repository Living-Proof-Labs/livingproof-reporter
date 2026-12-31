# SPDX-License-Identifier: Apache-2.0
"""What a reader sees on single-run reports: the example runs CI and a local check produce.

These runs store no trial record (no Run details from a manifest), and the
system-test runs store two observation files. The page still writes the trial
name once, and every file and copy button has a label of its own.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from livingproof_reporter.server import create_server

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "visible_probe.mjs"
FIXTURES = ROOT / "fixtures"
SYSTEM_TEST = "livingproof-integration-fixture"
LOCAL = "local-fixture-trial"
RUNS = {
    "system-test-pass": (FIXTURES / "system-test" / "pass", SYSTEM_TEST),
    "system-test-fail": (FIXTURES / "system-test" / "fail", SYSTEM_TEST),
    "system-test-advisory": (FIXTURES / "system-test" / "advisory", SYSTEM_TEST),
    "local": (FIXTURES / "local", LOCAL),
}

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


@pytest.fixture(scope="module", params=sorted(RUNS))
def seen(request) -> tuple[dict, str, Path]:
    chrome = _chrome()
    results, trial = RUNS[request.param]
    server = create_server(results, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    try:
        payload = {
            "chrome": chrome,
            "profile": profile,
            "base": f"http://127.0.0.1:{server.server_address[1]}/",
        }
        done = subprocess.run(
            ["node", str(PROBE)],
            input=json.dumps(payload),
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
    return json.loads(done.stdout), trial, results


def _states(view: dict) -> list[str]:
    return [view["rest"], *view["evaluators"], view["withProvenance"]]


def test_a_run_with_no_trial_record_writes_its_trial_name_once(seen):
    view, trial, _ = seen
    for text in _states(view):
        assert text.count(trial) == 1, text.count(trial)
    # In the same place as every other run: Run details, after Summary and "How to review this run".
    assert view["cards"][:3] == ["Summary", "How to review this run", "Run details"]
    assert view["cards"][-1] == "Provenance"
    assert view["titleTip"] == trial


def test_no_digest_is_written_outside_provenance(seen):
    view, _, _ = seen
    for text in [view["rest"], *view["evaluators"]]:
        assert not re.search(r"[0-9a-fA-F]{64}", text)


def test_every_file_has_its_own_label(seen):
    view, _, results = seen
    labels = [item["text"] for item in view["files"]]
    assert len(labels) == len(set(labels)), labels
    run = json.loads(next(results.glob("runs/*/run.json")).read_text(encoding="utf-8"))
    assert len(labels) == len(run["artifacts"])
    # Provenance names each digest by the same label as Files.
    digests = [row for row in view["provenanceRows"] if row.endswith(" digest")]
    assert len(digests) == len(set(digests)), digests
    for evidence in view["evidence"]:
        assert len(evidence) == len(set(evidence)), evidence


def test_each_copy_button_has_its_own_label_and_no_row_has_two(seen):
    view, _, _ = seen
    copies = view["copy"]
    assert copies
    assert all(item["siblings"] == 1 for item in copies)
    labels = [item["label"] for item in copies]
    assert len(labels) == len(set(labels)), labels


def test_two_observation_files_are_told_apart_by_a_word_from_their_names(seen):
    view, trial, _ = seen
    files = {item["title"].rsplit("/", 1)[-1]: item["text"] for item in view["files"]}
    labels = {item["label"] for item in view["copy"]}
    if trial == SYSTEM_TEST:
        assert files["observations.mcap"] == "Robot observations"
        assert files["sim-observations.mcap"] == "Robot observations (sim)"
        assert "Copy Robot observations digest" in labels
        assert "Copy Robot observations (sim) digest" in labels
    else:
        # The local run stores no observation file.
        assert "observations.mcap" not in files
