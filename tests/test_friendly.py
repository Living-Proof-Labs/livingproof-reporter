# SPDX-License-Identifier: Apache-2.0
"""Kind labels: scenario words, run dates, short ids, file names in words."""

import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "friendly_probe.mjs"

pytestmark = pytest.mark.usefixtures("node")


def _run(payload: dict) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
        # Dates are the reader's own, so the expectations fix one zone.
        env={**os.environ, "TZ": "Australia/Sydney"},
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_a_trial_name_reads_as_words_with_the_repeat_as_a_chip():
    names = [
        "unitree-g1-stock-mujoco-out-and-back-20",
        "unitree-g1-stock-mujoco-hallway",
        "example-lone-trial",
    ]
    got = _run({"names": names})["scenarios"]
    assert got[0] == {
        "words": "Unitree G1 stock MuJoCo out and back",
        "chip": "\u00d720",
        "text": "Unitree G1 stock MuJoCo out and back \u00d720",
    }
    assert got[1]["words"] == "Unitree G1 stock MuJoCo hallway"
    assert got[1]["chip"] is None
    assert got[2]["words"] == "Example lone trial"


def test_a_model_word_keeps_its_own_capitals():
    names = [
        "unitree-go1-playground-mujoco-hallway",
        "booster-t1-playground-mujoco-hallway",
        "unitree-g1-stock-mujoco-hallway",
    ]
    got = [scenario["words"] for scenario in _run({"names": names})["scenarios"]]
    assert got == [
        "Unitree Go1 playground MuJoCo hallway",
        "Booster T1 playground MuJoCo hallway",
        "Unitree G1 stock MuJoCo hallway",
    ]


def _run_at(number: int, started: str | None) -> dict:
    return {"id": f"01a25000-0000-7000-8000-{number:012d}", "startedAt": started}


def test_runs_are_named_by_date_alone_when_no_two_share_one():
    runs = [
        _run_at(1, "2026-12-09T22:09:00Z"),  # 10 Dec in Sydney
        _run_at(2, "2026-12-10T22:12:00Z"),  # 11 Dec
    ]
    dates = _run({"names": [], "runs": runs})["dates"]
    assert dates[runs[0]["id"]] == {"short": "10 Dec", "label": "Run on 10 Dec"}
    assert dates[runs[1]["id"]] == {"short": "11 Dec", "label": "Run on 11 Dec"}


def test_two_runs_on_one_date_are_told_apart_by_the_time():
    runs = [
        _run_at(1, "2026-12-10T22:06:00Z"),  # 11 Dec, 09:06 in Sydney
        _run_at(2, "2026-12-10T22:30:00Z"),  # 11 Dec, 09:30
        _run_at(3, "2026-12-09T22:00:00Z"),  # 10 Dec, alone
    ]
    dates = _run({"names": [], "runs": runs})["dates"]
    assert dates[runs[0]["id"]]["label"] == "Run on 11 Dec, 09:06"
    assert dates[runs[1]["id"]]["label"] == "Run on 11 Dec, 09:30"
    assert dates[runs[2]["id"]]["label"] == "Run on 10 Dec"
    assert dates[runs[0]["id"]]["short"] == "11 Dec, 09:06"


def test_the_year_appears_only_when_the_runs_span_more_than_one():
    runs = [_run_at(1, "2026-12-10T01:00:00Z"), _run_at(2, "2027-01-10T01:00:00Z")]
    dates = _run({"names": [], "runs": runs})["dates"]
    assert dates[runs[0]["id"]]["label"] == "Run on 10 Dec 2026"
    assert dates[runs[1]["id"]]["label"] == "Run on 10 Jan 2027"


def test_a_run_with_no_stored_time_says_so():
    runs = [_run_at(1, None), _run_at(2, "2026-12-10T22:06:00Z")]
    dates = _run({"names": [], "runs": runs})["dates"]
    assert dates[runs[0]["id"]]["label"] == "Run (time not recorded)"
    assert dates[runs[1]["id"]]["label"] == "Run on 11 Dec"


def test_a_long_digest_shows_eight_characters_and_an_ellipsis():
    digest = "8ffb632d466022b02f50907935014b277584024a10b437d5ddbe66169208dde8"
    got = _run({"names": [], "hex": [digest, "4ad9b62"]})["hex"]
    assert got == ["8ffb632d\u2026", "4ad9b62"]


def test_files_are_named_in_words_by_their_role():
    got = _run(
        {
            "names": [],
            "files": [
                ["trial", None],
                ["observation", None],
                ["evidence-manifest", None],
                ["evaluator-result", "example-path-check"],
                ["video", None],
                ["x-scenario-description", None],
                ["x-world", None],
                [None, None],
            ],
        }
    )["files"]
    assert got == [
        "Trial setup",
        "Robot observations",
        "Evidence index",
        "Example Path Check result",
        "Screencast",
        "Scenario description",
        "World document",
        "Saved file",
    ]


def test_relative_time_is_only_offered_for_the_last_two_weeks():
    now = 1_800_000_000_000
    day = 86_400_000

    def iso(ms: int) -> str:
        return datetime.fromtimestamp(ms / 1000, UTC).isoformat()

    times = [[iso(now - day), now], [iso(now - 3 * day), now], [iso(now - 30 * day), now]]
    got = _run({"names": [], "times": times})["relative"]
    assert got == ["yesterday", "3 days ago", None]


def _file(role: str, path: str, evaluator: str | None = None) -> dict:
    return {"role": role, "evaluator": evaluator, "path": path}


def test_two_files_of_one_kind_get_a_word_from_their_own_names():
    files = [
        _file("observation", "trials/t/observation/observations.mcap"),
        _file("observation", "trials/t/observation/sim-observations.mcap"),
        _file("evidence-manifest", "trials/t/evidence-manifest/manifest.json"),
    ]
    got = _run({"names": [], "unique": files})["unique"]
    assert got == ["Robot observations", "Robot observations (sim)", "Evidence index"]


def test_both_files_get_a_word_when_each_name_has_one():
    files = [
        _file("observation", "trials/t/observation/base-observations.mcap"),
        _file("observation", "trials/t/observation/arm-observations.mcap"),
    ]
    got = _run({"names": [], "unique": files})["unique"]
    assert got == ["Robot observations (base)", "Robot observations (arm)"]


def test_files_whose_names_add_no_word_are_numbered():
    files = [
        _file("observation", "a/observations.mcap"),
        _file("observation", "b/observations.mcap"),
    ]
    got = _run({"names": [], "unique": files})["unique"]
    assert got == ["Robot observations 1", "Robot observations 2"]


def test_repeated_labels_are_numbered_and_lone_ones_left_alone():
    got = _run({"names": [], "numbered": ["A", "B", "A"]})["numbered"]
    assert got == ["A 1", "B", "A 2"]


def test_review_instructions_role_has_a_friendly_file_label():
    got = _run({"names": [], "files": [["review-instructions", None]]})["files"]
    assert got == ["Review instructions"]
