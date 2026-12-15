# SPDX-License-Identifier: Apache-2.0
"""The viewer names artifact roles only through the livingproof-results contract."""

import json
import subprocess
from pathlib import Path

import livingproof_results
import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "roles_probe.mjs"

pytestmark = pytest.mark.usefixtures("node")


def _probe(payload: dict | None = None) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload or {}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _contract_constants() -> dict[str, str]:
    return {
        name: getattr(livingproof_results, name)
        for name in dir(livingproof_results)
        if name.startswith("ROLE_") and isinstance(getattr(livingproof_results, name), str)
    }


def _schema_role_enum() -> list[str]:
    return livingproof_results.load_schema()["$defs"]["role"]["anyOf"][0]["enum"]


def test_viewer_role_constants_are_the_results_role_constants():
    # Same names, same values: a role renamed, added or dropped in
    # livingproof-results fails here until viewer/src/roles.ts follows.
    assert _probe()["constants"] == _contract_constants()


def test_viewer_role_list_is_the_served_schema_enum():
    roles = _probe()["roles"]
    assert roles == list(livingproof_results.ROLES)
    assert roles == _schema_role_enum()


def test_has_role_matches_only_the_exact_contract_role():
    constants = _contract_constants()
    observation = constants["ROLE_OBSERVATION"]
    result = constants["ROLE_EVALUATOR_RESULT"]
    got = _probe(
        {
            "records": [
                [{"role": observation}, observation],
                [{"role": result}, result],
                [{"role": result}, observation],
                [{"role": "observations"}, observation],
                [{}, observation],
                [None, observation],
                [observation, observation],
            ]
        }
    )["matches"]
    assert got == [True, True, False, False, False, False, False]


def test_observation_rows_follow_the_contract_observation_role():
    observation = _contract_constants()["ROLE_OBSERVATION"]
    got = _probe(
        {
            "observations": [
                {"role": observation, "path": "a.mcap"},
                {"role": _contract_constants()["ROLE_FILE"], "path": "b.mcap"},
            ]
        }
    )
    assert got["observations"] == 1
