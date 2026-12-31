# SPDX-License-Identifier: Apache-2.0
"""Clean wheel installation test: dependencies at their declared floors, entry point, assembling and serving a run."""

import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from urllib.request import urlopen

from livingproof_results import GOLDEN_RUN_ID, copy_golden
from packaging.requirements import Requirement
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]


def _run(args, cwd, expected=0):
    result = subprocess.run(
        [str(a) for a in args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == expected, (
        f"Command {args} exited {result.returncode} (expected {expected}):\n"
        f"{result.stdout}\n{result.stderr}"
    )
    return result.stdout + result.stderr


def _declared_requirements(wheel: Path) -> list[Requirement]:
    """Every Requires-Dist of the wheel that applies to this interpreter, from its own METADATA."""
    with zipfile.ZipFile(wheel) as archive:
        meta = next(n for n in archive.namelist() if n.endswith(".dist-info/METADATA"))
        lines = archive.read(meta).decode("utf-8").splitlines()
    requirements = [
        Requirement(line.split(":", 1)[1].strip())
        for line in lines
        if line.startswith("Requires-Dist:")
    ]
    return [r for r in requirements if r.marker is None or r.marker.evaluate({"extra": ""})]


def _floor(requirement: Requirement) -> Version:
    (spec,) = [s for s in requirement.specifier if s.operator == ">="]
    return Version(spec.version)


def test_clean_wheel_install_pulls_every_dependency_at_its_floor_and_serves_the_schema(tmp_path):
    wheels_dir = tmp_path / "wheels"
    wheels_dir.mkdir()
    _run(
        [sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", wheels_dir, ROOT],
        ROOT,
    )
    reporter_wheel = next(wheels_dir.glob("livingproof_reporter-*.whl"))

    env_dir = tmp_path / "clean-env"
    _run(["uv", "venv", "--python", sys.executable, env_dir], tmp_path)
    bin_dir = env_dir / ("Scripts" if os.name == "nt" else "bin")
    python = bin_dir / "python"
    # The wheel's own dependency specs are passed as direct requirements, so lowest-direct
    # resolves each of them to its floor rather than to whatever is newest on the index.
    requirements = _declared_requirements(reporter_wheel)
    assert {r.name for r in requirements} >= {"click", "livingproof-results"}
    _run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            python,
            "--no-cache",
            "--resolution",
            "lowest-direct",
            reporter_wheel,
            *(str(r) for r in requirements),
        ],
        tmp_path,
    )

    for requirement in requirements:
        installed = _run(
            [
                python,
                "-c",
                f"from importlib.metadata import version; print(version({requirement.name!r}))",
            ],
            tmp_path,
        ).strip()
        assert Version(installed) == _floor(requirement), requirement.name

    schema_file = tmp_path / "installed-schema.json"
    probe = (
        "import sys; from livingproof_results import schema_text; "
        "open(sys.argv[1], 'wb').write(schema_text().encode('utf-8'))"
    )
    _run([python, "-c", probe, schema_file], tmp_path)

    # At the declared livingproof-results floor, assemble must accept a run.json that records
    # the image the run ran in (provenance.image, added in results 3.1.0).
    digest = "sha256:" + "0123456789abcdef" * 4
    image = {
        "version": "12.1.0",
        "ref": f"ghcr.io/living-proof-labs/livingproof:12.1.0@{digest}",
        "digest": digest,
    }
    with_image = copy_golden(tmp_path / "with-image")
    manifest = with_image / "runs" / GOLDEN_RUN_ID / "run.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["provenance"]["image"] = image
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    with_image_out = tmp_path / "with-image-out"
    _run(
        [
            bin_dir / "livingproof-reporter",
            "assemble",
            "--results-dir",
            with_image,
            "--output",
            with_image_out,
        ],
        tmp_path,
    )
    assembled = with_image_out / "runs" / GOLDEN_RUN_ID / "run.json"
    assert json.loads(assembled.read_text(encoding="utf-8"))["provenance"]["image"] == image

    ep_check = _run(
        [
            python,
            "-I",
            "-c",
            (
                "import json; from importlib.metadata import entry_points; "
                "import click; "
                "eps = [e for e in entry_points(group='livingproof.commands') if e.name == 'report']; "
                "assert len(eps) == 1, eps; "
                "assert not list(entry_points(group='livingproof.capability.commands')); "
                "cmd = eps[0].load(); "
                "assert isinstance(cmd, click.Group), type(cmd); "
                "print('ENTRY_POINT_OK ' + json.dumps(sorted(cmd.commands)))"
            ),
        ],
        tmp_path,
    )
    from livingproof_reporter.cli import report as source_report

    marker = next(line for line in ep_check.splitlines() if line.startswith("ENTRY_POINT_OK "))
    installed_commands = json.loads(marker.removeprefix("ENTRY_POINT_OK "))
    assert installed_commands == sorted(source_report.commands)
    assert {"assemble", "serve", "versioned"} <= set(installed_commands)

    installed_cli = bin_dir / "livingproof-reporter"
    root_help = _run([installed_cli, "--help"], tmp_path)
    for command_name in installed_commands:
        assert command_name in root_help
        assert "Usage:" in _run([installed_cli, command_name, "--help"], tmp_path)

    versioned_site = tmp_path / "installed-versioned"
    _run(
        [
            installed_cli,
            "versioned",
            "--version",
            "1.0.0",
            "--viewer-dir",
            with_image_out,
            "--output",
            versioned_site / "reports",
        ],
        tmp_path,
    )
    versioned_manifest = versioned_site / "reports" / "1.0.0" / "runs" / GOLDEN_RUN_ID / "run.json"
    assert json.loads(versioned_manifest.read_text(encoding="utf-8")) == data

    cli = bin_dir / "livingproof-reporter"
    assert "serve" in _run([cli, "--help"], tmp_path)
    assert "assemble" in _run([cli, "--help"], tmp_path)
    assert "--results-dir" in _run([cli, "serve", "--help"], tmp_path)
    assert "--results-dir" in _run([cli, "assemble", "--help"], tmp_path)
    assert "--output" in _run([cli, "assemble", "--help"], tmp_path)

    # At the declared livingproof-results floor, assemble must already refuse a run.json
    # artifact role outside the closed results 3 list. Results 2.x accepted it, so this
    # fails when the floor drops below 3.0.0.
    accepted = tmp_path / "accepted"
    shutil.copytree(ROOT / "fixtures/local", accepted)
    _run(
        [cli, "assemble", "--results-dir", accepted, "--output", tmp_path / "accepted-out"],
        tmp_path,
    )
    refused = tmp_path / "refused"
    shutil.copytree(ROOT / "fixtures/local", refused)
    (manifest,) = refused.glob("runs/*/run.json")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["artifacts"][0]["role"] = "trial"
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    refused_out = tmp_path / "refused-out"
    output = _run(
        [cli, "assemble", "--results-dir", refused, "--output", refused_out], tmp_path, expected=1
    )
    assert "artifacts/0/role" in output
    assert not refused_out.exists()

    proc = subprocess.Popen(
        [str(cli), "serve", "--results-dir", str(ROOT / "fixtures/local"), "--port", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        line = proc.stdout.readline()
        match = re.search(r"http://127\.0\.0\.1:(\d+)/", line)
        assert match, f"Unexpected serve output: {line!r}"
        base = f"http://127.0.0.1:{match.group(1)}"
        assert "<title>Living Proof Labs capability report</title>" in urlopen(
            f"{base}/"
        ).read().decode("utf-8")
        index = json.loads(urlopen(f"{base}/index.json").read().decode("utf-8"))
        entry = index["runs"][0]
        assert entry["id"] == "01a24dff-cd13-73cb-8d89-83c148deaabc"
        run = json.loads(urlopen(f"{base}/{entry['manifest']}").read().decode("utf-8"))
        assert run["id"] == entry["id"]
        # The viewer's schema is byte-identical to the file in the installed results package.
        assert urlopen(f"{base}/run.schema.json").read() == schema_file.read_bytes()
    finally:
        proc.terminate()
        proc.wait(timeout=5)
