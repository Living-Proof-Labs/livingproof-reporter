# SPDX-License-Identifier: Apache-2.0
"""The deliberate-failure G1 hallway fixture stores why the robot failed, in the evaluator's words."""

import hashlib
import json
from pathlib import Path

from livingproof_results import assert_conforms

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "g1-hallway-deliberate-failure"
RUN_ID = "01a284a3-5870-749e-b0c2-7b838763a804"
RUN_DIR = FIXTURE / "runs" / RUN_ID
REASON = "exit at 9.50 s > 8.00 s"


def _run() -> dict:
    return json.loads((RUN_DIR / "run.json").read_text(encoding="utf-8"))


def test_the_deliberate_failure_fixture_is_the_saved_bytes():
    assert_conforms(FIXTURE)
    run = _run()
    for artifact in run["artifacts"]:
        data = (RUN_DIR / artifact["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == artifact["sha256"], artifact["path"]
    assert run["provenance"]["ci_run_url"].endswith("/actions/runs/50089437335")


def test_it_fails_only_on_the_tightened_exit_crossing_limit():
    run = _run()
    assert run["verdict"] == "FAIL"
    assert [(e["id"], e["verdict"]) for e in run["evaluators"]] == [
        ("livingproof-run-integrity", "PASS"),
        ("livingproof-scenario", "FAIL"),
    ]
    limits = RUN_DIR / "evaluators" / "livingproof-scenario" / "thresholds" / "thresholds.json"
    assert json.loads(limits.read_text(encoding="utf-8"))["limits"]["time_limit"] == 8.0


def test_the_reason_is_stored_evaluator_output_the_page_shows_as_written():
    # The Scenario evaluator wrote the reason into its own output's description.
    # The reporter shows that description as stored, under the evaluator's
    # output on the printable page and inside the evaluator's panel.
    outputs = [a for a in _run()["artifacts"] if a["role"] == "evaluator-output"]
    assert [a["producer"] for a in outputs] == ["livingproof-scenario"]
    assert REASON in outputs[0]["description"]
