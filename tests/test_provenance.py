# SPDX-License-Identifier: Apache-2.0
"""The Provenance section lists fields the saved run.json already stores."""

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "provenance_probe.mjs"
STATIC = ROOT / "src" / "livingproof_reporter" / "static"
G1 = (
    ROOT
    / "fixtures"
    / "design"
    / "g1-hallway"
    / "runs"
    / "01a25f2c-0fd3-7286-9922-c10e236e02be"
    / "run.json"
)
LOCAL = ROOT / "fixtures" / "local" / "runs" / "01a24dff-cd13-73cb-8d89-83c148deaabc" / "run.json"
DIGEST = "8ffb632d466022b02f50907935014b277584024a10b437d5ddbe66169208dde8"
SYSTEM_DIGEST = "7445bea21dcbc5dd2a3432de689475a542414141bf84dbbf9ea87514999c5e01"

pytestmark = pytest.mark.usefixtures("node")


def _rows(provenance: object) -> list[dict[str, str | None]]:
    done = subprocess.run(
        ["node", "--experimental-strip-types", str(PROBE)],
        input=json.dumps({"provenance": provenance}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    rows = json.loads(done.stdout)["rows"]
    assert isinstance(rows, list)
    return rows


def _provenance(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))["provenance"]


def test_g1_hallway_shows_the_stored_provenance_and_keeps_nulls():
    rows = _rows(_provenance(G1))
    assert rows == [
        {"label": "Verifier Version", "value": "11.3.4"},
        {"label": "Config Ref", "value": "verifier.json"},
        {"label": "Config Digest", "value": DIGEST},
        {"label": "Commit", "value": None},
        {"label": "Completed At", "value": "2026-12-10T08:57:33Z"},
        {"label": "CI Run", "value": None},
    ]
    rendered = json.dumps(rows)
    assert "Simulator" not in rendered
    assert "Scenario" not in rendered


def test_the_local_fixture_omits_fields_it_does_not_store():
    rows = _rows(_provenance(LOCAL))
    assert rows == [
        {"label": "Verifier Version", "value": "9.0.0"},
        {"label": "Config Ref", "value": "config.json"},
        {"label": "Commit", "value": "0000000000000000000000000000000000000000"},
        {"label": "Completed At", "value": "2026-12-07T00:55:39Z"},
        {"label": "CI Run", "value": None},
    ]
    rendered = json.dumps(rows)
    assert "Config Digest" not in rendered
    assert "Simulator" not in rendered


@pytest.mark.parametrize(
    ("case", "completed"),
    [
        ("pass", "2026-12-09T23:41:33Z"),
        ("fail", "2026-12-09T23:41:35Z"),
        ("advisory", "2026-12-09T23:41:33Z"),
    ],
)
def test_system_test_runs_show_the_stored_simulator(case: str, completed: str):
    store = ROOT / "fixtures" / "system-test" / case
    index = json.loads((store / "index.json").read_text(encoding="utf-8"))
    run = json.loads((store / index["runs"][0]["manifest"]).read_text(encoding="utf-8"))
    rows = _rows(run["provenance"])
    assert rows == [
        {"label": "Verifier Version", "value": "11.3.4"},
        {"label": "Config Ref", "value": "config.json"},
        {"label": "Config Digest", "value": SYSTEM_DIGEST},
        {"label": "Commit", "value": None},
        {"label": "Completed At", "value": completed},
        {"label": "CI Run", "value": None},
        {"label": "Simulator", "value": "mock"},
        {"label": "Simulator Distribution", "value": "livingproof-sim"},
        {"label": "Simulator Version", "value": "1.2.1"},
        {"label": "Simulator Entry Point", "value": "livingproof_sim.contract:FakeSimulator"},
    ]


def test_a_stored_null_stays_and_an_absent_field_is_omitted():
    rows = _rows(
        {
            "verifier_version": "1",
            "commit": None,
            "completed_at": "2026-12-10T00:00:00Z",
            "ci_run_url": None,
            "config_sha256": None,
            "simulator": {"name": "mock", "entry_point": None},
            "robot": {"model": "not a name"},
        }
    )
    assert rows == [
        {"label": "Verifier Version", "value": "1"},
        {"label": "Config Digest", "value": None},
        {"label": "Commit", "value": None},
        {"label": "Completed At", "value": "2026-12-10T00:00:00Z"},
        {"label": "CI Run", "value": None},
        {"label": "Simulator", "value": "mock"},
        {"label": "Simulator Entry Point", "value": None},
    ]
    rendered = json.dumps(rows)
    assert "Config Ref" not in rendered
    assert "Simulator Distribution" not in rendered
    assert "Simulator Version" not in rendered
    assert "Robot" not in rendered


def test_a_null_simulator_stays_visible_and_a_missing_one_does_not():
    assert _rows({"simulator": None}) == [
        {"label": "Verifier Version", "value": None},
        {"label": "Commit", "value": None},
        {"label": "Completed At", "value": None},
        {"label": "Simulator", "value": None},
    ]
    assert [row["label"] for row in _rows({})] == [
        "Verifier Version",
        "Commit",
        "Completed At",
    ]
    assert _rows({"simulator": "mock"}) == [
        {"label": "Verifier Version", "value": None},
        {"label": "Commit", "value": None},
        {"label": "Completed At", "value": None},
    ]


def test_the_shipped_page_draws_provenance_with_text_content():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    source = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    helper = (ROOT / "viewer" / "src" / "provenance.ts").read_text(encoding="utf-8")
    style = (STATIC / "style.css").read_text(encoding="utf-8")
    css = (ROOT / "viewer" / "style.css").read_text(encoding="utf-8")
    assert 'collapsedCard("Provenance", "provenance")' in source
    assert "provenanceRows" in source
    assert 'addRow(provenanceTable, "Run ID"' in source
    assert 'addRow(provenanceTable, "Format", run.format)' in source
    assert 'addRow(table, "Completed At"' not in source
    detail_at = source.index("function renderRunDetail")
    detail = source[detail_at : source.index("function loadRun", detail_at)]
    assert 'sectionCard("Summary")' in detail
    assert detail.index('sectionCard("Summary")') < detail.index('collapsedCard("Provenance"')
    assert 'sectionCard("Evaluators")' not in detail
    assert "renderEvaluators" in detail
    for text in (app, source):
        assert "textContent" in text
        assert "innerHTML" not in text
    for text in (app, helper):
        assert "Config Digest" in text
        assert "CI Run" in text
        assert "Simulator Entry Point" in text
    block = (
        ".meta-table {\n"
        "  width: 100%;\n"
        "  max-width: 100%;\n"
        "  border-collapse: collapse;\n"
        "  margin: 0.75rem 0 1.25rem;\n"
        "  table-layout: fixed;\n"
        "}"
    )
    wrap = (
        ".meta-table th,\n"
        ".meta-table td {\n"
        "  text-align: left;\n"
        "  padding: 0.4rem 0.5rem;\n"
        "  border-bottom: 1px solid var(--border);\n"
        "  vertical-align: top;\n"
        "  overflow-wrap: anywhere;\n"
        "}"
    )
    assert block in css
    assert wrap in css
    assert ".meta-table{" in style
    assert ".meta-table th,.meta-table td{" in style
    assert "overflow-wrap:anywhere" in style


def test_a_stored_robot_name_shows_before_the_simulator_and_an_absent_one_does_not():
    rows = _rows(
        {
            "verifier_version": "1",
            "commit": None,
            "completed_at": "2026-12-10T00:00:00Z",
            "robot": {"name": "g1"},
            "simulator": {"name": "mujoco"},
        }
    )
    assert rows == [
        {"label": "Verifier Version", "value": "1"},
        {"label": "Commit", "value": None},
        {"label": "Completed At", "value": "2026-12-10T00:00:00Z"},
        {"label": "Robot", "value": "g1"},
        {"label": "Simulator", "value": "mujoco"},
    ]
    for stored in ({}, {"robot": {}}, {"robot": {"name": 7}}, {"robot": "g1"}):
        assert "Robot" not in json.dumps(_rows(stored))
    assert _rows({"robot": None})[-1] == {"label": "Robot", "value": None}


def test_installed_packages_show_name_version_wheel_and_sha256_after_simulator():
    burger_sha = "ef91451a0b48687941801578f4d3ee0c1f269e63d88b387f88af5dd5e9c710a5"
    rows = _rows(
        {
            "verifier_version": "20.22.9",
            "commit": "7e9ff620ebbc665b2e153b2fde9d010ff7023e8d",
            "completed_at": "2026-12-31T06:00:00Z",
            "robot": {"name": "robotis-burger"},
            "simulator": {"name": "mujoco"},
            "installed_packages": [
                {
                    "name": "robotis-burger",
                    "version": "0.1.0",
                    "wheel": "livingproof_robotis_burger-0.1.0-py3-none-any.whl",
                    "sha256": burger_sha,
                }
            ],
        }
    )
    assert rows == [
        {"label": "Verifier Version", "value": "20.22.9"},
        {"label": "Commit", "value": "7e9ff620ebbc665b2e153b2fde9d010ff7023e8d"},
        {"label": "Completed At", "value": "2026-12-31T06:00:00Z"},
        {"label": "Robot", "value": "robotis-burger"},
        {"label": "Simulator", "value": "mujoco"},
        {"label": "Installed Package", "value": "robotis-burger 0.1.0"},
        {
            "label": "Installed Wheel",
            "value": "livingproof_robotis_burger-0.1.0-py3-none-any.whl",
        },
        {"label": "Installed Wheel Digest", "value": burger_sha},
    ]


def test_multiple_installed_packages_are_numbered_and_malformed_entries_are_ignored():
    sha_a = "1111111111111111111111111111111111111111111111111111111111111111"
    sha_b = "2222222222222222222222222222222222222222222222222222222222222222"
    rows = _rows(
        {
            "installed_packages": [
                {
                    "name": "robotis-burger",
                    "version": "0.1.0",
                    "wheel": "livingproof_robotis_burger-0.1.0-py3-none-any.whl",
                    "sha256": sha_a,
                },
                "ignored",
                {},
                {
                    "name": "extra-robot",
                    "version": "2.0.0",
                    "wheel": "extra_robot-2.0.0-py3-none-any.whl",
                    "sha256": sha_b,
                },
            ]
        }
    )
    assert rows[3:] == [
        {"label": "Installed Package 1", "value": "robotis-burger 0.1.0"},
        {
            "label": "Installed Wheel 1",
            "value": "livingproof_robotis_burger-0.1.0-py3-none-any.whl",
        },
        {"label": "Installed Wheel 1 Digest", "value": sha_a},
        {"label": "Installed Package 2", "value": "extra-robot 2.0.0"},
        {"label": "Installed Wheel 2", "value": "extra_robot-2.0.0-py3-none-any.whl"},
        {"label": "Installed Wheel 2 Digest", "value": sha_b},
    ]

    # A stray non-object alongside one valid entry does not number that entry.
    lone = _rows(
        {
            "installed_packages": [
                "ignored",
                {
                    "name": "robotis-burger",
                    "version": "0.1.0",
                    "wheel": "livingproof_robotis_burger-0.1.0-py3-none-any.whl",
                    "sha256": sha_a,
                },
            ]
        }
    )
    assert lone[3:] == [
        {"label": "Installed Package", "value": "robotis-burger 0.1.0"},
        {
            "label": "Installed Wheel",
            "value": "livingproof_robotis_burger-0.1.0-py3-none-any.whl",
        },
        {"label": "Installed Wheel Digest", "value": sha_a},
    ]

    for bad in (
        {"installed_packages": None},
        {"installed_packages": []},
        {"installed_packages": "not-a-list"},
        {"installed_packages": [{"other": "value"}]},
        {"installed_packages": [{"name": 7, "version": 8, "wheel": 9, "sha256": 10}]},
    ):
        assert "Installed" not in json.dumps(_rows(bad))

    partial = _rows(
        {
            "installed_packages": [
                {"name": "only-name"},
                {"version": "1.2.3"},
                {"name": "with-null-version", "version": None},
                {"name": None, "version": None},
            ]
        }
    )
    assert partial[3:] == [
        {"label": "Installed Package 1", "value": "only-name"},
        {"label": "Installed Package 2", "value": "1.2.3"},
        {"label": "Installed Package 3", "value": "with-null-version"},
        {"label": "Installed Package 4", "value": None},
    ]


def test_shipped_page_renders_installed_wheel_and_digest_copy_button(tmp_path):
    import os
    import re
    import shutil
    import tempfile
    import threading

    from livingproof_reporter.server import create_server

    app = (STATIC / "app.js").read_text(encoding="utf-8")
    source = (ROOT / "viewer" / "src" / "app.ts").read_text(encoding="utf-8")
    assert "Installed Wheel" in app
    assert "Installed Wheel" in source
    assert "Installed Package" in app

    chrome = next(
        (
            found
            for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
            if (found := shutil.which(name))
        ),
        None,
    )
    if chrome is None:
        if os.environ.get("CI") == "true":
            pytest.fail("Chrome or Chromium is needed to render the viewer")
        pytest.skip("Chrome or Chromium is needed to render the viewer")

    burger_wheel = "livingproof_robotis_burger-0.1.0-py3-none-any.whl"
    burger_sha = "ef91451a0b48687941801578f4d3ee0c1f269e63d88b387f88af5dd5e9c710a5"
    extra_wheel = "extra_pkg-2.0.0-py3-none-any.whl"
    extra_sha = "2222222222222222222222222222222222222222222222222222222222222222"
    results = tmp_path / "results"
    shutil.copytree(ROOT / "fixtures" / "local", results)
    run_path = next(results.glob("runs/*/run.json"))
    run = json.loads(run_path.read_text(encoding="utf-8"))
    run["provenance"]["installed_packages"] = [
        {
            "name": "robotis-burger",
            "version": "0.1.0",
            "wheel": burger_wheel,
            "sha256": burger_sha,
        },
        {
            "name": "extra-pkg",
            "version": "2.0.0",
            "wheel": extra_wheel,
            "sha256": extra_sha,
        },
    ]
    run_path.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")

    server = create_server(results, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = tempfile.mkdtemp(prefix="reporter-chrome-")
    try:
        done = subprocess.run(
            ["node", str(ROOT / "tests" / "visible_probe.mjs")],
            input=json.dumps(
                {
                    "chrome": chrome,
                    "profile": profile,
                    "base": f"http://127.0.0.1:{server.server_address[1]}/",
                }
            ),
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile, ignore_errors=True)

    assert done.returncode == 0, done.stderr
    view = json.loads(done.stdout)
    assert "Installed Package 1" in view["provenanceRows"]
    assert "Installed Wheel 1" in view["provenanceRows"]
    assert "Installed Wheel 1 Digest" in view["provenanceRows"]
    assert "Installed Package 2" in view["provenanceRows"]
    assert "Installed Wheel 2" in view["provenanceRows"]
    assert "Installed Wheel 2 Digest" in view["provenanceRows"]
    assert "robotis-burger 0.1.0" in view["withProvenance"]
    assert burger_wheel in view["withProvenance"]
    assert burger_sha[:8] in view["withProvenance"]
    assert extra_wheel in view["withProvenance"]
    assert extra_sha[:8] in view["withProvenance"]
    for text in (view["rest"], *view["evaluators"]):
        assert not re.search(r"[0-9a-fA-F]{64}", text)
    copy_labels = [item["label"] for item in view["copy"]]
    assert "Copy installed wheel 1 digest" in copy_labels
    assert "Copy installed wheel 2 digest" in copy_labels
    assert len(copy_labels) == len(set(copy_labels))
    assert all(item["siblings"] == 1 for item in view["copy"])
