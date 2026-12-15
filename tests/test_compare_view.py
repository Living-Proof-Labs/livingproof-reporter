# SPDX-License-Identifier: Apache-2.0
"""Compare runs shows one trial name's runs from stored values only."""

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "compare_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
HISTORY = ROOT / "fixtures" / "design" / "history-example"
TEN = "unitree-g1-stock-mujoco-out-and-back-10"
TWENTY = "unitree-g1-stock-mujoco-out-and-back-20"
HALLWAY = "unitree-g1-stock-mujoco-hallway"

pytestmark = pytest.mark.usefixtures("node")


def _fixture() -> tuple[dict, dict, dict]:
    index = json.loads((HISTORY / "index.json").read_text(encoding="utf-8"))
    runs, results = {}, {}
    for entry in index["runs"]:
        folder = HISTORY / entry["manifest"].rsplit("/", 1)[0]
        run = json.loads((HISTORY / entry["manifest"]).read_text(encoding="utf-8"))
        runs[entry["id"]] = run
        results[entry["id"]] = [
            [evaluator, json.loads((folder / path).read_text(encoding="utf-8"))]
            for evaluator in run["evaluators"]
            for path in [
                artifact["path"]
                for artifact in run["artifacts"]
                if artifact["role"] == "evaluator-result"
                and artifact["producer"] == evaluator["id"]
            ]
        ]
    return index, runs, results


def _view(trial: str, *, mutate=None, sort=None) -> dict:
    index, runs, results = _fixture()
    if mutate:
        mutate(index, runs, results)
    payload = {"index": index, "runs": runs, "results": results, "trial": trial, "sort": sort}
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "TZ": "UTC"},
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _catalog() -> dict:
    catalog = json.loads((HISTORY / "catalog.json").read_text(encoding="utf-8"))
    return {run["id"]: run for trial in catalog["trials"] for run in trial["runs"]}


def test_rows_are_the_trial_names_runs_newest_first_with_stored_values():
    view = _view(TWENTY)
    catalog = _catalog()
    ids = [row["id"] for row in view["rows"]]
    assert len(ids) == 10
    assert ids == sorted(ids, reverse=True)
    for row in view["rows"]:
        listed = catalog[row["id"]]
        assert row["verdict"] == listed["verdict"]
        assert row["trialSeconds"] == listed["duration_s"]
        assert row["findings"] == sum(e["findings"] for e in listed["evaluators"])
    assert view["rows"][0]["short"] == "01a261fe\u2026fa28"
    assert view["rows"][0]["trialTime"] == "6 min 19 s"


def test_summary_is_arithmetic_on_stored_values():
    summary = _view(TWENTY)
    assert summary["summary"]["passed"] == 4
    assert summary["summary"]["passPercent"] == 40
    assert summary["median"] == "6 min 40 s"
    assert (summary["summary"]["minSeconds"], summary["summary"]["maxSeconds"]) == (374, 430)
    assert summary["summary"]["findings"] == 22
    assert summary["summary"]["runsWithFindings"] == 6
    assert summary["summary"]["latest"] == summary["rows"][0]["id"]
    assert (summary["summary"]["firstDay"], summary["summary"]["lastDay"]) == (
        "1 Dec 2026",
        "10 Dec 2026",
    )
    ten = _view(TEN)
    assert ten["summary"]["passPercent"] == 75
    assert ten["median"] == "3 min 8 s"


def test_repeat_variants_share_the_stem():
    assert _view(TWENTY)["variants"] == [TEN]
    assert _view(TEN)["variants"] == [TWENTY]
    assert _view(HALLWAY)["variants"] == []


def test_trend_runs_oldest_to_latest_and_marks_stored_failures():
    view = _view(TWENTY)
    trend = view["trend"]
    assert [point["id"] for point in trend] == [row["id"] for row in reversed(view["rows"])]
    assert [point["failed"] for point in trend] == [
        row["verdict"] == "FAIL" for row in reversed(view["rows"])
    ]
    assert view["findingsTrend"] == [row["findings"] for row in reversed(view["rows"])]


def test_headings_sort_and_missing_values_sort_last():
    by_time = _view(TWENTY, sort=["trial-time", "ascending"])["rows"]
    times = [row["trialSeconds"] for row in by_time]
    assert times == sorted(times)
    by_findings = _view(TWENTY, sort=["findings", "descending"])["rows"]
    assert [row["findings"] for row in by_findings][:2] == [5, 4]
    by_clearance = _view(TWENTY, sort=["evaluator:example-clearance-check", "ascending"])["rows"]
    assert [row["verdict"] for row in by_clearance][:3] == ["FAIL"] * 3

    def lose(index, runs, results):
        first = next(e["id"] for e in index["runs"] if e["trial"]["name"] == TWENTY)
        del runs[first]["provenance"]["completed_at"]
        results[first][1][1] = None

    view = _view(TWENTY, mutate=lose, sort=["trial-time", "descending"])
    assert view["rows"][-1]["trialSeconds"] is None
    assert view["summary"]["timed"] == 9
    missing = next(row for row in view["rows"] if row["trialSeconds"] is None)
    assert missing["findings"] is None
    assert view["summary"]["findingsRuns"] == 9


def test_the_built_viewer_carries_the_compare_view():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    for text in (
        "Compare runs",
        "Results, one row per run",
        "Most common failure reasons",
        "Not stored",
        "aria-sort",
        "aria-pressed",
    ):
        assert text in app
    assert "tr.is-failed td:first-child" in css
    assert "inset 3px 0 0 var(--fail)" in css
