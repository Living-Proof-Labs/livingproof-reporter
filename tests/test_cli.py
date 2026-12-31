# SPDX-License-Identifier: Apache-2.0
"""CLI contract tests for livingproof-reporter."""

import tomllib
from importlib import metadata
from pathlib import Path

from click.testing import CliRunner
from packaging.requirements import Requirement

from livingproof_reporter.cli import report


def test_report_help_exposes_serve_and_assemble():
    runner = CliRunner()
    result = runner.invoke(report, ["--help"])
    assert result.exit_code == 0
    assert "serve" in result.output
    assert "assemble" in result.output
    assert list(report.commands) == ["serve", "assemble", "versioned", "enforce-site-size"]


def test_report_serve_help():
    runner = CliRunner()
    result = runner.invoke(report, ["serve", "--help"])
    assert result.exit_code == 0
    assert "--results-dir" in result.output
    assert "--host" in result.output
    assert "--port" in result.output


def test_report_version():
    runner = CliRunner()
    result = runner.invoke(report, ["--version"])
    assert result.exit_code == 0
    assert "livingproof-reporter" in result.output


def test_refuses_non_loopback_host(tmp_path):
    result = CliRunner().invoke(
        report, ["serve", "--results-dir", str(tmp_path), "--host", "0.0.0.0"]
    )
    assert result.exit_code == 1
    assert "non-loopback" in result.output


def test_does_not_depend_on_umbrella_cli():
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    deps = data["project"]["dependencies"]
    assert not any(Requirement(dep).name == "livingproof" for dep in deps)
    requires = metadata.requires("livingproof-reporter") or []
    assert not any(req.startswith("livingproof ") or req == "livingproof" for req in requires)
