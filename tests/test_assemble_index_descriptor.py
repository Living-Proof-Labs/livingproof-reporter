# SPDX-License-Identifier: Apache-2.0
"""Assemble keeps the results index descriptor and omits unlisted runs past the limit."""

import json
import shutil

import livingproof_results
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
def test_a_capped_index_survives_assemble_without_unlisted_runs(
    tmp_path, extra_runs, limit, more_available
):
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
        entry["id"] for entry in incoming["runs"]
    )
    assert livingproof_results.conformance_problems(out) == []


def test_an_index_without_a_descriptor_assembles_with_no_limit(tmp_path):
    folder = copy_golden(tmp_path / "results")
    assert set(_index(folder)) == {"runs"}
    out = assemble(folder, tmp_path / "out")
    index = _index(out)
    assert (index["limit"], index["more_available"], index["source"]) == (None, False, None)
    assert index["runs"] == _index(folder)["runs"]


def test_unlisted_older_run_is_omitted_while_more_available_is_preserved(tmp_path):
    folder = _results(tmp_path, 1)
    rebuild_index(folder, limit=1, source=SOURCE)
    assert _index(folder)["more_available"] is True
    out = assemble(folder, tmp_path / "out")
    assert not (out / "runs" / GOLDEN_RUN_ID).exists()
    assert _index(out)["more_available"] is True
    assert _index(out)["count"] == 1
    assert livingproof_results.conformance_problems(out) == []


def test_capped_index_without_extra_run_preserves_more_available(tmp_path):
    folder = _results(tmp_path, 1)
    rebuild_index(folder, limit=2, source=SOURCE, more_available=True)
    assert len(list((folder / "runs").iterdir())) == 2
    out = assemble(folder, tmp_path / "out")
    assert (_index(out)["limit"], _index(out)["count"], _index(out)["more_available"]) == (
        2,
        2,
        True,
    )
    assert livingproof_results.conformance_problems(out) == []


def test_partial_capped_index_without_more_available_preserves_flag(tmp_path):
    folder = _results(tmp_path, 1)
    rebuild_index(folder, limit=1, source=SOURCE)
    index = _index(folder)
    del index["more_available"]
    (folder / "index.json").write_text(json.dumps(index), encoding="utf-8")
    out = assemble(folder, tmp_path / "out")
    assert not (out / "runs" / GOLDEN_RUN_ID).exists()
    assert (_index(out)["limit"], _index(out)["count"], _index(out)["more_available"]) == (
        1,
        1,
        True,
    )
    assert livingproof_results.conformance_problems(out) == []


def test_views_are_collected_only_from_listed_runs(tmp_path, monkeypatch):
    folder = _results(tmp_path, 1)
    rebuild_index(folder, limit=1, source=SOURCE)
    seen: list[tuple[str, list[str]]] = []

    def fake_stored(results_dir, run_ids):
        seen.append((str(results_dir), list(run_ids)))
        return set()

    monkeypatch.setattr("livingproof_reporter.assemble.stored_evaluator_ids", fake_stored)
    out = assemble(folder, tmp_path / "out")
    assert len(seen) == 1
    assert seen[0][0] != str(folder)
    assert seen[0][1] == [entry["id"] for entry in _index(out)["runs"]]
    assert GOLDEN_RUN_ID not in seen[0][1]


def test_installed_view_used_only_by_unlisted_run_is_not_copied(tmp_path):
    folder = _results(tmp_path, 1)
    older_manifest_path = folder / "runs" / GOLDEN_RUN_ID / "run.json"
    older = json.loads(older_manifest_path.read_text(encoding="utf-8"))
    older["evaluators"].append({**older["evaluators"][0], "id": "example-lantern-check"})
    older_manifest_path.write_text(json.dumps(older, indent=2) + "\n", encoding="utf-8")

    # Positive control: when the older run is listed, its registered view is copied.
    rebuild_index(folder, limit=None, source=SOURCE)
    full = assemble(folder, tmp_path / "full")
    views = json.loads((full / "evaluators" / "views.json").read_text(encoding="utf-8"))
    assert "example-lantern-check" in views["views"]

    rebuild_index(folder, limit=1, source=SOURCE)
    out = assemble(folder, tmp_path / "out")
    assert not (out / "runs" / GOLDEN_RUN_ID).exists()
    assert not (out / "evaluators").exists()
    assert _index(out)["more_available"] is True
    assert livingproof_results.conformance_problems(out) == []


def test_replacing_legacy_assembled_output_drops_unlisted_run(tmp_path):
    folder = _results(tmp_path, 1)
    rebuild_index(folder, limit=1, source=SOURCE)
    out = assemble(folder, tmp_path / "out")
    # Simulate an older assemble output that still stored the unlisted older run.
    shutil.copytree(folder / "runs" / GOLDEN_RUN_ID, out / "runs" / GOLDEN_RUN_ID)
    assert livingproof_results.conformance_problems(out) == []

    replaced = assemble(folder, tmp_path / "out")
    assert not (replaced / "runs" / GOLDEN_RUN_ID).exists()
    assert _index(replaced)["more_available"] is True
    assert livingproof_results.conformance_problems(replaced) == []


def test_partial_capped_index_at_limit_without_more_available_is_false(tmp_path):
    folder = _results(tmp_path, 1)
    rebuild_index(folder, limit=2, source=SOURCE)
    index = _index(folder)
    del index["more_available"]
    (folder / "index.json").write_text(json.dumps(index), encoding="utf-8")
    out = assemble(folder, tmp_path / "out")
    assert (_index(out)["limit"], _index(out)["count"], _index(out)["more_available"]) == (
        2,
        2,
        False,
    )
    assert livingproof_results.conformance_problems(out) == []


def test_empty_runs_folder_assembles_with_and_without_limit(tmp_path):
    for idx, limit in enumerate((None, 2)):
        folder = tmp_path / f"empty-{idx}"
        (folder / "runs").mkdir(parents=True)
        rebuild_index(folder, limit=limit, source=SOURCE)
        out = assemble(folder, tmp_path / f"out-{idx}")
        assert list((out / "runs").iterdir()) == []
        assert (_index(out)["limit"], _index(out)["count"], _index(out)["more_available"]) == (
            limit,
            0,
            False,
        )
        assert livingproof_results.conformance_problems(out) == []


def test_a_whole_number_float_limit_is_read_as_an_integer(tmp_path):
    folder = _results(tmp_path, 2)
    rebuild_index(folder, limit=2, source=SOURCE)
    index = _index(folder)
    index["limit"] = 2.0
    (folder / "index.json").write_text(json.dumps(index), encoding="utf-8")
    out = assemble(folder, tmp_path / "out")
    assert _index(out)["limit"] == 2
    assert type(_index(out)["limit"]) is int
    assert _index(out)["more_available"] is True
    assert not (out / "runs" / GOLDEN_RUN_ID).exists()
