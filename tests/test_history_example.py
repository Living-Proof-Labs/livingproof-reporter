# SPDX-License-Identifier: Apache-2.0
"""The fictional history fixture matches its catalog and the run contract."""

import importlib.util
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from livingproof_results import assert_conforms

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "design" / "history-example"
RUNS = FIXTURE / "runs"

EXPECTED_COUNTS = {
    "unitree-g1-stock-mujoco-out-and-back-10": 8,
    "unitree-g1-stock-mujoco-out-and-back-20": 10,
    "unitree-g1-stock-mujoco-hallway": 6,
}
INTEGRITY_ID = "livingproof-run-integrity"
SCENARIO_ID = "scenario"


def _generator():
    path = FIXTURE / "generate.py"
    spec = importlib.util.spec_from_file_location("history_example_generate", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _catalog() -> dict:
    return json.loads((FIXTURE / "catalog.json").read_text(encoding="utf-8"))


def _runs(catalog: dict) -> list[dict]:
    specs = []
    for trial in catalog["trials"]:
        for run in trial["runs"]:
            specs.append({**run, "trial": trial["name"]})
    return specs


def _index() -> dict:
    return json.loads((FIXTURE / "index.json").read_text(encoding="utf-8"))


def _uuid7_millis(run_id: str) -> int:
    value = uuid.UUID(run_id)
    assert value.version == 7
    return value.int >> 80


def _started_millis(started_at: str) -> int:
    started = datetime.strptime(started_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return int(started.timestamp() * 1000)


def _result(run_dir: Path, evaluator_id: str) -> dict:
    folder = run_dir / "evaluators" / evaluator_id
    (path,) = folder.glob("*.json")
    return json.loads(path.read_text(encoding="utf-8"))


def test_history_example_conforms_and_index_lists_every_run():
    assert_conforms(FIXTURE)
    catalog = _catalog()
    specs = _runs(catalog)
    index = _index()
    listed = [entry["id"] for entry in index["runs"]]
    expected = sorted(spec["id"] for spec in specs)
    assert listed == expected
    assert len(listed) == len(set(listed))
    for entry in index["runs"]:
        manifest = FIXTURE / entry["manifest"]
        assert manifest.is_file()
        assert json.loads(manifest.read_text(encoding="utf-8"))["id"] == entry["id"]


def test_history_example_runs_sort_by_uuidv7_time():
    index = _index()
    rows = []
    for entry in index["runs"]:
        run_id = entry["id"]
        started_at = entry["started_at"]
        uuid_ms = _uuid7_millis(run_id)
        started_ms = _started_millis(started_at)
        assert uuid_ms == started_ms
        rows.append((run_id, started_at, uuid_ms))
    assert rows == sorted(rows, key=lambda row: row[0])
    assert rows == sorted(rows, key=lambda row: row[2])
    assert [row[1] for row in rows] == sorted(row[1] for row in rows)


def test_history_example_groups_runs_by_trial_name():
    index = _index()
    counts: dict[str, int] = {}
    for entry in index["runs"]:
        name = entry["trial"]["name"]
        counts[name] = counts.get(name, 0) + 1
    assert counts == EXPECTED_COUNTS
    catalog_counts: dict[str, int] = {}
    for trial in _catalog()["trials"]:
        catalog_counts[trial["name"]] = len(trial["runs"])
    assert catalog_counts == EXPECTED_COUNTS


def test_history_example_stores_the_catalog_verdicts_and_finding_counts():
    label = _catalog()["label"]
    assert label == "Example data — fictional runs for design"
    readme = (FIXTURE / "README.md").read_text(encoding="utf-8")
    assert label in readme
    for spec in _runs(_catalog()):
        run_dir = RUNS / spec["id"]
        manifest = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        assert manifest["trial"]["name"] == spec["trial"]
        assert manifest["verdict"] == spec["verdict"]
        assert manifest["started_at"] == spec["started_at"]
        assert manifest["provenance"]["commit"] == spec["commit"]
        stored = {evaluator["id"]: evaluator for evaluator in manifest["evaluators"]}
        assert set(stored) == {
            INTEGRITY_ID if item["id"] == "run-integrity" else SCENARIO_ID
            for item in spec["evaluators"]
        }
        for item in spec["evaluators"]:
            stored_id = INTEGRITY_ID if item["id"] == "run-integrity" else SCENARIO_ID
            assert stored[stored_id]["verdict"] == item["verdict"]
            result = _result(run_dir, stored_id)
            assert result["descriptor"]["purpose"].startswith(label)
            assert len(result["descriptor"]["findings"]) == item["findings"]
            if item["id"] == "scenario":
                assert result["scenario"]["verdict"] == item["verdict"]
                assert result["scenario"]["summary"].startswith(label)


def test_each_history_example_run_is_one_trial():
    for run_dir in RUNS.iterdir():
        manifest = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        trial_names = {
            artifact["trial"] for artifact in manifest["artifacts"] if "trial" in artifact
        }
        assert trial_names == {manifest["trial"]["name"]}
        for path in run_dir.rglob("*.json"):
            text = path.read_text(encoding="utf-8")
            assert "trial-01" not in text
            assert '"count"' not in text
            assert "seed" not in text.lower()


def test_generator_reproduces_the_history_example(tmp_path):
    _generator().generate(tmp_path)
    generated = {
        path.relative_to(tmp_path).as_posix(): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    }
    committed = {"index.json": (FIXTURE / "index.json").read_bytes()}
    for path in RUNS.rglob("*"):
        if path.is_file():
            committed[path.relative_to(FIXTURE).as_posix()] = path.read_bytes()
    assert generated.keys() == committed.keys()
    assert generated == committed
