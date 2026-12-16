# SPDX-License-Identifier: Apache-2.0
"""Rebuild the fictional history example from catalog.json.

Each run starts from the saved G1 hallway run: the same run.json shape, the
same evidence manifest, and the same observation file. The generator changes
the run id, the times, the trial name, the verdicts, and the evaluator results.
The evaluators are three made-up ones from example_evaluators.py. None of them
is a real evaluator.

With --g1-hallway it also rewrites the evaluator result of the saved hallway
run in place. Everything else in that folder stays as saved.

Run from the repository root:

    uv run --locked python fixtures/design/history-example/generate.py
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from livingproof_results import RunWriter, derived_index

sys.path.insert(0, str(Path(__file__).resolve().parent))
from example_evaluators import CLEARANCE_ID, build_result

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
CATALOG = HERE / "catalog.json"
SCREENCAST = HERE / "screencast.webm"
HALLWAY_ID = "01a25f2c-0fd3-7286-9922-c10e236e02be"
HALLWAY_RUN = REPO / "fixtures" / "design" / "g1-hallway" / "runs" / HALLWAY_ID


def _load(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError(f"{path} must contain a JSON object.")
    return payload


def _write_json(path: Path, payload: dict) -> str:
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode()).hexdigest()


def _completed_at(started_at: str, duration_s: int) -> str:
    started = datetime.strptime(started_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    completed = started + timedelta(seconds=duration_s)
    return completed.strftime("%Y-%m-%dT%H:%M:%SZ")


def _catalog_runs(catalog: dict) -> list[dict]:
    runs: list[dict] = []
    for trial in catalog["trials"]:
        name = trial["name"]
        for run in trial["runs"]:
            runs.append({**run, "trial": name})
    return runs


# The fictional trial outcome each stored reason maps to. A run with no reason
# reached its goal. Made up for the example, like everything else here.
OUTCOMES = {
    None: "goal_reached",
    "drifted out of lane": "left_lane",
    "exceeded time limit": "time_limit",
    "fell at turnaround": "fell",
}


def _trial_file(path: Path, trial: str, label: str) -> str:
    """A small fictional trial definition, so the run stores a trial record."""
    return _write_json(
        path,
        {
            "format": "example-trial/0",
            "name": trial,
            "note": f"{label}. A made-up trial definition. Nothing here was run.",
        },
    )


def _write_run(
    folder: Path,
    spec: dict,
    *,
    label: str,
    hallway_run: dict,
    manifest_template: dict,
    observation: Path,
) -> None:
    trial = spec["trial"]
    started_at = spec["started_at"]
    completed_at = _completed_at(started_at, spec["duration_s"])
    provenance = copy.deepcopy(hallway_run["provenance"])
    provenance["completed_at"] = completed_at
    provenance["commit"] = spec["commit"]

    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        trial_path = "trial.json"
        trial_sha = _trial_file(tmp / "trial.json", trial, label)
        outcome = OUTCOMES[spec.get("reason")] if spec["verdict"] != "INCONCLUSIVE" else "stopped"
        manifest_sha = _write_json(
            tmp / "manifest.json",
            {
                "format": manifest_template["format"],
                "id": trial,
                "trial": {
                    "name": trial,
                    "path": trial_path,
                    "outcome": outcome,
                    "sha256": trial_sha,
                },
            },
        )
        artifacts = []
        evaluators = []
        writer = RunWriter(folder, run_id=spec["id"])
        artifacts.append(
            writer.add_file(
                tmp / "manifest.json",
                "evidence-manifest",
                title="Evidence manifest",
                description=f"{label}. A made-up record of the trial's evidence, as JSON.",
            )
        )
        artifacts.append(
            writer.add_file(
                tmp / "trial.json",
                "file",
                title="Trial definition",
                description=f"{label}. A made-up trial definition, as JSON.",
                dest=trial_path,
            )
        )
        artifacts.append(
            writer.add_file(
                observation,
                "observation",
                title="Trial observations",
                description="Robot state recorded during the trial, as an MCAP file.",
            )
        )
        if spec.get("video"):
            # A two-second test pattern stands in for the simulator's video.
            artifacts.append(
                writer.add_file(
                    SCREENCAST,
                    "video",
                    title="Trial video",
                    description=(
                        f"{label}. A made-up two-second test pattern standing in for "
                        "the simulator's video of the trial, as a WebM file."
                    ),
                    dest=f"video/{trial}.webm",
                )
            )
        for evaluator in spec["evaluators"]:
            stored_id = evaluator["id"]
            verdict = evaluator["verdict"]
            payload = build_result(
                stored_id,
                label=label,
                verdict=verdict,
                findings=evaluator["findings"],
                reason=spec.get("reason") if evaluator["findings"] else None,
                started_at=started_at,
                completed_at=completed_at,
                manifest_sha=manifest_sha,
            )
            path = tmp / f"{stored_id}.json"
            _write_json(path, payload)
            title = payload["descriptor"]["title"]
            artifact = writer.add_file(
                path,
                "evaluator-result",
                title=f"{title} result",
                description=f"{label}. The verdict and findings from {title}, as JSON.",
                producer=stored_id,
            )
            artifacts.append(artifact)
            evaluators.append(
                writer.add_evaluator(
                    stored_id,
                    title=title,
                    version=payload["evaluator"]["version"],
                    verdict=verdict,
                    grading="none",
                    result_format=payload["format"],
                )
            )
        writer.finish(
            trial=trial,
            verdict=spec["verdict"],
            started_at=started_at,
            provenance=provenance,
        )
    if not evaluators or not artifacts:
        raise RuntimeError(f"Run {spec['id']} stored no evaluators.")


def generate(dest: Path) -> None:
    """Write runs/ and a derived index.json under dest."""
    dest = Path(dest)
    catalog = _load(CATALOG)
    label = catalog["label"]
    hallway_run = _load(HALLWAY_RUN / "run.json")
    manifest_name = next(
        artifact["path"]
        for artifact in hallway_run["artifacts"]
        if artifact["role"] == "evidence-manifest"
    )
    observation_name = next(
        artifact["path"]
        for artifact in hallway_run["artifacts"]
        if artifact["role"] == "observation"
    )
    manifest_template = _load(HALLWAY_RUN / manifest_name)
    observation = HALLWAY_RUN / observation_name

    dest.mkdir(parents=True, exist_ok=True)
    runs_dir = dest / "runs"
    if runs_dir.exists():
        shutil.rmtree(runs_dir)
    runs_dir.mkdir()
    for spec in _catalog_runs(catalog):
        _write_run(
            runs_dir / spec["id"],
            spec,
            label=label,
            hallway_run=hallway_run,
            manifest_template=manifest_template,
            observation=observation,
        )
    # The runs list alone: a descriptor's generated_at would change on every run.
    (dest / "index.json").write_text(
        json.dumps(derived_index(dest), indent=2) + "\n", encoding="utf-8"
    )


def convert_hallway(run_dir: Path = HALLWAY_RUN) -> None:
    """Swap the saved hallway run's evaluator result for a fictional one, in place.

    The manifest, observation, provenance, and run id stay as saved. Only the
    evaluator result and the run.json entries that list it change.
    """
    label = _load(CATALOG)["label"]
    run_path = run_dir / "run.json"
    run = _load(run_path)
    manifest = next(a for a in run["artifacts"] if a["role"] == "evidence-manifest")
    evaluator_id = CLEARANCE_ID
    result_rel = f"evaluators/{evaluator_id}/result.json"
    old = [a for a in run["artifacts"] if a["role"] == "evaluator-result"]
    for artifact in old:
        shutil.rmtree((run_dir / artifact["path"]).parent, ignore_errors=True)
    payload = build_result(
        evaluator_id,
        label=label,
        verdict=run["verdict"],
        findings=0,
        reason=None,
        started_at=run["started_at"],
        completed_at=run["provenance"]["completed_at"],
        manifest_sha=manifest["sha256"],
    )
    target = run_dir / result_rel
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = _write_json(target, payload)
    title = payload["descriptor"]["title"]
    artifact = {
        "path": result_rel,
        "sha256": digest,
        "media_type": "application/json",
        "size_bytes": target.stat().st_size,
        "title": f"{title} result",
        "description": f"The verdict and findings from {title}, as JSON.",
        "role": "evaluator-result",
        "producer": evaluator_id,
    }
    run["artifacts"] = [a for a in run["artifacts"] if a["role"] != "evaluator-result"] + [artifact]
    run["evaluators"] = [
        {
            "id": evaluator_id,
            "title": title,
            "version": payload["evaluator"]["version"],
            "grading": "none",
            "verdict": run["verdict"],
            "result_format": payload["format"],
        }
    ]
    _write_json(run_path, run)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dest",
        nargs="?",
        type=Path,
        default=HERE,
        help="Results folder to write. Defaults to this fixture directory.",
    )
    parser.add_argument(
        "--g1-hallway",
        action="store_true",
        help="Rewrite the evaluator result of the saved G1 hallway run in place, then stop.",
    )
    args = parser.parse_args(argv)
    if args.g1_hallway:
        convert_hallway()
        return
    generate(args.dest)


if __name__ == "__main__":
    main()
