# SPDX-License-Identifier: Apache-2.0
"""The G1 hallway baseline fixture is a real run that stores what the legacy report showed."""

import hashlib
import json
from pathlib import Path

from livingproof_results import assert_conforms

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "g1-hallway-baseline"
RUN_ID = "01a28276-26cb-7764-94d5-fb7d5b2908c4"
RUN_DIR = FIXTURE / "runs" / RUN_ID


def _run() -> dict:
    return json.loads((RUN_DIR / "run.json").read_text(encoding="utf-8"))


def test_the_fixture_conforms_and_lists_one_run():
    assert_conforms(FIXTURE)
    assert_conforms(RUN_DIR)
    index = json.loads((FIXTURE / "index.json").read_text(encoding="utf-8"))
    assert [entry["id"] for entry in index["runs"]] == [RUN_ID]


def test_every_stored_file_matches_its_recorded_digest():
    for artifact in _run()["artifacts"]:
        data = (RUN_DIR / artifact["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == artifact["sha256"], artifact["path"]
        assert len(data) == artifact["size_bytes"], artifact["path"]


def test_it_stores_what_the_legacy_report_showed():
    run = _run()
    assert [e["id"] for e in run["evaluators"]] == [
        "livingproof-run-integrity",
        "livingproof-scenario",
    ]
    roles = {artifact["role"] for artifact in run["artifacts"]}
    assert {"video", "observation", "x-scenario-description", "x-world"} <= roles
    provenance = run["provenance"]
    assert provenance["robot"] == {"name": "g1"}
    assert provenance["ci_run_url"].endswith("/actions/runs/49983262564")
    assert provenance["commit"]
    assert run["scenario"]["id"] == "walk-hallway"
    assert run["world"]["id"] == "hallway-open"
