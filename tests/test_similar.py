# SPDX-License-Identifier: Apache-2.0
"""Similar runs: stored values and arithmetic on them, no wording of the reporter's own."""

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "similar_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"

pytestmark = pytest.mark.usefixtures("node")


def _run(payload: dict) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _row(number: int, verdict: str = "PASS", findings: int | None = 0, seconds: int | None = 400):
    return {
        "id": f"01a25000-0000-7000-8000-{number:012d}",
        "trial": "example-trial-20",
        "verdict": verdict,
        "startedAt": None,
        "marks": [],
        "trialSeconds": seconds,
        "findings": findings,
    }


def test_the_view_places_one_run_among_its_trial_name():
    rows = [_row(n) for n in range(1, 9)]
    rows[6] = _row(7, "FAIL", 4, 500)
    rows[7] = _row(8, "PASS", 0, 300)
    view = _run({"rows": rows, "id": rows[7]["id"]})["view"]
    assert (view["position"], view["total"]) == (8, 8)
    assert view["later"] is None
    assert view["previous"]["id"] == rows[6]["id"]
    assert view["findings"] == {"now": 0, "delta": -4}
    assert view["duration"]["nowSeconds"] == 300
    assert view["duration"]["earlierRuns"] == 7
    assert view["duration"]["earlierTimed"] == 7
    assert view["duration"]["earlierMedianSeconds"] == 400
    assert view["tiles"][0]["id"] == rows[7]["id"]


def test_a_middle_run_names_the_latest_later_run():
    rows = [_row(n) for n in range(1, 5)]
    view = _run({"rows": rows, "id": rows[1]["id"]})["view"]
    assert (view["position"], view["total"]) == (2, 4)
    assert view["later"]["count"] == 2
    assert view["later"]["latest"]["id"] == rows[3]["id"]


def test_the_earliest_run_has_no_previous_run():
    rows = [_row(1), _row(2)]
    view = _run({"rows": rows, "id": rows[0]["id"]})["view"]
    assert view["previous"] is None
    assert view["findings"]["delta"] is None
    assert view["duration"]["earlierMedianSeconds"] is None


def test_unread_findings_and_times_are_not_filled_in():
    rows = [_row(1, findings=None, seconds=None), _row(2, findings=3, seconds=None)]
    view = _run({"rows": rows, "id": rows[1]["id"]})["view"]
    assert view["findings"] == {"now": 3, "delta": None}
    assert view["duration"]["earlierTimed"] == 0
    assert view["duration"]["earlierMedianSeconds"] is None


def test_there_is_no_view_for_one_run_or_an_unknown_id():
    rows = [_row(1)]
    assert _run({"rows": rows, "id": rows[0]["id"]})["view"] is None
    rows = [_row(1), _row(2)]
    assert _run({"rows": rows, "id": "not-a-run"})["view"] is None


def test_the_strip_is_capped_and_always_holds_this_run():
    rows = [_row(n) for n in range(1, 21)]
    old = rows[2]
    view = _run({"rows": rows, "id": old["id"]})["view"]
    assert len(view["tiles"]) == 12
    assert view["tilesHidden"] == 8
    assert old["id"] in [tile["id"] for tile in view["tiles"]]
    assert view["tiles"][0]["id"] == rows[-1]["id"]


def test_the_closest_earlier_sibling_run_is_the_newest_one_before_this_run():
    this = _row(10)
    siblings = [_row(n) for n in (3, 8, 12, 15)]
    near = _run({"rows": [this, _row(11)], "id": this["id"], "variant": siblings})["sibling"]
    assert near["id"] == siblings[1]["id"]
    after_all = _run({"rows": [this, _row(11)], "id": _row(1)["id"], "variant": siblings})
    assert after_all["sibling"] is None


def test_deltas_use_a_true_minus_sign():
    deltas = _run({"rows": [], "id": "", "deltas": [-4, 0, 2]})["deltas"]
    assert deltas == ["\u22124", "no change", "+2"]


def test_one_timed_earlier_run_reads_as_its_own_time_not_a_median():
    earlier = _run(
        {"rows": [], "id": "", "earlier": [[1, 1, "6m"], [1, 3, "6m"], [2, 2, "7m"], [2, 3, "7m"]]}
    )["earlier"]
    assert earlier == [
        "the 1 earlier run\u2019s time: 6m",
        "1 of the 3 earlier runs has a time: 6m",
        "median of the 2 earlier runs: 7m",
        "median of 2 of the 3 earlier runs: 7m",
    ]
    assert "the 1 earlier runs" not in (STATIC / "app.js").read_text(encoding="utf-8")


def test_the_year_is_dropped_only_when_every_tile_shares_it():
    same = _run({"rows": [], "id": "", "days": ["9 Dec 2026", "10 Dec 2026", None]})["day"]
    assert same == ["9 Dec", "10 Dec", None]
    mixed = _run({"rows": [], "id": "", "days": ["30 Dec 2026", "2 Jan 2027"]})["day"]
    assert mixed == ["30 Dec 2026", "2 Jan 2027"]


def test_the_source_adds_no_verdict_wording():
    for path in (ROOT / "viewer" / "src" / "similar.ts", STATIC / "app.js"):
        text = path.read_text(encoding="utf-8")
        assert "to pass" not in text
        assert "innerHTML" not in text
