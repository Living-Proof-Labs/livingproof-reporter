# SPDX-License-Identifier: Apache-2.0
"""Rebuild the fictional history example from catalog.json.

Each run starts from the saved G1 hallway run: the same run.json shape, the
same Run Integrity result, the same evidence manifest, and the same observation
file. The generator changes the run id, the times, the trial name, the
verdicts, and the findings. Scenario is added from the system-test evaluator
result shape, because the hallway run has no Scenario result.

Run from the repository root:

    uv run --locked python fixtures/design/history-example/generate.py
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from livingproof_results import RunWriter, rebuild_index

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
CATALOG = HERE / "catalog.json"
HALLWAY_ID = "01a25f2c-0fd3-7286-9922-c10e236e02be"
HALLWAY_RUN = REPO / "fixtures" / "design" / "g1-hallway" / "runs" / HALLWAY_ID
SCENARIO_TEMPLATE = (
    REPO
    / "fixtures"
    / "system-test"
    / "pass"
    / "runs"
    / "01a25d2f-0899-7207-aa77-8918af254044"
    / "evaluators"
    / "mock-evaluator-pass"
    / "livingproof-integration-fixture.json"
)
INTEGRITY = "run-integrity"
SCENARIO = "scenario"
EXAMPLE_PUBLISHER = "Living Proof Labs (example data)"
FINDING_SEVERITY = "Needs attention"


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


def _mentions_trial(fact: dict) -> bool:
    label = str(fact.get("label", ""))
    detail = str(fact.get("detail", ""))
    return "trial" in label.lower() or "trial" in detail.lower()


def _finding_text(label: str, number: int, count: int, reason: str) -> str:
    if count == 1:
        return f"{label}. Fictional finding: {reason}."
    return f"{label}. Fictional finding {number} of {count}: {reason}."


def _findings(label: str, count: int, reason: str | None) -> list[dict]:
    if count < 0:
        raise ValueError(f"Finding count must be >= 0, got {count}.")
    if count == 0:
        return []
    if not reason:
        raise ValueError(f"A finding count of {count} needs a fictional reason.")
    return [
        {
            "text": _finding_text(label, number, count, reason),
            "severity": FINDING_SEVERITY,
        }
        for number in range(1, count + 1)
    ]


def _summary(label: str, verdict: str, reason: str | None) -> str:
    if verdict == "FAIL":
        if not reason:
            raise ValueError("A failing scenario needs a fictional reason.")
        return f"{label}. Fictional failure: {reason}."
    if verdict == "INCONCLUSIVE":
        return f"{label}. This example records an inconclusive verdict."
    if verdict == "PASS":
        return f"{label}. This example records a pass."
    raise ValueError(f"Unknown verdict {verdict!r}.")


def _stamp(result: dict, *, started_at: str, completed_at: str, manifest_sha: str) -> None:
    result["timestamps"] = {"started_at": started_at, "completed_at": completed_at}
    for item in result.get("inputs", []):
        if isinstance(item, dict) and "sha256" in item:
            item["sha256"] = manifest_sha


def adapt_integrity(
    template: dict,
    *,
    label: str,
    verdict: str,
    findings: int,
    reason: str | None,
    started_at: str,
    completed_at: str,
    manifest_sha: str,
) -> dict:
    """Copy the hallway Run Integrity result and apply one example run."""
    result = copy.deepcopy(template)
    result["evaluator"]["publisher"] = EXAMPLE_PUBLISHER
    _stamp(result, started_at=started_at, completed_at=completed_at, manifest_sha=manifest_sha)

    integrity = result["integrity"]
    integrity.pop("trials", None)
    run = integrity["run"]
    run["conclusion"] = verdict
    run["success"] = verdict == "PASS"
    if verdict == "PASS":
        run["percentage"] = 100.0
        run["test_system_status"] = "OK"
    for check in integrity["checks"]:
        check["findings"] = []
        if verdict == "PASS":
            check["success"] = True
            if "percentage" in check:
                stored = check["percentage"]
                check["percentage"] = 100.0 if isinstance(stored, float) else 100

    descriptor = result["descriptor"]
    descriptor["source"] = EXAMPLE_PUBLISHER
    descriptor["purpose"] = f"{label}. {descriptor['purpose']}"
    stored_findings = _findings(label, findings, reason)
    descriptor["findings"] = stored_findings
    facts = [
        fact
        for fact in descriptor.get("facts", [])
        if fact.get("state") != "failed" and not _mentions_trial(fact)
    ]
    if stored_findings:
        facts = [
            {"state": "failed", "label": "Run Integrity", "detail": item["text"]}
            for item in stored_findings
        ] + facts
    elif verdict == "PASS":
        facts.insert(
            0,
            {
                "state": "passed",
                "label": "Run integrity",
                "detail": f"{label}. This example records a pass and stores no findings.",
            },
        )
    elif verdict == "INCONCLUSIVE":
        facts.insert(
            0,
            {
                "state": "not_checked",
                "label": "Run integrity",
                "detail": (
                    f"{label}. This example records an inconclusive verdict and stores no findings."
                ),
            },
        )
    descriptor["facts"] = facts
    return result


def adapt_scenario(
    template: dict,
    *,
    label: str,
    verdict: str,
    findings: int,
    reason: str | None,
    started_at: str,
    completed_at: str,
    manifest_sha: str,
) -> dict:
    """Copy the system-test evaluator result and record one fictional Scenario."""
    result = copy.deepcopy(template)
    evaluator = result["evaluator"]
    evaluator["id"] = SCENARIO
    evaluator["display_name"] = "Scenario"
    evaluator["publisher"] = EXAMPLE_PUBLISHER
    _stamp(result, started_at=started_at, completed_at=completed_at, manifest_sha=manifest_sha)

    summary = _summary(label, verdict, reason)
    stored_findings = _findings(label, findings, reason)
    descriptor = result["descriptor"]
    descriptor["title"] = "Scenario"
    descriptor["purpose"] = f"{label}."
    descriptor["icon_accessible_name"] = "Scenario"
    descriptor["source"] = EXAMPLE_PUBLISHER
    descriptor["findings"] = stored_findings
    if verdict == "PASS" and not stored_findings:
        descriptor["success_copy"] = summary
        facts = [{"state": "passed", "label": "Scenario", "detail": summary}]
    else:
        descriptor.pop("success_copy", None)
        state = "failed" if stored_findings else "not_checked"
        details = [item["text"] for item in stored_findings] or [summary]
        facts = [{"state": state, "label": "Scenario", "detail": detail} for detail in details]
    descriptor["facts"] = facts
    result["scenario"] = {"verdict": verdict, "summary": summary}
    return result


def _catalog_runs(catalog: dict) -> list[dict]:
    runs: list[dict] = []
    for trial in catalog["trials"]:
        name = trial["name"]
        for run in trial["runs"]:
            runs.append({**run, "trial": name})
    return runs


def _write_run(
    folder: Path,
    spec: dict,
    *,
    label: str,
    hallway_run: dict,
    integrity_template: dict,
    scenario_template: dict,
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
        manifest_sha = _write_json(
            tmp / "manifest.json",
            {"format": manifest_template["format"], "id": trial},
        )
        artifacts = []
        evaluators = []
        writer = RunWriter(folder, run_id=spec["id"])
        artifacts.append(writer.add_file(tmp / "manifest.json", "evidence-manifest", trial=trial))
        artifacts.append(writer.add_file(observation, "observation", trial=trial))
        for evaluator in spec["evaluators"]:
            kind = evaluator["id"]
            verdict = evaluator["verdict"]
            findings = evaluator["findings"]
            reason = spec.get("reason")
            if kind == INTEGRITY:
                payload = adapt_integrity(
                    integrity_template,
                    label=label,
                    verdict=verdict,
                    findings=findings,
                    reason=reason,
                    started_at=started_at,
                    completed_at=completed_at,
                    manifest_sha=manifest_sha,
                )
                stored_id = payload["evaluator"]["id"]
                result_format = payload["format"]
                grading = "none"
            elif kind == SCENARIO:
                payload = adapt_scenario(
                    scenario_template,
                    label=label,
                    verdict=verdict,
                    findings=findings,
                    reason=reason,
                    started_at=started_at,
                    completed_at=completed_at,
                    manifest_sha=manifest_sha,
                )
                stored_id = payload["evaluator"]["id"]
                result_format = payload["format"]
                grading = "none"
            else:
                raise ValueError(f"Unknown example evaluator {kind!r}.")
            path = tmp / f"{stored_id}.json"
            _write_json(path, payload)
            artifact = writer.add_file(
                path,
                "evaluator-result",
                evaluator=stored_id,
                trial=trial,
            )
            artifacts.append(artifact)
            evaluators.append(
                writer.add_evaluator(
                    stored_id,
                    version=payload["evaluator"]["version"],
                    verdict=verdict,
                    artifacts=[artifact],
                    grading=grading,
                    result_format=result_format,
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
    integrity_name = hallway_run["evaluators"][0]["artifacts"][0]
    integrity_template = _load(HALLWAY_RUN / integrity_name)
    scenario_template = _load(SCENARIO_TEMPLATE)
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
            integrity_template=integrity_template,
            scenario_template=scenario_template,
            manifest_template=manifest_template,
            observation=observation,
        )
    rebuild_index(dest)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dest",
        nargs="?",
        type=Path,
        default=HERE,
        help="Results folder to write. Defaults to this fixture directory.",
    )
    args = parser.parse_args(argv)
    generate(args.dest)


if __name__ == "__main__":
    main()
