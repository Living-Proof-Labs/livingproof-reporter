# SPDX-License-Identifier: Apache-2.0
"""Structured Health evaluator panel, advisory badge rule, and inline outputs."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import shutil
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from livingproof_results import check_conformance, rebuild_index, save_run

from livingproof_reporter.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
HEALTH_PROBE = ROOT / "tests" / "health_probe.mjs"
RENDER_PROBE = ROOT / "tests" / "health_render_probe.mjs"
PRERENDER = ROOT / "tools" / "printable" / "prerender.sh"
BASE_FIXTURE = ROOT / "fixtures" / "system-test" / "pass"

pytestmark = pytest.mark.usefixtures("node")

HEALTH_ICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
    '<path fill="none" stroke="currentColor" stroke-width="1.6" '
    'stroke-linecap="round" stroke-linejoin="round" '
    'd="M1.5 8.5h3l1.6-4.2 2.4 7.4 1.8-4.5 1.2 1.3h3"/></svg>'
)

SCENARIO_ICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
    '<circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>'
)

SAMPLE_HEALTH_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 220" width="640" height="220" role="img" aria-label="Base height over trial duration">
  <rect width="640" height="220" rx="8" fill="#ffffff"/>
  <text x="24" y="28" font-family="Inter, system-ui, sans-serif" font-size="13" font-weight="600" fill="#1f2328">Base height over time — Unitree G1 (MuJoCo · /sim/observation)</text>
  <line x1="56" y1="50" x2="56" y2="175" stroke="#d5dee9" stroke-width="1"/>
  <line x1="56" y1="175" x2="610" y2="175" stroke="#d5dee9" stroke-width="1"/>
  <line x1="56" y1="125" x2="610" y2="125" stroke="#9a6700" stroke-width="1.2" stroke-dasharray="5 4"/>
  <text x="610" y="119" text-anchor="end" font-family="Inter, system-ui, sans-serif" font-size="11" fill="#9a6700">Fall height reference: 0.50 m</text>
  <text x="48" y="64" text-anchor="end" font-family="Inter, system-ui, sans-serif" font-size="11" fill="#59636e">0.80 m</text>
  <text x="48" y="129" text-anchor="end" font-family="Inter, system-ui, sans-serif" font-size="11" fill="#59636e">0.50 m</text>
  <text x="48" y="178" text-anchor="end" font-family="Inter, system-ui, sans-serif" font-size="11" fill="#59636e">0.20 m</text>
  <path d="M56 76 C120 74, 180 78, 250 75 C320 73, 390 79, 448 82 C510 78, 560 75, 610 74" fill="none" stroke="#0b6e6c" stroke-width="2.4" stroke-linecap="round"/>
  <circle cx="448" cy="82" r="4.5" fill="#0b6e6c"/>
  <text x="448" y="101" text-anchor="middle" font-family="Inter, system-ui, sans-serif" font-size="11" font-weight="600" fill="#1f2328">Min 0.748 m at 8.46 s</text>
  <text x="56" y="196" font-family="Inter, system-ui, sans-serif" font-size="11" fill="#59636e">0 s</text>
  <text x="333" y="196" text-anchor="middle" font-family="Inter, system-ui, sans-serif" font-size="11" fill="#59636e">6 s</text>
  <text x="610" y="196" text-anchor="end" font-family="Inter, system-ui, sans-serif" font-size="11" fill="#59636e">12 s</text>
</svg>
"""


def _probe(payload: dict) -> dict:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(HEALTH_PROBE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _chrome() -> str | None:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def test_parse_health_data_supports_structured_and_legacy_shapes():
    structured = {
        "format": "livingproof-health/1.0.0",
        "trials": [
            {
                "name": "trial-1",
                "source": {
                    "kind": "simulator",
                    "simulator": "MuJoCo",
                    "topic": "/sim/observation",
                    "robot_telemetry_recorded": False,
                },
                "threshold": {"fall_height_m": 0.50},
                "metrics": [
                    {
                        "id": "min_base_height",
                        "label": "Min base height",
                        "group": "simulator",
                        "value": 0.748,
                        "unit": "m",
                        "at_s": 8.46,
                        "reference": "fall height 0.50 m",
                        "status": "recorded",
                    }
                ],
                "not_recorded": ["joint_torque", "motor_current", "temperature", "battery"],
            }
        ],
    }
    legacy = {
        "simulator": {
            "name": "Gazebo",
            "topic": "/sim/observation",
            "min_base_height_m": 0.09,
            "min_base_height_at_s": 9.82,
            "fall_height_m": 0.18,
            "max_tilt_deg": 41.2,
            "max_tilt_at_s": 9.75,
        },
        "robot": {"recorded": False},
    }
    got = _probe({"parse": [structured, legacy, {}]})["parsed"]
    s_trial = got[0]["trials"][0]
    assert s_trial["sources"] == [
        {"label": "Data", "detail": "Simulator (MuJoCo) · /sim/observation", "muted": False},
        {"label": "Robot telemetry", "detail": "Not recorded", "muted": True},
    ]
    assert s_trial["simulatorRows"][0]["valueText"] == "0.748 m"
    assert s_trial["simulatorRows"][0]["atText"] == "8.46 s"
    assert s_trial["simulatorRows"][0]["referenceText"] == "fall height 0.50 m"
    assert s_trial["simulatorRows"][0]["statusLabel"] == "Recorded"
    assert [r["label"] for r in s_trial["robotRows"]] == [
        "Joint torque",
        "Motor current",
        "Temperature",
        "Battery",
    ]
    assert (
        s_trial["robotScopeNote"] == "Not recorded in this run; not a sign of good or bad health."
    )

    l_trial = got[1]["trials"][0]
    assert l_trial["sources"][0]["detail"] == "Simulator (Gazebo) · /sim/observation"
    assert l_trial["simulatorRows"][0]["status"] == "below_threshold"
    assert l_trial["simulatorRows"][0]["statusLabel"] == "Below threshold"
    assert l_trial["simulatorRows"][0]["referenceText"] == "fall height 0.18 m"
    assert len(l_trial["robotRows"]) == 4
    assert got[2] is None


def test_find_health_json_artifact_prefers_details_file_then_output_name():
    artifacts = [
        {
            "path": "evaluators/livingproof-evaluator-health/health.json",
            "role": "evaluator-output",
            "producer": "livingproof-evaluator-health",
            "media_type": "application/json",
            "sha256": "a" * 64,
        },
        {
            "path": "evaluators/livingproof-evaluator-health/custom-health.json",
            "role": "evaluator-output",
            "producer": "livingproof-evaluator-health",
            "media_type": "application/json",
            "sha256": "b" * 64,
        },
    ]
    got = _probe(
        {
            "find": [
                {
                    "artifacts": artifacts,
                    "evaluatorId": "livingproof-evaluator-health",
                    "result": {
                        "advisory": {
                            "details_file": {"uri": "custom-health.json", "sha256": "b" * 64}
                        }
                    },
                },
                {
                    "artifacts": artifacts,
                    "evaluatorId": "livingproof-evaluator-health",
                    "result": {},
                },
            ]
        }
    )["found"]
    assert got[0]["path"].endswith("custom-health.json")
    assert got[1]["path"].endswith("health.json")


def _write_run_with_health(
    results: Path,
    run_id: str,
    trial_name: str,
    run_verdict: str,
    scenario_summary: str,
    health_summary: str,
    health_details: str,
    health_json: dict,
    include_md_and_svg: bool,
) -> None:
    base_runs = sorted(p for p in (BASE_FIXTURE / "runs").iterdir() if p.is_dir())
    src_run = base_runs[0]
    run_dir = results / "runs" / run_id
    shutil.copytree(src_run, run_dir)

    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    run["id"] = run_id
    run["trial"] = {"name": trial_name}
    run["verdict"] = run_verdict

    # Keep non-evaluator artifacts (manifest + observations).
    run["artifacts"] = [
        a for a in run["artifacts"] if a["role"] not in {"evaluator-result", "evaluator-output"}
    ]
    for ev_dir in list((run_dir / "evaluators").iterdir()):
        shutil.rmtree(ev_dir)

    def add_artifact(
        rel_path: str,
        raw: bytes,
        media_type: str,
        title: str,
        description: str,
        role: str,
        producer: str,
    ) -> dict:
        target = run_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        entry = {
            "path": rel_path,
            "sha256": _sha256_bytes(raw),
            "media_type": media_type,
            "size_bytes": len(raw),
            "title": title,
            "description": description,
            "role": role,
            "producer": producer,
        }
        run["artifacts"].append(entry)
        return entry

    scenario_result = {
        "format": "livingproof-evaluator-result/2.0.0",
        "evaluator": {
            "id": "livingproof-evaluator-scenario",
            "version": "2.1.0",
            "execution": "deterministic",
            "display_name": "Scenario",
            "publisher": "Living Proof Labs",
            "icon": SCENARIO_ICON,
        },
        "inputs": [],
        "timestamps": {
            "started_at": "2026-12-22T10:00:00Z",
            "completed_at": "2026-12-22T10:00:01Z",
        },
        "descriptor": {
            "title": "Scenario",
            "purpose": "Checks whether the robot completes the scenario goal within bounds.",
            "version": "2.1.0",
            "tier": "verdict",
            "icon": SCENARIO_ICON,
            "success_copy": scenario_summary if run_verdict == "PASS" else None,
            "findings": (
                []
                if run_verdict == "PASS"
                else [{"text": scenario_summary, "severity": "Needs attention"}]
            ),
        },
    }
    add_artifact(
        "evaluators/livingproof-evaluator-scenario/result.json",
        (json.dumps(scenario_result, indent=2) + "\n").encode("utf-8"),
        "application/json",
        "Scenario result",
        "Scenario evaluator result JSON.",
        "evaluator-result",
        "livingproof-evaluator-scenario",
    )

    health_json_bytes = (json.dumps(health_json, indent=2) + "\n").encode("utf-8")
    health_json_artifact = add_artifact(
        "evaluators/livingproof-evaluator-health/health.json",
        health_json_bytes,
        "application/json",
        "Health metrics JSON",
        "Structured simulator and robot telemetry observations.",
        "evaluator-output",
        "livingproof-evaluator-health",
    )

    if include_md_and_svg:
        add_artifact(
            "evaluators/livingproof-evaluator-health/trial-1-health.svg",
            SAMPLE_HEALTH_SVG.encode("utf-8"),
            "image/svg+xml",
            "Base height over time",
            "Simulated base height trajectory relative to the 0.50 m fall reference.",
            "evaluator-output",
            "livingproof-evaluator-health",
        )
        health_md = (
            "### Base height timeline\n\n"
            "Simulated pelvis height remained steady above the 0.50 m fall reference "
            "throughout the hallway traversal (see chart below).\n"
        )
        add_artifact(
            "evaluators/livingproof-evaluator-health/health.md",
            health_md.encode("utf-8"),
            "text/markdown",
            "Health summary notes",
            "Narrative health summary and base height chart.",
            "evaluator-output",
            "livingproof-evaluator-health",
        )

    health_result = {
        "format": "livingproof-evaluator-result/2.0.0",
        "evaluator": {
            "id": "livingproof-evaluator-health",
            "version": "1.0.0",
            "execution": "deterministic",
            "display_name": "Robot Health",
            "publisher": "Living Proof Labs",
            "icon": HEALTH_ICON,
        },
        "inputs": [],
        "timestamps": {
            "started_at": "2026-12-22T10:00:01Z",
            "completed_at": "2026-12-22T10:00:02Z",
        },
        "descriptor": {
            "title": "Robot Health",
            "purpose": "Records simulator posture and available robot telemetry as advisory observations.",
            "version": "1.0.0",
            "tier": "observation",
            "icon": HEALTH_ICON,
        },
        "advisory": {
            "summary": health_summary,
            "details": health_details,
            "details_file": {
                "uri": "health.json",
                "sha256": health_json_artifact["sha256"],
                "media_type": "application/json",
            },
        },
    }
    add_artifact(
        "evaluators/livingproof-evaluator-health/result.json",
        (json.dumps(health_result, indent=2) + "\n").encode("utf-8"),
        "application/json",
        "Robot Health result",
        "Advisory health observations JSON.",
        "evaluator-result",
        "livingproof-evaluator-health",
    )

    run["evaluators"] = [
        {
            "id": "livingproof-evaluator-scenario",
            "title": "Scenario",
            "version": "2.1.0",
            "verdict": run_verdict,
            "participation": "grading",
            "result_format": "livingproof-evaluator-result/2.0.0",
        },
        {
            "id": "livingproof-evaluator-health",
            "title": "Robot Health",
            "version": "1.0.0",
            "verdict": "INCONCLUSIVE",
            "participation": "advisory",
            "result_format": "livingproof-evaluator-result/2.0.0",
        },
    ]

    (run_dir / "run.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    save_run(results, run_dir)


def _build_health_store(dest: Path) -> tuple[Path, str, str]:
    results = dest / "results"
    (results / "runs").mkdir(parents=True)
    pass_id = "01a25d2f-0975-7181-9e7e-78d4c5555111"
    fail_id = "01a25d2f-0975-7181-9e7e-78d4c5555222"

    pass_health = {
        "format": "livingproof-health/1.0.0",
        "trials": [
            {
                "name": "trial-1",
                "source": {
                    "kind": "simulator",
                    "simulator": "MuJoCo",
                    "topic": "/sim/observation",
                    "robot_telemetry_recorded": False,
                },
                "threshold": {"fall_height_m": 0.50},
                "metrics": [
                    {
                        "id": "min_base_height",
                        "label": "Min base height",
                        "group": "simulator",
                        "value": 0.748,
                        "unit": "m",
                        "at_s": 8.46,
                        "reference": "fall height 0.50 m",
                        "status": "recorded",
                    },
                    {
                        "id": "max_tilt",
                        "label": "Max body tilt",
                        "group": "simulator",
                        "value": 6.4,
                        "unit": "deg",
                        "at_s": 4.12,
                        "reference": "upright < 35 deg",
                        "status": "recorded",
                    },
                    {
                        "id": "max_gyro",
                        "label": "Max gyro rate",
                        "group": "simulator",
                        "value": 0.92,
                        "unit": "rad/s",
                        "at_s": 4.18,
                        "reference": "—",
                        "status": "recorded",
                    },
                    {
                        "id": "non_foot_contacts",
                        "label": "Non-foot contacts",
                        "group": "simulator",
                        "value": 0,
                        "unit": "",
                        "at_s": None,
                        "reference": "0 expected",
                        "status": "recorded",
                    },
                ],
                "not_recorded": [
                    {"id": "joint_torque", "label": "Joint torque", "group": "robot"},
                    {"id": "motor_current", "label": "Motor current", "group": "robot"},
                    {"id": "temperature", "label": "Temperature", "group": "robot"},
                    {"id": "battery", "label": "Battery", "group": "robot"},
                ],
            }
        ],
    }

    fail_health = {
        "format": "livingproof-health/1.0.0",
        "trials": [
            {
                "name": "trial-1",
                "source": {
                    "kind": "simulator",
                    "simulator": "Gazebo",
                    "topic": "/sim/observation",
                    "robot_telemetry_recorded": False,
                },
                "threshold": {"fall_height_m": 0.18},
                "metrics": [
                    {
                        "id": "min_base_height",
                        "label": "Min base height",
                        "group": "simulator",
                        "value": 0.09,
                        "unit": "m",
                        "at_s": 9.82,
                        "reference": "fall height 0.18 m",
                        "status": "below_threshold",
                    },
                    {
                        "id": "max_tilt",
                        "label": "Max body tilt",
                        "group": "simulator",
                        "value": 68.5,
                        "unit": "deg",
                        "at_s": 9.76,
                        "reference": "upright < 35 deg",
                        "status": "above_threshold",
                    },
                    {
                        "id": "max_gyro",
                        "label": "Max gyro rate",
                        "group": "simulator",
                        "value": 4.35,
                        "unit": "rad/s",
                        "at_s": 9.71,
                        "reference": "—",
                        "status": "recorded",
                    },
                    {
                        "id": "non_foot_contacts",
                        "label": "Non-foot contacts",
                        "group": "simulator",
                        "value": 3,
                        "unit": "",
                        "at_s": 9.82,
                        "reference": "0 expected",
                        "status": "recorded",
                    },
                ],
                "not_recorded": [
                    {"id": "joint_torque", "label": "Joint torque", "group": "robot"},
                    {"id": "motor_current", "label": "Motor current", "group": "robot"},
                    {"id": "temperature", "label": "Temperature", "group": "robot"},
                    {"id": "battery", "label": "Battery", "group": "robot"},
                ],
            }
        ],
    }

    _write_run_with_health(
        results=results,
        run_id=pass_id,
        trial_name="unitree-g1-stock-mujoco-hallway",
        run_verdict="PASS",
        scenario_summary="Reached the hallway goal upright in 11.4 s.",
        health_summary="Simulator posture stayed above the 0.50 m fall height (min 0.748 m at 8.46 s); robot telemetry was not recorded.",
        health_details="Observed from MuJoCo /sim/observation only. Joint torque, motor current, temperature, and battery were not recorded in this run.",
        health_json=pass_health,
        include_md_and_svg=True,
    )
    _write_run_with_health(
        results=results,
        run_id=fail_id,
        trial_name="unitree-go1-stock-gazebo-corner-right",
        run_verdict="FAIL",
        scenario_summary="Robot fell near the corner exit at 9.82 s (base height 0.09 m).",
        health_summary="Min base height dipped to 0.09 m at 9.82 s (below 0.18 m fall height); robot telemetry was not recorded.",
        health_details="Observed from Gazebo /sim/observation only. Advisory observation — the run verdict is set by Scenario.",
        health_json=fail_health,
        include_md_and_svg=False,
    )

    rebuild_index(results)
    check_conformance(results)
    return results, pass_id, fail_id


def test_health_panel_renders_on_desktop_phone_dark_and_printable(tmp_path: Path):
    chrome = _chrome()
    if chrome is None:
        pytest.skip("Chrome or Chromium is needed to render the pages")
    results, pass_id, fail_id = _build_health_store(tmp_path)
    report = tmp_path / "report"
    assemble(results, report)
    subprocess.run([str(PRERENDER), str(report)], check=True, capture_output=True)

    handler = functools.partial(_Quiet, directory=str(report))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    screenshot_dir = os.environ.get("HEALTH_PANEL_SCREENSHOT_DIR")
    payload: dict[str, object] = {
        "chrome": chrome,
        "base": f"http://127.0.0.1:{server.server_address[1]}/",
        "passRun": pass_id,
        "failRun": fail_id,
    }
    if screenshot_dir:
        payload["screenshotDir"] = screenshot_dir
    try:
        done = subprocess.run(
            ["node", str(RENDER_PROBE)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=150,
            check=False,
        )
    finally:
        server.shutdown()
        server.server_close()
    assert done.returncode == 0, done.stderr
    facts = json.loads(done.stdout)

    # 1. PASS desktop light
    pl = facts["passDesktopLight"]
    assert pl["headline"] == "PASS"
    assert pl["healthCardFound"] is True
    assert pl["healthCardBadge"] is None
    assert pl["healthCardAdvisory"] is True
    assert pl["hasInconclusiveBadge"] is False
    health_mark = next(m for m in pl["marks"] if m["label"].startswith("Robot Health"))
    assert health_mark["pip"] is False
