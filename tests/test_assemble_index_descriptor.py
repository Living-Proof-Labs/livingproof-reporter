# SPDX-License-Identifier: Apache-2.0
"""Assemble keeps the results index descriptor: limit and source survive, more_available is re-derived."""

import json
import shutil

import pytest
from livingproof_results import GOLDEN_RUN_ID, copy_golden, rebuild_index

from livingproof_reporter.assemble import assemble

SOURCE = {
    "kind": "github-actions-artifacts",
    "location": "Living-Proof-Labs/verification-report-template",
    "ref": "main",
}


def _results(tmp_path, extra_runs: int):
    """The golden results folder plus EXTRA_RUNS newer copies of its run."""
    folder = copy_golden(tmp_path / "results")
    golden = folder / "runs" / GOLDEN_RUN_ID
    for n in range(extra_runs):
        run_id = f"0193a8f0-0000-7000-8000-0000000000{20 + n}"
        copy = folder / "runs" / run_id
        shutil.copytree(golden, copy)
        manifest = json.loads((copy / "run.json").read_text(encoding="utf-8"))
        manifest["id"] = run_id
        (copy / "run.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return folder


def _index(root):
    return json.loads((root / "index.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("extra_runs", "limit", "more_available"),
    [(3, 2, True), (3, 3, True), (2, 3, False), (3, 20, False)],
)
def test_a_capped_index_survives_assemble(tmp_path, extra_runs, limit, more_available):
    folder = _results(tmp_path, extra_runs)
    rebuild_index(folder, limit=limit, source=SOURCE)
    incoming = _index(folder)
    assert incoming["more_available"] is more_available

    out = assemble(folder, tmp_path / "out")

    index = _index(out)
    assert index["runs"] == incoming["runs"]
    assert (index["limit"], index["count"], index["more_available"], index["source"]) == (
        limit,
        incoming["count"],
        more_available,
        SOURCE,
    )
    assert sorted(p.name for p in (out / "runs").iterdir()) == sorted(
        p.name for p in (folder / "runs").iterdir()
    )


def test_an_index_without_a_descriptor_assembles_with_no_limit(tmp_path):
    folder = copy_golden(tmp_path / "results")
    assert set(_index(folder)) == {"runs"}
    out = assemble(folder, tmp_path / "out")
    index = _index(out)
    assert (index["limit"], index["more_available"], index["source"]) == (None, False, None)
    assert index["runs"] == _index(folder)["runs"]


def test_more_available_is_derived_again_not_copied(tmp_path):
    folder = _results(tmp_path, 1)
    rebuild_index(folder, limit=1, source=SOURCE)
    assert _index(folder)["more_available"] is True
    out = assemble(folder, tmp_path / "out")
    # The copy holds the unlisted older run, so the claim still holds after assemble.
    assert (out / "runs" / GOLDEN_RUN_ID / "run.json").is_file()
    assert _index(out)["more_available"] is True


def test_a_whole_number_float_limit_is_read_as_an_integer(tmp_path):
    folder = _results(tmp_path, 2)
    rebuild_index(folder, limit=2, source=SOURCE)
    index = _index(folder)
    index["limit"] = 2.0
    (folder / "index.json").write_text(json.dumps(index), encoding="utf-8")
    out = assemble(folder, tmp_path / "out")
    assert _index(out)["limit"] == 2
