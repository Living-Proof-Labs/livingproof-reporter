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


def _sample_v220_health_json() -> dict:
    """Realistic v2.2.0 health.json emitted by livingproof-evaluator-health==2.2.0."""
    return {
        "format": "livingproof-health/1.0.0",
        "trials": [
            {
                "name": "g1-mujoco-walk-hallway",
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
                ],
                "not_recorded": [
                    {"id": "joint_torque", "label": "Joint torque", "group": "robot"},
                    {"id": "battery", "label": "Battery", "group": "robot"},
                ],
            }
        ],
        "dynamic_health": {
            "format": "livingproof-evaluator-health-dynamic/1",
            "contract": "livingproof.health_adapters/1",
            "entry_point_group": "livingproof.health_adapters",
            "advisory": True,
            "grading": "none",
            "participation": "advisory",
            "trials": [
                {
                    "trial": 1,
                    "behavior": {
                        "scenario": "walk-hallway@0.2.0",
                        "configuration": "playground",
                        "trial": "g1-mujoco-walk-hallway",
                        "trial_outcome": "PASS",
                        "world": "hallway-open",
                        "simulator": "mujoco",
                        "robot": "g1",
                    },
                    "observations": {
                        "status": "replayed",
                        "origin": "simulator",
                        "snapshot_count": 48,
                    },
                    "adapters": {
                        "robot": {
                            "adapter": "lpl_g1",
                            "coverage": "partial",
                            "status": "checked",
                            "reason": None,
                            "declared_items": [
                                "upright",
                                "joint_tracking",
                                "imu.freshness",
                                "real.battery",
                                "real.motor_temperature",
                            ],
                            "real_robot_only_items": [
                                "real.battery",
                                "real.motor_temperature",
                            ],
                            "distribution": "livingproof-unitree-g1",
                            "robot": "g1",
                            "robot_source": "run.json provenance.robot",
                        },
                        "host-vitals": {
                            "adapter": "host-vitals",
                            "coverage": "covered",
                            "reason": None,
                            "host_health": {
                                "status": "recorded",
                                "reason": None,
                                "path": "observation/host-health.json",
                                "format": "livingproof-host-health/1",
                                "clock": "mcap-log-time",
                                "sample_count": 12,
                            },
                        },
                    },
                    "items": [
                        {
                            "adapter": "lpl_g1",
                            "id": "upright",
                            "description": "Pelvis height stays above fall threshold",
                            "unit": "m",
                            "thresholds": [
                                {
                                    "name": "fall_base_height",
                                    "value": 0.50,
                                    "unit": "m",
                                    "comparison": ">=",
                                    "source": "parameters.fall_base_height",
                                }
                            ],
                            "real_robot_only": False,
                            "status": "nominal",
                            "value": 0.748,
                            "observed_at_ns": "1700000008460000000",
                            "age_ns": "0",
                            "reason": None,
                        },
                        {
                            "adapter": "lpl_g1",
                            "id": "joint_tracking",
                            "description": "Peak joint tracking error",
                            "unit": "rad",
                            "thresholds": [
                                {
                                    "name": "max_tracking_error",
                                    "value": 0.15,
                                    "unit": "rad",
                                    "comparison": "<=",
                                    "source": "adapter.g1",
                                }
                            ],
                            "real_robot_only": False,
                            "status": "attention",
                            "value": 0.184,
                            "observed_at_ns": "1700000008300000000",
                            "age_ns": "160000000",
                            "reason": "Brief knee tracking spike during turn",
                        },
                        {
                            "adapter": "lpl_g1",
                            "id": "imu.freshness",
                            "description": "Time since latest IMU sample",
                            "unit": "ms",
                            "thresholds": [],
                            "real_robot_only": False,
                            "status": "stale",
                            "value": 1420,
                            "observed_at_ns": "1700000007040000000",
                            "age_ns": "1420000000",
                            "reason": "Observation older than 1000000000 ns",
                        },
                        {
                            "adapter": "lpl_g1",
                            "id": "real.battery",
                            "description": "Battery state of charge",
                            "unit": "percent",
                            "thresholds": [],
                            "real_robot_only": True,
                            "status": "unknown",
                            "value": None,
                            "observed_at_ns": None,
                            "age_ns": None,
                            "reason": "Declared real-robot-only item not reported by this observation",
                        },
                        {
                            "adapter": "lpl_g1",
                            "id": "real.motor_temperature",
                            "description": "Peak actuator motor temperature",
                            "unit": "C",
                            "thresholds": [],
                            "real_robot_only": True,
                            "status": "unknown",
                            "value": None,
                            "observed_at_ns": None,
                            "age_ns": None,
                            "reason": "Declared real-robot-only item not reported by this observation",
                        },
                        {
                            "adapter": "host-vitals",
                            "id": "host.cpu",
                            "description": "Host CPU utilization recorded during the run",
                            "unit": "percent",
                            "thresholds": [],
                            "real_robot_only": False,
                            "status": "nominal",
                            "value": 34.5,
                            "observed_at_ns": "1700000008340000000",
                            "age_ns": "120000000",
                            "reason": None,
                        },
                        {
                            "adapter": "host-vitals",
                            "id": "host.memory",
                            "description": "Host memory utilization recorded during the run",
                            "unit": "percent",
                            "thresholds": [],
                            "real_robot_only": False,
                            "status": "nominal",
                            "value": 58.2,
                            "observed_at_ns": "1700000008340000000",
                            "age_ns": "120000000",
                            "reason": None,
                        },
                        {
                            "adapter": "host-vitals",
                            "id": "host.disk",
                            "description": "Host disk space used on the filesystem holding the run",
                            "unit": "percent",
                            "thresholds": [],
                            "real_robot_only": False,
                            "status": "nominal",
                            "value": {
                                "used_percent": 71.2,
                                "free_bytes": 12345678900,
                            },
                            "observed_at_ns": "1700000008340000000",
                            "age_ns": "120000000",
                            "reason": None,
                        },
                    ],
                    "status_counts": {
                        "nominal": 4,
                        "attention": 1,
                        "stale": 1,
                        "unknown": 2,
                    },
                    "evaluated_at_ns": "1700000008460000000",
                }
            ],
        },
    }


def _sample_v220_missing_adapter_health_json() -> dict:
    """v2.2.0 health.json when no robot adapter is installed and host-health is missing."""
    return {
        "format": "livingproof-health/1.0.0",
        "trials": [],
        "dynamic_health": {
            "format": "livingproof-evaluator-health-dynamic/1",
            "advisory": True,
            "grading": "none",
            "participation": "advisory",
            "trials": [
                {
                    "trial": 1,
                    "behavior": {
                        "scenario": "corner-right@0.1.0",
                        "robot": "go1",
                        "simulator": "gazebo",
                    },
                    "adapters": {
                        "robot": {
                            "adapter": "lpl_go1",
                            "coverage": "none",
                            "status": "not_checked",
                            "reason": "No health adapter registered as 'lpl_go1'; no robot-specific coverage (not healthy)",
                            "robot": "go1",
                        },
                        "host-vitals": {
                            "adapter": "host-vitals",
                            "coverage": "none",
                            "reason": "host-health.json not found",
                            "host_health": {
                                "status": "unknown",
                                "reason": "host-health.json not found",
                            },
                        },
                    },
                    "items": [
                        {
                            "adapter": "host-vitals",
                            "id": "host.cpu",
                            "unit": "percent",
                            "thresholds": [],
                            "real_robot_only": False,
                            "status": "unknown",
                            "value": None,
                            "age_ns": None,
                            "reason": "host-health.json not found",
                        },
                        {
                            "adapter": "host-vitals",
                            "id": "host.memory",
                            "unit": "percent",
                            "thresholds": [],
                            "real_robot_only": False,
                            "status": "unknown",
                            "value": None,
                            "age_ns": None,
                            "reason": "host-health.json not found",
                        },
                        {
                            "adapter": "host-vitals",
                            "id": "host.disk",
                            "unit": "percent",
                            "thresholds": [],
                            "real_robot_only": False,
                            "status": "unknown",
                            "value": None,
                            "age_ns": None,
                            "reason": "host-health.json not found",
                        },
                    ],
                    "status_counts": {"unknown": 3},
                }
            ],
        },
    }


def test_parse_health_data_supports_v220_dynamic_health_and_edge_cases():
    full_v220 = _sample_v220_health_json()
    missing_adapter = _sample_v220_missing_adapter_health_json()
    partial_clock = {
        "dynamic_health": {
            "format": "livingproof-evaluator-health-dynamic/1",
            "trials": [
                {
                    "trial": 1,
                    "adapters": {
                        "host-vitals": {
                            "adapter": "host-vitals",
                            "coverage": "partial",
                            "reason": "host clock not aligned",
                        }
                    },
                    "items": [
                        {
                            "adapter": "host-vitals",
                            "id": "host.cpu",
                            "unit": "percent",
                            "status": "partial",
                            "value": 22.0,
                            "age_ns": None,
                            "reason": "host-health clock not aligned; freshness unknown",
                        },
                        {
                            "adapter": "lpl_t1",
                            "id": "posture.upright",
                            "unit": "m",
                            "status": "not_checked",
                            "value": None,
                            "age_ns": None,
                            "reason": "adapter did not report this declared item",
                        },
                    ],
                }
            ],
        }
    }

    parsed = _probe({"parse": [full_v220, missing_adapter, partial_clock]})["parsed"]

    # 1. Full v2.2.0 payload merges dynamic_health + simulator observations cleanly.
    t0 = parsed[0]["trials"][0]
    assert len(t0["simulatorRows"]) == 2
    dyn = t0["dynamic"]
    assert dyn is not None
    assert [c["label"] for c in dyn["behaviorContext"]] == [
        "Robot",
        "Scenario",
        "Config",
        "World",
        "Simulator",
    ]
    assert dyn["robotAdapter"]["adapter"] == "lpl_g1"
    assert dyn["robotAdapter"]["coverage"] == "partial"
    assert dyn["hostAdapter"]["coverage"] == "covered"
    assert dyn["hostAdapter"]["sampleCount"] == 12
    assert [r["id"] for r in dyn["robotItems"]] == [
        "upright",
        "joint_tracking",
        "imu.freshness",
        "real.battery",
        "real.motor_temperature",
    ]
    assert dyn["robotItems"][0]["thresholdText"] == "≥ 0.5 m"
    assert dyn["robotItems"][0]["valueText"] == "0.748 m"
    assert dyn["robotItems"][0]["freshnessText"] == "0 ms"
    assert dyn["robotItems"][1]["status"] == "attention"
    assert dyn["robotItems"][2]["status"] == "stale"
    assert dyn["robotItems"][2]["freshnessText"] == "1.42 s"
    # real_robot_only items strip redundant leading "real." and flag realRobotOnly=True
    assert dyn["robotItems"][3]["label"] == "Battery"
    assert dyn["robotItems"][3]["realRobotOnly"] is True
    assert dyn["robotItems"][3]["status"] == "unknown"
    assert dyn["robotItems"][3]["valueText"] == "—"
    # Host vitals are partitioned separately and host.disk formats used_percent + free_bytes
    assert [r["id"] for r in dyn["hostItems"]] == ["host.cpu", "host.memory", "host.disk"]
    assert dyn["hostItems"][0]["valueText"] == "34.5%"
    assert dyn["hostItems"][0]["freshnessText"] == "120 ms"
    assert dyn["hostItems"][2]["valueText"] == "71.2% used (11.5 GiB free)"
    assert [(c["status"], c["count"]) for c in dyn["statusCounts"]] == [
        ("attention", 1),
        ("stale", 1),
        ("unknown", 2),
        ("nominal", 4),
    ]

    # 2. Missing robot adapter + missing host-health.json (dynamic_health-only trial)
    t1 = parsed[1]["trials"][0]
    assert t1["simulatorRows"] == []
    d1 = t1["dynamic"]
    assert d1["robotAdapter"]["coverage"] == "none"
    assert d1["robotItems"] == []
    assert d1["hostAdapter"]["coverage"] == "none"
    assert all(r["status"] == "unknown" and r["valueText"] == "—" for r in d1["hostItems"])

    # 3. Partial clock alignment + not_checked item
    d2 = parsed[2]["trials"][0]["dynamic"]
    assert d2["hostItems"][0]["status"] == "partial"
    assert d2["hostItems"][0]["valueText"] == "22%"
    assert d2["hostItems"][0]["freshnessText"] == "—"
    assert d2["robotItems"][0]["status"] == "not_checked"
    assert d2["robotItems"][0]["label"] == "Posture upright"


def test_dynamic_health_renders_on_desktop_phone_dark_and_printable(tmp_path: Path):
    chrome = _chrome()
    if chrome is None:
        pytest.skip("Chrome or Chromium is needed to render the pages")

    results = tmp_path / "results"
    (results / "runs").mkdir(parents=True)
    rich_id = "01a25d2f-0975-7181-9e7e-78d4c5555333"
    gap_id = "01a25d2f-0975-7181-9e7e-78d4c5555444"

    _write_run_with_health(
        results=results,
        run_id=rich_id,
        trial_name="g1-mujoco-walk-hallway",
        run_verdict="PASS",
        scenario_summary="Reached the hallway goal upright in 11.4 s.",
        health_summary="Robot adapter lpl_g1 reported partial coverage (1 attention, 1 stale, 2 hardware-only unknown); host vitals covered.",
        health_details="Advisory health observations from livingproof-evaluator-health 2.2.0.",
        health_json=_sample_v220_health_json(),
        include_md_and_svg=True,
    )
    _write_run_with_health(
        results=results,
        run_id=gap_id,
        trial_name="go1-gazebo-corner-right",
        run_verdict="PASS",
        scenario_summary="Completed corner turn.",
        health_summary="No robot health adapter registered for go1; host vitals unknown.",
        health_details="Missing data is reported as unknown / not checked, never as healthy.",
        health_json=_sample_v220_missing_adapter_health_json(),
        include_md_and_svg=False,
    )

    rebuild_index(results)
    check_conformance(results)
    report = tmp_path / "report"
    assemble(results, report)
    subprocess.run([str(PRERENDER), str(report)], check=True, capture_output=True)

    handler = functools.partial(_Quiet, directory=str(report))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    screenshot_dir = os.environ.get("HEALTH_200_SCREENSHOT_DIR")
    payload: dict[str, object] = {
        "chrome": chrome,
        "base": f"http://127.0.0.1:{server.server_address[1]}/",
        "passRun": rich_id,
        "failRun": gap_id,
        "screenshotPrefix": "health-200",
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

    # 1. Rich v2.2.0 desktop light
    pl = facts["passDesktopLight"]
    assert pl["headline"] == "PASS"
    assert pl["healthCardAdvisory"] is True
    assert pl["healthCardBadge"] is None
    assert pl["hasInconclusiveBadge"] is False
    assert pl["groups"] == [
        "Robot health",
        "Host & runtime vitals",
        "Simulator observations",
    ]
    assert any("Scenario: walk-hallway@0.2.0" in c for c in pl["contextChips"])
    assert any("Robot (lpl_g1): Partial coverage" in b for b in pl["coverageBadges"])
    assert any("Host vitals: Covered" in b for b in pl["coverageBadges"])
    assert any("1 attention" in c for c in pl["statusCounts"])
    assert any("2 unknown" in c for c in pl["statusCounts"])
    # Verify host.disk formatted value and hardware-only unknown rows
    assert any("71.2% used (11.5 GiB free)" in r["value"] for r in pl["rows"])
    assert any("Hardware only" in r["metric"] and "Unknown" in r["status"] for r in pl["rows"])
    assert any("Attention" in r["status"] for r in pl["rows"])
    assert any("Stale" in r["status"] for r in pl["rows"])
    assert pl["overflowX"] is False

    # 2. Desktop dark
    pd = facts["passDesktopDark"]
    assert pd["groups"] == pl["groups"]
    assert pd["overflowX"] is False

    # 3. Phone light (390x844, zero horizontal overflow)
    pp = facts["passPhoneLight"]
    assert pp["groups"] == pl["groups"]
    assert pp["overflowX"] is False, (
        f"Phone overflow: scrollWidth={pp['scrollWidth']} > innerWidth={pp['innerWidth']}"
    )

    # 4. Missing adapter + unknown host vitals run
    gap = facts["failDesktopLight"]
    assert gap["groups"] == ["Robot health", "Host & runtime vitals"]
    assert any("no robot-specific coverage" in c.lower() for c in gap["callouts"])
    assert all("Unknown" in r["status"] for r in gap["rows"])

    # 5. Printable prerender (JS disabled!)
    pr = facts["passPrintable"]
    assert pr["scripts"] == 0
    assert pr["groups"] == pl["groups"]
    assert any("71.2% used (11.5 GiB free)" in r["value"] for r in pr["rows"])


def _dynamic_payload_with_items(items: list[dict]) -> dict:
    return {
        "dynamic_health": {
            "format": "livingproof-evaluator-health-dynamic/1",
            "advisory": True,
            "trials": [
                {
                    "behavior": {"robot": "t1", "scenario": "walk-hallway@0.2.0"},
                    "adapters": {
                        "robot": {"adapter": "lpl_t1", "coverage": "partial"},
                        "host-vitals": {"adapter": "host-vitals", "coverage": "covered"},
                    },
                    "items": items,
                }
            ],
        }
    }


# Real upright value recorded by the Booster T1 adapter (qualification run, 17.9.23).
T1_UPRIGHT_VALUE = {
    "base_height_m": 0.4208140881113863,
    "below_nominal_base_height": True,
    "configuration": "playground",
    "fall_base_height_m": 0.44,
    "fallen": True,
    "max_tilt_deg": 45.0,
    "min_base_height_m": 0.4208140881113863,
    "nominal_base_height_m": 0.67,
    "peak_tilt_deg": 100.93116454144992,
    "tilt_deg": 100.93116454144992,
    "tilted": True,
    "trial_samples_considered": 277,
}

# Real G1 upright value: peak tilt across the trial differs from the final frame.
G1_UPRIGHT_VALUE = {
    "base_height_m": 0.7374672223115238,
    "below_nominal_base_height": False,
    "configuration": "playground",
    "fall_base_height_m": 0.5,
    "fallen": False,
    "max_tilt_deg": 45.0,
    "min_base_height_m": 0.7088605207723586,
    "nominal_base_height_m": 0.73,
    "peak_tilt_deg": 6.1572205713318215,
    "tilt_deg": 2.6391646263673514,
    "tilted": False,
    "trial_samples_considered": 473,
}

T1_CONTACTS_VALUE = {
    "base_height_m": 0.4208140881113863,
    "contact_count": 5,
    "fallen_by_base_height": True,
    "floor_contact_bodies": [],
    "non_foot_floor_contacts": [],
    "non_foot_world_contacts": ["unnamed"],
    "world_contact_bodies": ["unnamed"],
    "world_contact_surfaces": ["coaming"],
}


def test_upright_object_value_shows_tilt_and_peak_tilt_without_truncation():
    recovered = dict(G1_UPRIGHT_VALUE, peak_tilt_deg=65.7, tilt_deg=3.0)
    payload = _dynamic_payload_with_items(
        [
            {
                "adapter": "lpl_t1",
                "id": "upright",
                "unit": "m",
                "status": "attention",
                "value": T1_UPRIGHT_VALUE,
            },
            {
                "adapter": "lpl_t1",
                "id": "upright",
                "unit": "m",
                "status": "nominal",
                "value": G1_UPRIGHT_VALUE,
            },
            {
                "adapter": "lpl_t1",
                "id": "upright",
                "unit": "m",
                "status": "attention",
                "value": recovered,
            },
            {
                "adapter": "lpl_t1",
                "id": "contacts",
                "unit": "count",
                "status": "attention",
                "value": T1_CONTACTS_VALUE,
            },
            {
                "adapter": "host-vitals",
                "id": "host.disk",
                "unit": "percent",
                "status": "nominal",
                "value": {"free_bytes": 89457754112, "used_percent": 42.24},
            },
            {
                "adapter": "lpl_t1",
                "id": "custom.object",
                "status": "nominal",
                "value": {
                    "zeta_flag": True,
                    "alpha": "x",
                    "beta_m": 1.5,
                    "gamma": 2,
                    "delta": 3,
                    "nested": {"a": 1},
                },
            },
        ]
    )
    dyn = _probe({"parse": [payload]})["parsed"][0]["trials"][0]["dynamic"]
    rows = {r["id"] + ":" + str(i): r for i, r in enumerate(dyn["robotItems"] + dyn["otherItems"])}
    robot = dyn["robotItems"]
    other = dyn["otherItems"]

    t1 = robot[0]
    assert t1["id"] == "upright"
    parts = [p["text"] for p in t1["valueParts"]]
    assert parts == [
        "Peak tilt 100.9° (across\u00a0trial)",
        "Final tilt 100.9° (end\u00a0of\u00a0trial)",
        "Minimum base height 0.421 m (across\u00a0trial)",
        "Final base height 0.421 m (end\u00a0of\u00a0trial)",
        "Tilted beyond limit",
        "Fallen",
        "Tilt limit 45°",
        "Fall base height 0.44 m",
        "Nominal base height 0.67 m",
        "Below nominal base height",
        "Configuration playground",
        "277 trial samples",
    ]
    assert [p["tone"] for p in t1["valueParts"]] == ["primary"] * 6 + ["secondary"] * 6
    # The old alphabetical three-key cut kept only these and dropped both tilt readings.
    assert "tilt_deg" not in t1["valueText"]
    assert "Peak tilt" in t1["valueText"] and "Final tilt" in t1["valueText"]

    g1 = robot[1]
    g1_parts = [p["text"] for p in g1["valueParts"]]
    assert "Peak tilt 6.157° (across\u00a0trial)" in g1_parts
    assert "Final tilt 2.639° (end\u00a0of\u00a0trial)" in g1_parts
    assert "Not tilted beyond limit" in g1_parts
    assert "Not fallen" in g1_parts

    rec = robot[2]
    rec_parts = [p["text"] for p in rec["valueParts"]]
    assert "Peak tilt 65.7° (across\u00a0trial)" in rec_parts
    assert "Final tilt 3° (end\u00a0of\u00a0trial)" in rec_parts

    contacts = robot[3]
    assert contacts["id"] == "contacts"
    c_parts = [p["text"] for p in contacts["valueParts"]]
    assert c_parts[:3] == [
        "5 contacts",
        "Non-foot world contacts: unnamed",
        "Fallen by base height",
    ]
    assert "World contact surfaces: coaming" in c_parts
    assert "Floor contact bodies: none" in c_parts

    disk = dyn["hostItems"][0]
    assert disk["id"] == "host.disk"
    assert disk["valueText"] == "42.24% used (83.31 GiB free)"
    assert disk["valueParts"] is None

    # Generic objects: every field is kept, measured numbers first.
    generic = next(r for r in robot + other if r["id"] == "custom.object")
    assert [p["text"] for p in generic["valueParts"]] == [
        "beta 1.5 m",
        "gamma 2",
        "delta 3",
        "zeta flag: yes",
        "alpha: x",
        "nested: a 1",
    ]
    assert rows  # parsed rows are addressable


def test_robot_health_group_labels_itself_as_a_trial_summary(tmp_path: Path):
    chrome = _chrome()
    if chrome is None:
        pytest.skip("Chrome or Chromium is needed to render the pages")
    results = tmp_path / "results"
    (results / "runs").mkdir(parents=True)
    run_id = "01a25d2f-0975-7181-9e7e-78d4c5555555"
    payload = _dynamic_payload_with_items(
        [
            {
                "adapter": "lpl_t1",
                "id": "upright",
                "unit": "m",
                "status": "nominal",
                "value": G1_UPRIGHT_VALUE,
            },
            {
                "adapter": "host-vitals",
                "id": "host.disk",
                "unit": "percent",
                "status": "nominal",
                "value": {"free_bytes": 89457754112, "used_percent": 42.24},
            },
        ]
    )
    _write_run_with_health(
        results=results,
        run_id=run_id,
        trial_name="g1-mujoco-walk-hallway",
        run_verdict="PASS",
        scenario_summary="Reached the hallway goal upright in 11.4 s.",
        health_summary="Robot adapter lpl_g1 reported partial coverage.",
        health_details="Advisory health observations.",
        health_json=payload,
        include_md_and_svg=False,
    )
    rebuild_index(results)
    check_conformance(results)
    report = tmp_path / "report"
    assemble(results, report)
    subprocess.run([str(PRERENDER), str(report)], check=True, capture_output=True)

    probe = tmp_path / "probe.mjs"
    probe.write_text(
        """
import { openChrome } from "__CDP__";
const input = JSON.parse(process.argv[2]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const facts = () => {
  const groups = [...document.querySelectorAll(".health-group")];
  const robot = groups.find((g) => (g.querySelector(".health-group-heading")?.textContent || "") === "Robot health");
  const host = groups.find((g) => (g.querySelector(".health-group-heading")?.textContent || "") === "Host & runtime vitals");
  const upright = [...(robot?.querySelectorAll(".health-row") || [])].find(
    (tr) => tr.querySelector(".health-item-label")?.textContent === "Upright",
  );
  return {
    notes: [...(robot?.querySelectorAll(".health-scope-note") || [])].map((n) => n.textContent),
    hostNotes: [...(host?.querySelectorAll(".health-scope-note") || [])].map((n) => n.textContent),
    parts: [...(upright?.querySelectorAll(".health-value-part") || [])].map((p) => p.textContent),
    secondary: [...(upright?.querySelectorAll(".health-value-part.is-secondary") || [])].length,
    overflowX: document.documentElement.scrollWidth > window.innerWidth,
  };
};
const out = {};
const live = await openChrome(input.chrome, { timeoutMs: 120000 });
try {
  await live.page("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false });
  await live.goto(input.base + "index.html#run=" + input.run + "&evaluator=livingproof-health");
  for (let i = 0; i < 150 && !(await live.evaluate("document.querySelector('.health-panel') !== null")); i++) await sleep(120);
  await sleep(300);
  out.desktop = await live.evaluate("(" + facts.toString() + ")()");
  await live.page("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await sleep(300);
  out.phone = await live.evaluate("(" + facts.toString() + ")()");
} finally {
  await live.close();
}
const plain = await openChrome(input.chrome, { javascript: false, timeoutMs: 120000 });
try {
  await plain.goto(input.base + "print/" + input.run + "/");
  await sleep(400);
  out.printable = await plain.evaluate("(" + facts.toString() + ")()");
} finally {
  await plain.close();
}
process.stdout.write(JSON.stringify(out));
""".replace("__CDP__", (ROOT / "tools" / "printable" / "cdp.mjs").as_uri()),
        encoding="utf-8",
    )

    handler = functools.partial(_Quiet, directory=str(report))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        done = subprocess.run(
            [
                "node",
                str(probe),
                json.dumps(
                    {
                        "chrome": chrome,
                        "base": f"http://127.0.0.1:{server.server_address[1]}/",
                        "run": run_id,
                    }
                ),
            ],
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
    label = (
        "Trial summary: peak and minimum readings are the worst across the whole trial; "
        "final readings are the end of the trial."
    )
    for view in ("desktop", "phone", "printable"):
        assert label in facts[view]["notes"], view
        assert "Peak tilt 6.157° (across\u00a0trial)" in facts[view]["parts"], view
        assert "Final tilt 2.639° (end\u00a0of\u00a0trial)" in facts[view]["parts"], view
        assert facts[view]["secondary"] == 6, view
        assert facts[view]["overflowX"] is False, view
        assert not any("Trial summary" in n for n in facts[view]["hostNotes"]), view
