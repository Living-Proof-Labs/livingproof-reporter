# SPDX-License-Identifier: Apache-2.0
"""The Go1 and Booster T1 hallway fixtures are real runs stored like the G1 baseline."""

import hashlib
import json
from pathlib import Path

import pytest
from livingproof_results import assert_conforms

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"

# fixture folder, run id, stored robot name, source CI run
CASES = (
    (
        "go1-hallway",
        "01a28499-5048-7058-a4d4-d3a96d8e0ae6",
        "go1",
        "livingproof-unitree-go1/actions/runs/50087047338",
    ),
    (
        "t1-hallway",
        "01a284de-7b1b-73a6-b693-f17aa043cf46",
        "t1",
        "livingproof-booster-t1/actions/runs/50103239029",
    ),
)


@pytest.mark.parametrize(("folder", "run_id", "robot", "ci_run"), CASES)
def test_the_fixture_is_a_real_run_stored_like_the_g1_baseline(folder, run_id, robot, ci_run):
    fixture = FIXTURES / folder
    run_dir = fixture / "runs" / run_id
    assert_conforms(fixture)
    assert_conforms(run_dir)
    index = json.loads((fixture / "index.json").read_text(encoding="utf-8"))
    assert [entry["id"] for entry in index["runs"]] == [run_id]

    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    for artifact in run["artifacts"]:
        data = (run_dir / artifact["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == artifact["sha256"], artifact["path"]
        assert len(data) == artifact["size_bytes"], artifact["path"]

    assert [e["id"] for e in run["evaluators"]] == [
        "livingproof-run-integrity",
        "livingproof-scenario",
    ]
    roles = {artifact["role"] for artifact in run["artifacts"]}
    assert {"video", "observation", "x-scenario-description", "x-world"} <= roles
    provenance = run["provenance"]
    assert provenance["robot"] == {"name": robot}
    assert provenance["simulator"]["name"] == "mujoco"
    assert provenance["ci_run_url"] == "https://github.com/Living-Proof-Labs/" + ci_run
    assert run["scenario"]["id"] == "walk-hallway"
    assert run["world"]["id"] == "hallway-open"
