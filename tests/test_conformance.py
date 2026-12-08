# SPDX-License-Identifier: Apache-2.0
"""The reporter reads the shared golden results folder only after it conforms."""

import json
import threading
import tomllib
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import pytest
from livingproof_results import GOLDEN_RUN_ID, assert_conforms, copy_golden, run_ids
from packaging.requirements import Requirement
from packaging.version import Version

from livingproof_reporter.server import create_server

ROOT = Path(__file__).resolve().parents[1]
MINIMUM_LIVINGPROOF_RESULTS_VERSION = Version("2.1.0")


def _serve(results_dir: Path) -> None:
    server = create_server(results_dir, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        index = json.loads(urlopen(f"{base}/index.json").read().decode("utf-8"))
        assert [entry["id"] for entry in index["runs"]] == [GOLDEN_RUN_ID]
        manifest = index["runs"][0]["manifest"]
        run_doc = json.loads(urlopen(f"{base}/{manifest}").read().decode("utf-8"))
        assert run_doc["id"] == GOLDEN_RUN_ID
        artifact = run_doc["artifacts"][0]
        rel = "/".join(quote(part) for part in artifact["path"].split("/"))
        served = urlopen(f"{base}/runs/{quote(GOLDEN_RUN_ID)}/{rel}").read()
        on_disk = results_dir.joinpath("runs", GOLDEN_RUN_ID, *artifact["path"].split("/"))
        assert served == on_disk.read_bytes()
    finally:
        server.shutdown()
        server.server_close()


def test_reporter_reads_the_golden_results_folder(tmp_path):
    folder = copy_golden(tmp_path / "golden")
    assert_conforms(folder)
    for run_id in run_ids(folder):
        assert_conforms(folder / "runs" / run_id)
    _serve(folder)


def _assert_livingproof_results_floor(requirement: Requirement) -> None:
    assert requirement.name == "livingproof-results"
    assert "2.0.9" not in requirement.specifier
    specifiers = list(requirement.specifier)
    assert len(specifiers) == 1, (
        f"Expected exactly one livingproof-results specifier, got {requirement.specifier!r}"
    )
    specifier = specifiers[0]
    assert specifier.operator == ">=", (
        f"Expected a livingproof-results '>=' floor, got {requirement.specifier!r}"
    )
    assert Version(specifier.version) >= MINIMUM_LIVINGPROOF_RESULTS_VERSION, (
        f"Expected livingproof-results floor >= 2.1.0, got {requirement.specifier!r}"
    )


def test_livingproof_results_floor_is_2_1_0():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = [Requirement(dep) for dep in data["project"]["dependencies"]]
    (requirement,) = [item for item in requirements if item.name == "livingproof-results"]
    _assert_livingproof_results_floor(requirement)


@pytest.mark.parametrize(
    "spec",
    [
        "livingproof-results>=2.1.0",
        "livingproof-results>=2.2.0",
        "livingproof-results>=3.0.0",
    ],
)
def test_livingproof_results_floor_accepts_higher_floors(spec: str) -> None:
    _assert_livingproof_results_floor(Requirement(spec))


@pytest.mark.parametrize(
    "spec",
    [
        "livingproof-results",
        "livingproof-results>=2.0.9",
        "livingproof-results>=2.0.0",
        "livingproof-results!=2.0.9",
        "livingproof-results>=2.1.0,<3.0.0",
        "livingproof-results==2.1.0",
        "livingproof-results==2.2.0",
        "livingproof-results===2.1.0",
        "livingproof-results>=2.1.0,<=2.1.0",
    ],
)
def test_livingproof_results_floor_rejects_missing_or_lower_floors(spec: str) -> None:
    with pytest.raises(AssertionError):
        _assert_livingproof_results_floor(Requirement(spec))


def _record_assert_conforms(monkeypatch) -> list[Path]:
    seen: list[Path] = []
    real = assert_conforms

    def spy(folder: Path) -> None:
        seen.append(Path(folder).resolve())
        real(folder)

    monkeypatch.setattr(f"{__name__}.assert_conforms", spy)
    return seen


def test_reader_calls_assert_conforms_on_the_golden_results_folder(tmp_path, monkeypatch):
    """Fails when assert_conforms is no longer called on the golden results folder."""
    seen = _record_assert_conforms(monkeypatch)
    test_reporter_reads_the_golden_results_folder(tmp_path)
    results_folders = [
        path
        for path in seen
        if (path / "index.json").is_file() and not (path / "run.json").exists()
    ]
    assert results_folders, "assert_conforms was not called on the results folder"


def test_reader_calls_assert_conforms_on_the_golden_run_folder(tmp_path, monkeypatch):
    """Fails when assert_conforms is no longer called on the golden run folder."""
    seen = _record_assert_conforms(monkeypatch)
    test_reporter_reads_the_golden_results_folder(tmp_path)
    run_folders = [path for path in seen if (path / "run.json").is_file()]
    assert [path.name for path in run_folders] == [GOLDEN_RUN_ID]
