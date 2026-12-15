# SPDX-License-Identifier: Apache-2.0
"""Rebuild the evaluator-views example: six made-up runs for evaluator views.

Example data. Every run stores a result from Example Lantern Check, the
made-up reference evaluator in examples/example-lantern-check, whose report
view the reporter loads in a sandboxed frame. Three runs keep the pass, fail
and advisory variants. Two are shaped differently: a timeline that the view
replays with a slider, and a result that reports through images and a short
clip stored as evaluator output files. Each run also stores Example Path
Check, which ships no view, so the generic display shows beside the view.
Two advisory runs include the AI Agent review panel for text and rich review.

Run from the repository root:

    uv run --locked python fixtures/design/evaluator-views/generate.py
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

from livingproof_results import RunWriter, rebuild_index

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "fixtures" / "design" / "history-example"))
from example_evaluators import PATH_ID, build_result

LABEL = "Example data \u2014 fictional runs for design"
LANTERN = "example-lantern-check"
AI_AGENT = "ai-agent"
REVIEW_GUIDE = "review-instructions-v2.md"
EXAMPLE_MEDIA = {
    "example-g1-hallway.mcap": "x-borrowed-robot-observations",
    "example-g1-hallway.mp4": "x-borrowed-screencast",
}
EXAMPLE_MEDIA_SOURCE = (
    "https://docs.livingprooflabs.com/verification-reports-action/reports/"
    "g1/unitree-g1/stock-mujoco-hallway/runs/47691149652/"
)
EXAMPLE_MEDIA_NOTE = (
    "Borrowed from a different G1 hallway run to practice reading media. "
    "Neither file is evidence for this fixture or affects its verdict."
)
OUTPUT = f"evaluators/{LANTERN}/output"
HALLWAY_RUN = (
    REPO / "fixtures" / "design" / "g1-hallway" / "runs" / "01a25f2c-0fd3-7286-9922-c10e236e02be"
)
ICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
    '<path d="M9 3h6M10 3v3m4-3v3M7 9a5 5 0 0 1 10 0v6a5 5 0 0 1-10 0z" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>'
)

LAMPS = ["North lamp", "East lamp", "South lamp", "West lamp", "Tower lamp"]

RUNS = [
    {
        "id": "01a26a00-0000-7000-8000-000000000001",
        "trial": "example-lantern-pass",
        "verdict": "PASS",
        "started_at": "2026-12-11T01:00:00Z",
        "payload": {
            "kind": "lamps",
            "note": "All five made-up lamps were lit in this example.",
            "lamps": [{"label": name, "state": "lit"} for name in LAMPS],
        },
        "findings": [],
    },
    {
        "id": "01a26a00-0000-7000-8000-000000000002",
        "trial": "example-lantern-fail",
        "verdict": "FAIL",
        "started_at": "2026-12-11T02:00:00Z",
        "payload": {
            "kind": "lamps",
            "note": "Two made-up lamps were out in this example.",
            "lamps": [
                {"label": name, "state": "out" if name in ("East lamp", "Tower lamp") else "lit"}
                for name in LAMPS
            ],
        },
        "findings": [
            "Example data. The East lamp was out.",
            "Example data. The Tower lamp was out.",
        ],
    },
    {
        "id": "01a26a00-0000-7000-8000-000000000006",
        "trial": "example-mcp-evaluator",
        "ai_agent": True,
        "verdict": "INCONCLUSIVE",
        "tier": "observation",
        "started_at": "2026-12-11T03:00:00Z",
        "payload": {
            "kind": "lamps",
            "note": "An advisory example: the made-up lamps could not be seen.",
            "lamps": [{"label": name, "state": "unknown"} for name in LAMPS],
        },
        "findings": [],
    },
    {
        "id": "01a26a00-0000-7000-8000-000000000004",
        "trial": "example-lantern-replay",
        "verdict": "PASS",
        "started_at": "2026-12-11T04:00:00Z",
        "payload": {
            "kind": "timeline",
            "note": "A made-up walk past the lamps, replayed from stored events.",
            "events_file": f"{OUTPUT}/events.json",
        },
        "outputs": {"events.json": "events"},
        "findings": [],
    },
    {
        "id": "01a26a00-0000-7000-8000-000000000005",
        "trial": "example-lantern-media",
        "verdict": "PASS",
        "started_at": "2026-12-11T05:00:00Z",
        "payload": {
            "kind": "media",
            "note": "This example reports through three made-up frames and a short made-up clip.",
            "frames": [
                {"path": f"{OUTPUT}/frame-{n}.png", "caption": f"Made-up frame {n} of 3"}
                for n in (1, 2, 3)
            ],
            "clip": {"path": f"{OUTPUT}/clip.webm", "caption": "Made-up 3 s clip"},
        },
        "outputs": {
            "frame-1.png": "media",
            "frame-2.png": "media",
            "frame-3.png": "media",
            "clip.webm": "media",
        },
        "findings": [],
    },
]

# A fresh fixture keeps the original submission's run and guide intact.
RUNS.append(
    copy.deepcopy(
        next(spec for spec in RUNS if spec["id"] == "01a26a00-0000-7000-8000-000000000006")
    )
    | {
        "id": "01a26a00-0000-7000-8000-000000000007",
        "trial": "example-mcp-evaluator-rich-review",
        "started_at": "2026-12-11T06:00:00Z",
        "review_guide": "review-instructions-v3.md",
    }
)

EVENTS = [
    (0.0, "Start at the gate", 8, 40),
    (2.5, "Pass the North lamp", 22, 30),
    (5.0, "Turn at the East lamp", 40, 18),
    (7.5, "Cross the courtyard", 55, 24),
    (10.0, "Pass the South lamp", 70, 34),
    (12.5, "Reach the Tower lamp", 84, 20),
    (15.0, "Stop at the made-up finish", 92, 12),
]


def _write_json(path: Path, payload: dict) -> str:
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode()).hexdigest()


def _completed(started_at: str) -> str:
    return started_at.replace(":00:00Z", ":00:16Z")


def _lantern_result(spec: dict, manifest_sha: str, completed_at: str) -> dict:
    verdict = spec["verdict"]
    descriptor = {
        "title": "Example Lantern Check",
        "purpose": f"{LABEL}. A made-up evaluator that ships its own report view. It checks nothing.",
        "version": "0.1.0",
        "kind": "Example check",
        "source": "Living Proof Labs (example data)",
        "tier": spec.get("tier", "verdict"),
        "icon": ICON,
        "icon_accessible_name": "Example Lantern Check",
        "findings": [{"text": text, "severity": "Needs attention"} for text in spec["findings"]],
    }
    if verdict == "PASS":
        descriptor["success_copy"] = f"{LABEL}. {spec['payload']['note']}"
    else:
        descriptor["details_copy"] = f"{LABEL}. {spec['payload']['note']}"
    return {
        "format": "livingproof-evaluator-result/2.0.0",
        "evaluator": {
            "id": LANTERN,
            "version": "0.1.0",
            "execution": "deterministic",
            "display_name": "Example Lantern Check",
            "publisher": "Living Proof Labs (example data)",
            "icon": ICON,
        },
        "inputs": [{"role": "evidence-manifest", "uri": "manifest.json", "sha256": manifest_sha}],
        "timestamps": {"started_at": spec["started_at"], "completed_at": completed_at},
        "descriptor": descriptor,
        "payload": spec["payload"],
    }


def _ai_agent_result(spec: dict, completed_at: str) -> dict:
    return {
        "format": "livingproof-evaluator-result/2.0.0",
        "evaluator": {
            "id": AI_AGENT,
            "version": "0.1.0",
            "execution": "deterministic",
            "display_name": "AI Agent",
            "publisher": "Living Proof Labs (example data)",
        },
        "inputs": [],
        "timestamps": {"started_at": spec["started_at"], "completed_at": completed_at},
        "descriptor": {
            "title": "AI Agent",
            "purpose": "Review this run with an AI assistant.",
            "version": "0.1.0",
            "kind": "Human review",
            "source": "Living Proof Labs (example data)",
            "tier": "observation",
            "findings": [],
            "details_copy": "No evaluation has been submitted.",
        },
    }


def _write_run(folder: Path, spec: dict, provenance: dict) -> None:
    trial = spec["trial"]
    completed_at = _completed(spec["started_at"])
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        manifest = {"format": "example-evidence/0", "id": trial, "note": LABEL}
        if spec.get("ai_agent"):
            manifest["borrowed_media"] = {
                "source": EXAMPLE_MEDIA_SOURCE,
                "note": EXAMPLE_MEDIA_NOTE,
                "files": [f"examples/{name}" for name in EXAMPLE_MEDIA],
            }
        manifest_sha = _write_json(tmp / "manifest.json", manifest)
        writer = RunWriter(folder, run_id=spec["id"])
        writer.add_file(
            tmp / "manifest.json",
            "evidence-manifest",
            title="Evidence manifest",
            description=f"{LABEL}. A made-up record of the trial's evidence, as JSON.",
        )
        if spec.get("ai_agent"):
            for name, role in EXAMPLE_MEDIA.items():
                writer.add_file(
                    HERE / "media" / name,
                    role,
                    title=Path(name).stem.replace("-", " ").capitalize(),
                    description=f"{LABEL}. Borrowed example media for the AI Agent review.",
                    dest=f"examples/{name}",
                )
        for name, kind in spec.get("outputs", {}).items():
            if kind == "events":
                source = tmp / name
                _write_json(
                    source,
                    {
                        "note": f"{LABEL}. Made-up events.",
                        "events": [
                            {"t": t, "label": label, "x": x, "y": y} for t, label, x, y in EVENTS
                        ],
                    },
                )
            else:
                source = HERE / "media" / name
            writer.add_file(
                source,
                "evaluator-output",
                title=Path(name).stem.replace("-", " ").capitalize(),
                description=f"{LABEL}. A made-up output file from Example Lantern Check.",
                producer=LANTERN,
                dest=f"{OUTPUT}/{name}",
            )
        evaluators = []
        lantern = _lantern_result(spec, manifest_sha, completed_at)
        path_result = build_result(
            PATH_ID,
            label=LABEL,
            verdict="PASS",
            findings=0,
            reason=None,
            started_at=spec["started_at"],
            completed_at=completed_at,
            manifest_sha=manifest_sha,
        )
        records = [
            (LANTERN, lantern, spec["verdict"]),
            (PATH_ID, path_result, "PASS"),
        ]
        if spec.get("ai_agent"):
            records.append((AI_AGENT, _ai_agent_result(spec, completed_at), "INCONCLUSIVE"))
        for stored_id, payload, verdict in records:
            source = tmp / f"{stored_id}.json"
            _write_json(source, payload)
            title = payload["descriptor"]["title"]
            writer.add_file(
                source,
                "evaluator-result",
                title=f"{title} result",
                description=f"{LABEL}. The verdict and findings from {title}, as JSON.",
                producer=stored_id,
            )
            if stored_id == AI_AGENT:
                guide = spec.get("review_guide", REVIEW_GUIDE)
                writer.add_file(
                    HERE / guide,
                    "evaluator-output",
                    title="Review guide",
                    description=f"{LABEL}. Review guide for the AI Agent evaluator.",
                    producer=AI_AGENT,
                    dest=f"evaluators/{AI_AGENT}/output/{guide}",
                )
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
        prov = copy.deepcopy(provenance)
        prov["completed_at"] = completed_at
        writer.finish(
            trial=trial, verdict=spec["verdict"], started_at=spec["started_at"], provenance=prov
        )


def generate(dest: Path) -> None:
    hallway = json.loads((HALLWAY_RUN / "run.json").read_text(encoding="utf-8"))
    runs = dest / "runs"
    if runs.exists():
        shutil.rmtree(runs)
    runs.mkdir(parents=True)
    for spec in RUNS:
        _write_run(runs / spec["id"], spec, hallway["provenance"])
    rebuild_index(dest)


if __name__ == "__main__":
    generate(HERE)
