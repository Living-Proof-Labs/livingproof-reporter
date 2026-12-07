# SPDX-License-Identifier: Apache-2.0
"""Clean wheel installation test: entry point, help, and serving the local fixture."""

import json
import os
import re
import shutil
import subprocess
import sys
import venv
from pathlib import Path
from urllib.request import urlopen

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


def test_clean_wheel_install_exposes_entry_point_help_and_serve(tmp_path):
    wheels_dir = tmp_path / "wheels"
    wheels_dir.mkdir()
    _run(
        [sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", wheels_dir, ROOT],
        ROOT,
    )

    env_dir = tmp_path / "clean-env"
    venv.create(env_dir, with_pip=True)
    bin_dir = env_dir / ("Scripts" if os.name == "nt" else "bin")
    python = bin_dir / "python"

    reporter_wheel = next(wheels_dir.glob("livingproof_reporter-*.whl"))
    _run([python, "-m", "pip", "install", "--no-deps", "--no-index", reporter_wheel], tmp_path)

    import click as host_click

    click_src = Path(host_click.__file__).resolve().parent
    site_packages = Path(
        _run(
            [python, "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
            tmp_path,
        ).strip()
    )
    shutil.copytree(click_src, site_packages / "click", dirs_exist_ok=True)

    ep_check = _run(
        [
            python,
            "-c",
            (
                "from importlib.metadata import entry_points; "
                "import click; "
                "eps = [e for e in entry_points(group='livingproof.commands') if e.name == 'report']; "
                "assert len(eps) == 1, eps; "
                "assert not list(entry_points(group='livingproof.capability.commands')); "
                "cmd = eps[0].load(); "
                "assert isinstance(cmd, click.Group), type(cmd); "
                "print('ENTRY_POINT_OK')"
            ),
        ],
        tmp_path,
    )
    assert "ENTRY_POINT_OK" in ep_check

    cli = bin_dir / "livingproof-reporter"
    assert "serve" in _run([cli, "--help"], tmp_path)
    assert "--results-dir" in _run([cli, "serve", "--help"], tmp_path)

    proc = subprocess.Popen(
        [
            str(cli),
            "serve",
            "--results-dir",
            str(ROOT / "fixtures/local"),
            "--port",
            "0",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        line = proc.stdout.readline()
        match = re.search(r"http://127\.0\.0\.1:(\d+)/", line)
        assert match, f"Unexpected serve output: {line!r}"
        base = f"http://127.0.0.1:{match.group(1)}"
        assert "<title>Living Proof Verification Report</title>" in urlopen(
            f"{base}/"
        ).read().decode("utf-8")
        index = json.loads(urlopen(f"{base}/index.json").read().decode("utf-8"))
        assert index["runs"][0]["id"] == "01a24dff-cd13-73cb-8d89-83c148deaabc"
    finally:
        proc.terminate()
        proc.wait(timeout=5)
