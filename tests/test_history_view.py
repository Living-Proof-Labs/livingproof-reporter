# SPDX-License-Identifier: Apache-2.0
"""The run history page lists every run newest first, by day, with trial names."""

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "history_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
TEN = "unitree-g1-stock-mujoco-out-and-back-10"
TWENTY = "unitree-g1-stock-mujoco-out-and-back-20"
HALLWAY = "unitree-g1-stock-mujoco-hallway"

pytestmark = pytest.mark.usefixtures("node")


def _fixture() -> tuple[dict, dict]:
    index = json.loads((HISTORY / "index.json").read_text(encoding="utf-8"))
    runs = {
        entry["id"]: json.loads((HISTORY / entry["manifest"]).read_text(encoding="utf-8"))
        for entry in index["runs"]
    }
    return index, runs


def _view(index: dict, runs: dict, *, tz: str = "UTC", **extra) -> dict:
    payload = {"index": index, "runs": runs, **extra}
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "TZ": tz},
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_every_run_is_listed_newest_first_by_uuidv7_id():
    index, runs = _fixture()
    view = _view(index, runs)
    ids = [row["id"] for row in view["rows"]]
    assert sorted(ids) == sorted(entry["id"] for entry in index["runs"])
    assert ids == sorted(ids, reverse=True)
    starts = {entry["id"]: entry["started_at"] for entry in index["runs"]}
    assert [starts[i] for i in ids] == sorted(starts.values(), reverse=True)


def test_rows_link_to_their_run_report_and_keep_stored_verdicts():
    index, runs = _fixture()
    view = _view(index, runs)
    stored = {entry["id"]: entry["verdict"] for entry in index["runs"]}
    for row in view["rows"]:
        assert row["href"] == "#run=" + row["id"]
        assert row["verdict"] == stored[row["id"]]
        evaluators = runs[row["id"]]["evaluators"]
        assert row["marks"] == [
            {"id": e["id"], "verdict": e["verdict"], "participation": e.get("participation")}
            for e in evaluators
        ]
    assert view["markOrder"] == [
        "example-clearance-check",
        "example-path-check",
        "example-timing-check",
    ]


def test_runs_group_by_the_readers_day():
    index, runs = _fixture()
    utc = _view(index, runs)
    assert [group["day"] for group in utc["days"]][:3] == [
        "11 Dec 2026",
        "10 Dec 2026",
        "9 Dec 2026",
    ]
    assert utc["days"][-1]["day"] == "1 Dec 2026"
    flat = [i for group in utc["days"] for i in group["ids"]]
    assert flat == [row["id"] for row in utc["rows"]]
    assert utc["rows"][0]["clock"] == "08:49 UTC"
    # The same instants fall on other days, and show another zone, in Sydney.
    sydney = _view(index, runs, tz="Australia/Sydney")
    assert sydney["rows"][0]["clock"].startswith("19:49 ")
    assert sydney["days"][0] == {
        "day": "11 Dec 2026",
        "ids": [utc["rows"][0]["id"], utc["rows"][1]["id"]],
    }


def test_trial_names_list_counts_latest_run_and_compare_links():
    index, runs = _fixture()
    view = _view(index, runs)
    assert [(n["name"], n["count"], n["short"]) for n in view["names"]] == [
        (HALLWAY, 6, "hallway"),
        (TEN, 8, "out-and-back-10"),
        (TWENTY, 10, "out-and-back-20"),
    ]
    newest = {}
    for row in view["rows"]:
        newest.setdefault(row["trial"], row["id"])
    for item in view["names"]:
        assert item["latest"] == newest[item["name"]]
        assert item["href"] == "#compare=" + item["name"]


def test_the_repeat_suffix_is_split_from_the_trial_name():
    index, runs = _fixture()
    parts = {row["trial"]: row["parts"] for row in _view(index, runs)["rows"]}
    assert parts[TEN] == {"stem": "unitree-g1-stock-mujoco-out-and-back", "suffix": "-10"}
    assert parts[TWENTY]["suffix"] == "-20"
    assert parts[HALLWAY] == {"stem": HALLWAY, "suffix": None}


def test_find_a_run_matches_trial_names():
    index, runs = _fixture()
    view = _view(index, runs, query="Out-And-Back-20")
    assert len(view["filtered"]) == 10
    assert all(row["trial"] == TWENTY for row in view["rows"] if row["id"] in view["filtered"])
    assert _view(index, runs, query="no such trial")["filtered"] == []


def test_a_run_file_that_is_not_read_keeps_its_index_row_without_marks():
    index, runs = _fixture()
    missing = index["runs"][0]["id"]
    del runs[missing]
    view = _view(index, runs)
    row = next(row for row in view["rows"] if row["id"] == missing)
    assert row["marks"] is None
    assert row["verdict"] == index["runs"][0]["verdict"]


def test_the_page_fragment_names_the_view():
    index, runs = _fixture()
    routes = _view(
        index,
        runs,
        hashes=["", "#history", "#run=01a2", "#compare=" + TEN, "#run=", "#compare=%E0%A4%A"],
    )["routes"]
    assert routes == [
        {"view": "history"},
        {"view": "history"},
        {"view": "run", "id": "01a2"},
        {"view": "compare", "trial": TEN},
        {"view": "history"},
        {"view": "history"},
    ]


def test_evaluator_panel_route_parsing_and_href_encoding():
    index, runs = _fixture()
    special_id = "review/keel+dot:a&b=c 1%2"
    view = _view(
        index,
        runs,
        hashes=[
            "#run=01a2&evaluator=ev-1",
            "#evaluator=ev-2&run=01a2",
            "#run=01a2&evaluator="
            + special_id.replace("%", "%25")
            .replace("&", "%26")
            .replace("=", "%3D")
            .replace(" ", "%20")
            .replace("/", "%2F")
            .replace(":", "%3A")
            .replace("+", "%2B"),
            "#run=01a2&evaluator=",
            "#run=01a2&evaluator=%E0%A4%A",
            "#run=01a2&evaluator=ev-1&evaluator=ev-2",
            "#run=01a2&run=01a3&evaluator=ev-1",
            "#compare=trial&run=01a2",
            "#compare=foo&bar",
            "#evaluator=ev-1",
            "#run=01a2&extra=ignored&evaluator=ev-3",
        ],
        evaluatorHrefs=[
            {"run": "01a2", "evaluator": None},
            {"run": "01a2", "evaluator": ""},
            {"run": "01a2", "evaluator": special_id},
        ],
        singleRunChecks=[
            {"hash": "#run=01a2&evaluator=ev-1", "run": "01a2"},
            {"hash": "#evaluator=ev-2", "run": "01a2"},
            {"hash": "#run=other&evaluator=ev-1", "run": "01a2"},
            {"hash": "#run=01a2&evaluator=ev-1&evaluator=ev-2", "run": "01a2"},
            {"hash": "#run=01a2&evaluator=%E0%A4%A", "run": "01a2"},
            {"hash": "#compare=trial", "run": "01a2"},
            {"hash": "#run=01a2", "run": "01a2"},
            {"hash": "", "run": "01a2"},
        ],
    )
    assert view["routes"] == [
        {"view": "run", "id": "01a2", "evaluator": "ev-1"},
        {"view": "run", "id": "01a2", "evaluator": "ev-2"},
        {"view": "run", "id": "01a2", "evaluator": special_id},
        {"view": "run", "id": "01a2"},
        {"view": "run", "id": "01a2"},
        {"view": "run", "id": "01a2"},
        {"view": "history"},
        {"view": "history"},
        {"view": "compare", "trial": "foo&bar"},
        {"view": "history"},
        {"view": "run", "id": "01a2", "evaluator": "ev-3"},
    ]
    assert view["evaluatorHrefs"][:2] == ["#run=01a2", "#run=01a2"]
    encoded_route = _view(index, runs, hashes=[view["evaluatorHrefs"][2]])["routes"][0]
    assert encoded_route == {"view": "run", "id": "01a2", "evaluator": special_id}
    assert view["singleRunEvaluators"] == [
        "ev-1",
        "ev-2",
        None,
        None,
        None,
        None,
        None,
        None,
    ]


def test_the_built_viewer_carries_the_history_page():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    source_css = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    for text in (
        "Run history",
        "Scenarios",
        "All runs, newest first",
        "Find a run",
        "View report",
    ):
        assert text in app
    for rule in (".history-row {", ".trial-suffix {", ".history-mark.eval-pip {"):
        assert rule in source_css
    for rule in (".history-row{", ".trial-suffix{", ".history-mark.eval-pip{"):
        assert rule in css
