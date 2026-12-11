# SPDX-License-Identifier: Apache-2.0
"""Three made-up evaluators for the design fixtures.

They are fictional. They are not Run Integrity, Scenario, or any other real
evaluator, and their results do not speak for one. Each result uses the shared
evaluator-result envelope (livingproof-evaluator-result/2.0.0) with a
descriptor and no payload, so every word the report shows is stored text.
"""

from __future__ import annotations

from typing import Any

EXAMPLE_PUBLISHER = "Living Proof Labs (example data)"
FINDING_SEVERITY = "Needs attention"
RESULT_FORMAT = "livingproof-evaluator-result/2.0.0"

PATH_ID = "example-path-check"
TIMING_ID = "example-timing-check"
CLEARANCE_ID = "example-clearance-check"

_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">'
    '<path d="{d}" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round"/>{extra}</svg>'
)

# Each definition is plain data. "checks" are (label, passed detail, failed
# detail, not-checked detail). The first check is the one a failure lands on.
EVALUATORS: dict[str, dict[str, Any]] = {
    PATH_ID: {
        "title": "Example Path Check",
        "version": "0.3.0",
        "purpose": "Looks at where the robot walked and whether it stayed in its lane.",
        "icon": _SVG.format(
            d="M4 18c4-1 3-6 8-6s4-5 8-6",
            extra='<circle cx="4" cy="18" r="1.5" fill="currentColor"/>',
        ),
        "checks": [
            (
                "Stays inside the lane",
                "The fictional path stayed inside the lane for the whole run.",
                "The fictional path left the lane. The findings say where.",
                "The run ended before the robot walked, so there was no path to check.",
            ),
            (
                "Reaches the turnaround marker",
                "The fictional path reached the marker and came back.",
                "The fictional path did not reach the marker.",
                "The run ended before the robot reached the marker.",
            ),
        ],
        "settings": [
            ("Lane half-width", "0.40 m", True),
        ],
    },
    TIMING_ID: {
        "title": "Example Timing Check",
        "version": "1.1.0",
        "purpose": "Looks at how long the fictional walk took against its allowance.",
        "icon": _SVG.format(
            d="M12 7v5l3 2",
            extra='<circle cx="12" cy="12" r="8" stroke="currentColor" stroke-width="2"/>',
        ),
        "checks": [
            (
                "Finishes within the allowed time",
                "The fictional walk finished inside its allowance.",
                "The fictional walk took longer than its allowance.",
                "The run ended too early to time a walk.",
            ),
            (
                "Starts promptly",
                "The fictional robot started moving soon after the command.",
                "The fictional robot started late.",
                "The run ended before a start could be timed.",
            ),
        ],
        "settings": [
            ("Clock", "Simulated clock", True),
            ("Allowance", "Set by the example plan", False),
        ],
    },
    CLEARANCE_ID: {
        "title": "Example Clearance Check",
        "version": "0.9.2",
        "purpose": "Looks at whether the robot kept clear of the marker post and stayed on its feet.",
        "icon": _SVG.format(d="M6 18V8m12 10V8M6 13h12", extra=""),
        "checks": [
            (
                "Keeps clear of the marker post",
                "The fictional robot kept clear of the post and stayed upright.",
                "The fictional robot fell at the post. The findings say when.",
                "The run ended before the robot reached the post, so there was nothing to check.",
            ),
            (
                "Feet stay on the floor",
                "The fictional feet stayed on the floor surface.",
                "The fictional feet left the floor surface.",
                "The run ended before the feet could be checked.",
            ),
        ],
        "settings": [
            ("Minimum clearance", "0.15 m", False),
        ],
    },
}

# A failing run's stored reason decides which example evaluator reports it.
REASON_EVALUATOR = {
    "drifted out of lane": PATH_ID,
    "exceeded time limit": TIMING_ID,
    "fell at turnaround": CLEARANCE_ID,
}


def _finding_text(title: str, number: int, count: int, reason: str) -> str:
    if count == 1:
        return f"{title}. Fictional finding: {reason}."
    return f"{title}. Fictional finding {number} of {count}: {reason}."


def evaluator_block(evaluator_id: str) -> dict[str, Any]:
    spec = EVALUATORS[evaluator_id]
    return {
        "id": evaluator_id,
        "version": spec["version"],
        "execution": "deterministic",
        "display_name": spec["title"],
        "publisher": EXAMPLE_PUBLISHER,
        "icon": spec["icon"],
    }


def build_result(
    evaluator_id: str,
    *,
    label: str,
    verdict: str,
    findings: int,
    reason: str | None,
    started_at: str,
    completed_at: str,
    manifest_sha: str,
) -> dict[str, Any]:
    """One fictional evaluator result for one run."""
    spec = EVALUATORS[evaluator_id]
    title = spec["title"]
    if findings and not reason:
        raise ValueError(f"{evaluator_id}: {findings} findings need a fictional reason.")
    if verdict == "PASS" and findings:
        raise ValueError(f"{evaluator_id}: a satisfied result stores no findings.")
    stored_findings = [
        {"text": _finding_text(title, number, findings, reason or ""), "severity": FINDING_SEVERITY}
        for number in range(1, findings + 1)
    ]
    facts: list[dict[str, Any]] = []
    for index, (name, passed, failed, unchecked) in enumerate(spec["checks"]):
        if verdict == "PASS":
            facts.append({"state": "passed", "label": name, "detail": passed})
        elif verdict == "FAIL":
            state, detail = ("failed", failed) if index == 0 else ("passed", passed)
            facts.append({"state": state, "label": name, "detail": detail})
        else:
            facts.append({"state": "not_checked", "label": name, "detail": unchecked})
    order = {"failed": 0, "passed": 1, "not_checked": 2}
    facts.sort(key=lambda fact: order[fact["state"]])
    for name, value, default in spec["settings"]:
        row: dict[str, Any] = {"state": "setting", "label": name, "detail": value}
        if default:
            row["default"] = True
        facts.append(row)
    descriptor: dict[str, Any] = {
        "title": title,
        "purpose": f"{label}. {spec['purpose']}",
        "version": spec["version"],
        "kind": "Example check",
        "source": EXAMPLE_PUBLISHER,
        "tier": "verdict",
        "icon": spec["icon"],
        "icon_accessible_name": title,
    }
    if verdict == "PASS":
        descriptor["success_copy"] = f"{label}. {title} records a pass and stores no findings."
    elif verdict == "INCONCLUSIVE":
        descriptor["details_copy"] = (
            f"{label}. {title} records an inconclusive outcome and stores no findings."
        )
    descriptor["findings"] = stored_findings
    descriptor["facts"] = facts
    return {
        "format": RESULT_FORMAT,
        "evaluator": evaluator_block(evaluator_id),
        "inputs": [{"role": "evidence-manifest", "uri": "manifest.json", "sha256": manifest_sha}],
        "timestamps": {"started_at": started_at, "completed_at": completed_at},
        "descriptor": descriptor,
    }
