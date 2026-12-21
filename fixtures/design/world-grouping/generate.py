# SPDX-License-Identifier: Apache-2.0
"""Build the multi-world history design fixture under fixtures/design/world-grouping/.

Demonstrates world-grouped Scenarios in Run history and the grouped printable
index using fictional evaluators only:
- 2 named worlds (Corner hallway, Open hallway) with stored world/world.json
  titles, plus 1 scenario with no world recorded (placed last).
- 7 scenarios (> 5 flat-list threshold) and 13 runs, including PASS, FAIL, and
  INCONCLUSIVE latest-run verdicts so the non-PASS/FAIL roll-up pill is shown.

Regenerate with:
    uv run --locked python fixtures/design/world-grouping/generate.py
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from livingproof_results import RunWriter, assert_conforms, derived_index

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "fixtures" / "design" / "history-example"))
import example_evaluators as ex

LABEL = "Example data — fictional runs for design"

PROVENANCE = {
    "verifier_version": "0.0.0-example",
    "config_ref": "verifier.json",
    "config_sha256": "0" * 64,
    "commit": None,
    "completed_at": "2026-12-19T11:00:11Z",
    "ci_run_url": None,
}

WORLDS: dict[str, dict[str, Any]] = {
    "hallway-corner": {
        "id": "hallway-corner",
        "content_version": "0.2.0",
        "title": "Corner hallway",
        "description": (
            f"{LABEL}. L-shaped indoor corridor with a 90-degree turn and "
            "a marker post near the apex."
        ),
    },
    "hallway-open": {
        "id": "hallway-open",
        "content_version": "0.2.0",
        "title": "Open hallway",
        "description": (
            f"{LABEL}. Straight level corridor with clear sightlines and "
            "turnaround markers at both ends."
        ),
    },
}

# (trial_name, verdict, started_at, duration_s, world_id, evaluator_id, reason)
RUN_SPECS: list[tuple[str, str, str, int, str | None, str, str | None]] = [
    # Corner hallway — 3 scenarios (1 passed, 2 failed)
    (
        "example-corner-walk-fast",
        "FAIL",
        "2026-12-18T09:10:00Z",
        24,
        "hallway-corner",
        ex.PATH_ID,
        "drifted out of lane",
    ),
    (
        "example-corner-turn-return",
        "FAIL",
        "2026-12-18T09:40:00Z",
        29,
        "hallway-corner",
        ex.CLEARANCE_ID,
        "fell at turnaround",
    ),
    (
        "example-corner-steady-pace",
        "PASS",
        "2026-12-18T11:05:00Z",
        21,
        "hallway-corner",
        ex.PATH_ID,
        None,
    ),
    (
        "example-corner-walk-fast",
        "FAIL",
        "2026-12-19T08:15:00Z",
        26,
        "hallway-corner",
        ex.PATH_ID,
        "drifted out of lane",
    ),
    (
        "example-corner-turn-return",
        "FAIL",
        "2026-12-19T08:45:00Z",
        31,
        "hallway-corner",
        ex.CLEARANCE_ID,
        "fell at turnaround",
    ),
    # Open hallway — 3 scenarios (1 passed, 1 failed, 1 inconclusive)
    (
        "example-open-out-and-back-10",
        "FAIL",
        "2026-12-18T10:15:00Z",
        19,
        "hallway-open",
        ex.TIMING_ID,
        "exceeded time limit",
    ),
    (
        "example-open-out-and-back-20",
        "PASS",
        "2026-12-18T10:45:00Z",
        22,
        "hallway-open",
        ex.PATH_ID,
        None,
    ),
    (
        "example-open-sensor-dropout",
        "PASS",
        "2026-12-18T11:30:00Z",
        18,
        "hallway-open",
        ex.CLEARANCE_ID,
        None,
    ),
    (
        "example-open-out-and-back-10",
        "PASS",
        "2026-12-19T09:20:00Z",
        17,
        "hallway-open",
        ex.TIMING_ID,
        None,
    ),
    (
        "example-open-out-and-back-20",
        "FAIL",
        "2026-12-19T09:50:00Z",
        28,
        "hallway-open",
        ex.TIMING_ID,
        "exceeded time limit",
    ),
    (
        "example-open-sensor-dropout",
        "INCONCLUSIVE",
        "2026-12-19T10:25:00Z",
        9,
        "hallway-open",
        ex.CLEARANCE_ID,
        None,
    ),
    # No world recorded — 1 scenario (1 passed, 0 failed)
    (
        "example-bench-smoke-check",
        "PASS",
        "2026-12-18T12:00:00Z",
        12,
        None,
        ex.PATH_ID,
        None,
    ),
    (
        "example-bench-smoke-check",
        "PASS",
        "2026-12-19T11:00:00Z",
        11,
        None,
        ex.PATH_ID,
        None,
    ),
]


def _write_json(path: Path, data: Any) -> str:
    raw = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _uuid7_for(started_at: str, seq: int) -> str:
    dt = datetime.strptime(started_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    millis = int(dt.timestamp() * 1000)
    value = (millis << 80) | (7 << 76) | (0x8 << 60) | seq
    return str(uuid.UUID(int=value))


def _completed_at(started_at: str, duration_s: int) -> str:
    dt = datetime.strptime(started_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    done = datetime.fromtimestamp(dt.timestamp() + duration_s, tz=UTC)
    return done.strftime("%Y-%m-%dT%H:%M:%SZ")


def _build_run(
    runs_dir: Path,
    run_id: str,
    trial_name: str,
    verdict: str,
    started_at: str,
    duration_s: int,
    world_id: str | None,
    evaluator_id: str,
    reason: str | None,
    stage: Path,
) -> None:
    completed_at = _completed_at(started_at, duration_s)
    writer = RunWriter(runs_dir / run_id, run_id=run_id)

    manifest_src = stage / f"{run_id}-manifest.json"
    manifest_sha = _write_json(
        manifest_src,
        {
            "format": "example-evidence/0",
            "id": trial_name,
            "note": LABEL,
        },
    )
    writer.add_file(
        manifest_src,
        "evidence-manifest",
        title="Evidence manifest",
        description=f"{LABEL}. A made-up record of the trial's evidence, as JSON.",
        dest="evidence-manifest/manifest.json",
    )

    spec = ex.EVALUATORS[evaluator_id]
    findings = 1 if verdict == "FAIL" else 0
    result_doc = ex.build_result(
        evaluator_id,
        label=LABEL,
        verdict=verdict,
        findings=findings,
        reason=reason,
        started_at=started_at,
        completed_at=completed_at,
        manifest_sha=manifest_sha,
    )
    result_src = stage / f"{run_id}-result.json"
    _write_json(result_src, result_doc)
    writer.add_file(
        result_src,
        "evaluator-result",
        title=f"{spec['title']} result",
        description=(f"{LABEL}. The verdict and findings from {spec['title']}, as JSON."),
        producer=evaluator_id,
        dest=f"evaluators/{evaluator_id}/result.json",
    )

    world_meta = None
    if world_id is not None:
        world_doc = WORLDS[world_id]
        world_src = stage / f"{run_id}-world.json"
        world_sha = _write_json(world_src, world_doc)
        writer.add_file(
            world_src,
            "x-world",
            title="World document",
            description=f"{LABEL}. Stored world title and description.",
            dest="world/world.json",
        )
        world_meta = {
            "id": world_id,
            "version": world_doc["content_version"],
            "sha256": world_sha,
        }

    writer.add_evaluator(
        evaluator_id,
        title=spec["title"],
        version=spec["version"],
        grading="none",
        verdict=verdict,
        result_format=ex.RESULT_FORMAT,
    )

    provenance = dict(PROVENANCE)
    provenance["completed_at"] = completed_at
    writer.finish(
        trial={"name": trial_name},
        verdict=verdict,
        started_at=started_at,
        provenance=provenance,
        world=world_meta,
    )


def build_fixture(output: Path = HERE) -> None:
    runs_dir = output / "runs"
    if runs_dir.exists():
        shutil.rmtree(runs_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)
    index_file = output / "index.json"
    if index_file.exists():
        index_file.unlink()

    ordered = sorted(RUN_SPECS, key=lambda item: item[2])
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        for seq, (
            trial_name,
            verdict,
            started_at,
            duration_s,
            world_id,
            evaluator_id,
            reason,
        ) in enumerate(ordered, start=1):
            run_id = _uuid7_for(started_at, seq)
            _build_run(
                runs_dir,
                run_id,
                trial_name,
                verdict,
                started_at,
                duration_s,
                world_id,
                evaluator_id,
                reason,
                stage,
            )

    index = derived_index(output)
    index["generated_at"] = "2026-12-19T11:05:00Z"
    _write_json(index_file, index)
    assert_conforms(output)


if __name__ == "__main__":
    build_fixture()
