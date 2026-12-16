# SPDX-License-Identifier: Apache-2.0
"""Generate the fictional design fixture for the "What this run does" card.

Every run here is made-up example data marked as such, covering:
- a run storing both x-scenario-description and x-world alongside run.json refs;
- a run storing only x-world alongside run.json scenario and world refs;
- a run with no stored description and no scenario ref (so no empty card).

Run from the repository root:

    uv run --locked python fixtures/design/scenario-description/generate.py
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from livingproof_results import RunWriter, assert_conforms, derived_index

HERE = Path(__file__).resolve().parent
PROVENANCE = {
    "verifier_version": "11.4.0",
    "config_ref": "verifier.json",
    "config_sha256": "8ffb632d466022b02f50907935014b277584024a10b437d5ddbe66169208dde8",
    "commit": None,
    "completed_at": "2026-12-12T10:00:20Z",
    "ci_run_url": None,
}
PATH_ICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
    '<path d="M4 18c4-1 3-6 8-6s4-5 8-6" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '<circle cx="4" cy="18" r="1.5" fill="currentColor"/></svg>'
)


def _write_json(path: Path, payload: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _evaluator_result(
    trial_name: str,
    manifest_sha: str,
    started_at: str,
    completed_at: str,
    verdict: str,
) -> dict:
    passed = verdict == "PASS"
    return {
        "format": "livingproof-evaluator-result/2.0.0",
        "evaluator": {
            "id": "example-path-check",
            "version": "0.3.0",
            "execution": "deterministic",
            "display_name": "Example Path Check",
            "publisher": "Living Proof Labs (example data)",
            "icon": PATH_ICON,
        },
        "inputs": [
            {
                "role": "evidence-manifest",
                "uri": "manifest.json",
                "sha256": manifest_sha,
            }
        ],
        "timestamps": {
            "started_at": started_at,
            "completed_at": completed_at,
        },
        "descriptor": {
            "title": "Example Path Check",
            "purpose": (
                "Example data — fictional runs for design. Looks at where the "
                "robot walked in the trial."
            ),
            "version": "0.3.0",
            "kind": "Example check",
            "source": "Living Proof Labs (example data)",
            "tier": "verdict",
            "icon": PATH_ICON,
            "icon_accessible_name": "Example Path Check",
            "success_copy": (
                f"Example data — fictional runs for design. Recorded result for {trial_name}."
            ),
            "findings": []
            if passed
            else [
                {
                    "severity": "error",
                    "text": (
                        "Example data — fictional runs for design. Crossed the "
                        "fictional lane line before the turnaround point."
                    ),
                }
            ],
            "facts": [
                {
                    "state": "passed" if passed else "failed",
                    "label": "Stays inside the lane",
                    "detail": (
                        "Example data — fictional runs for design. "
                        + ("Stayed inside the lane." if passed else "Crossed at 2.1 m.")
                    ),
                }
            ],
        },
    }


def _build_run(
    runs_dir: Path,
    run_id: str,
    trial_name: str,
    verdict: str,
    started_at: str,
    completed_at: str,
    stage: Path,
    *,
    scenario_doc: dict | None = None,
    world_doc: dict | None = None,
    scenario_ref_id: str | None = None,
    scenario_ref_version: str | None = None,
    world_ref_id: str | None = None,
    world_ref_version: str | None = None,
) -> None:
    writer = RunWriter(runs_dir / run_id, run_id=run_id)

    manifest_src = stage / f"{run_id}-manifest.json"
    manifest_sha = _write_json(
        manifest_src,
        {
            "format": "example-evidence/0",
            "id": trial_name,
            "note": "Example data — fictional runs for design",
        },
    )
    writer.add_file(
        manifest_src,
        "evidence-manifest",
        title="Evidence manifest",
        description=(
            "Example data — fictional runs for design. A made-up record of the "
            "trial's evidence, as JSON."
        ),
        dest="evidence-manifest/manifest.json",
    )

    result_src = stage / f"{run_id}-result.json"
    _write_json(
        result_src,
        _evaluator_result(trial_name, manifest_sha, started_at, completed_at, verdict),
    )
    writer.add_file(
        result_src,
        "evaluator-result",
        title="Example Path Check result",
        description=(
            "Example data — fictional runs for design. The verdict and findings "
            "from Example Path Check, as JSON."
        ),
        producer="example-path-check",
        dest="evaluators/example-path-check/result.json",
    )

    scenario_meta = None
    if scenario_doc is not None:
        desc_src = stage / f"{run_id}-description.json"
        desc_sha = _write_json(desc_src, scenario_doc)
        writer.add_file(
            desc_src,
            "x-scenario-description",
            title="Scenario description",
            description=(
                "Example data — fictional runs for design. Stored scenario title, "
                "description, criteria, and world text."
            ),
            dest="scenario/description.json",
        )
        if scenario_ref_id is not None and scenario_ref_version is not None:
            scenario_meta = {
                "id": scenario_ref_id,
                "version": scenario_ref_version,
                "sha256": desc_sha,
            }
    elif scenario_ref_id is not None and scenario_ref_version is not None:
        scenario_meta = {
            "id": scenario_ref_id,
            "version": scenario_ref_version,
            "sha256": hashlib.sha256(
                f"{scenario_ref_id}@{scenario_ref_version}".encode()
            ).hexdigest(),
        }

    world_meta = None
    if world_doc is not None:
        world_src = stage / f"{run_id}-world.json"
        world_sha = _write_json(world_src, world_doc)
        writer.add_file(
            world_src,
            "x-world",
            title="World document",
            description=(
                "Example data — fictional runs for design. Stored world title and description."
            ),
            dest="world/world.json",
        )
        if world_ref_id is not None and world_ref_version is not None:
            world_meta = {
                "id": world_ref_id,
                "version": world_ref_version,
                "sha256": world_sha,
            }

    writer.add_evaluator(
        "example-path-check",
        title="Example Path Check",
        version="0.3.0",
        grading="none",
        verdict=verdict,
        result_format="livingproof-evaluator-result/2.0.0",
    )

    provenance = dict(PROVENANCE)
    provenance["completed_at"] = completed_at
    writer.finish(
        trial={"name": trial_name},
        verdict=verdict,
        started_at=started_at,
        provenance=provenance,
        scenario=scenario_meta,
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

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)

        hallway_world = {
            "id": "example-hallway-world",
            "content_version": "0.2.0",
            "title": "Fictional straight corridor (10 m by 2.4 m)",
            "description": (
                "Example data — fictional runs for design. A level indoor corridor "
                "10 m long with flat walls 2.4 m apart and clear sight lines."
            ),
        }

        _build_run(
            runs_dir,
            "01a27b00-0000-7000-8000-000000000001",
            "example-hallway-described",
            "PASS",
            "2026-12-12T10:00:00Z",
            "2026-12-12T10:00:20Z",
            stage,
            scenario_doc={
                "schema": "livingproof-scenario-description/0.1",
                "scenario": {
                    "id": "example-hallway-pass",
                    "revision": "0.2.0",
                },
                "mission": {
                    "title": "Walk along a fictional corridor",
                    "description": (
                        "Example data — fictional runs for design. Walk smoothly "
                        "from a settled start down an obstacle-free corridor to "
                        "the turnaround zone and stop inside the marker."
                    ),
                    "success_criteria": [
                        {
                            "evaluator": "example-path-check",
                            "text": (
                                "The robot reaches the turnaround zone within the "
                                "corridor without touching either wall."
                            ),
                        },
                        {
                            "evaluator": "example-health",
                            "text": (
                                "No health telemetry check reports a critical "
                                "fault during the trial."
                            ),
                        },
                    ],
                },
                "world": hallway_world,
            },
            world_doc=hallway_world,
            scenario_ref_id="example-hallway-pass",
            scenario_ref_version="0.2.0",
            world_ref_id="example-hallway-world",
            world_ref_version="0.2.0",
        )

        _build_run(
            runs_dir,
            "01a27b00-0000-7000-8000-000000000002",
            "example-hallway-world-only",
            "PASS",
            "2026-12-12T09:00:00Z",
            "2026-12-12T09:00:18Z",
            stage,
            world_doc={
                "id": "example-courtyard-world",
                "content_version": "0.1.0",
                "title": "Fictional open courtyard (12 m by 12 m)",
                "description": (
                    "Example data — fictional runs for design. Square level "
                    "outdoor pad bounded by low curbs with no interior obstacles."
                ),
            },
            scenario_ref_id="example-hallway-world-only",
            scenario_ref_version="0.1.0",
            world_ref_id="example-courtyard-world",
            world_ref_version="0.1.0",
        )

        _build_run(
            runs_dir,
            "01a27b00-0000-7000-8000-000000000003",
            "example-hallway-undescribed",
            "FAIL",
            "2026-12-12T08:00:00Z",
            "2026-12-12T08:00:14Z",
            stage,
        )

    index = derived_index(output)
    index["generated_at"] = "2026-12-12T10:01:00Z"
    _write_json(index_file, index)
    assert_conforms(output)


if __name__ == "__main__":
    build_fixture()
