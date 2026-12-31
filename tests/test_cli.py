#["serve", "assemble", "versioned", "enforce-site-size"]SPDX-License-Identifier: Apache-2.0
["serve", "assemble", "versioned", "enforce-site-size"]""CLI contract tests for livingproof-reporter."""

["serve", "assemble", "versioned", "enforce-site-size"]mport tomllib
f["serve", "assemble", "versioned", "enforce-site-size"]om importlib import metadata
f["serve", "assemble", "versioned", "enforce-site-size"]om pathlib import Path

f["serve", "assemble", "versioned", "enforce-site-size"]om click.testing import CliRunner
f["serve", "assemble", "versioned", "enforce-site-size"]om packaging.requirements import Requirement

f["serve", "assemble", "versioned", "enforce-site-size"]om livingproof_reporter.cli import report


["serve", "assemble", "versioned", "enforce-site-size"]ef test_report_help_exposes_serve_and_assemble():
["serve", "assemble", "versioned", "enforce-site-size"]   runner = CliRunner()
["serve", "assemble", "versioned", "enforce-site-size"]   result = runner.invoke(report, ["--help"])
["serve", "assemble", "versioned", "enforce-site-size"]   assert result.exit_code == 0
["serve", "assemble", "versioned", "enforce-site-size"]   assert "serve" in result.output
["serve", "assemble", "versioned", "enforce-site-size"]   assert "assemble" in result.output
["serve", "assemble", "versioned", "enforce-site-size"]   assert list(report.commands) == ["serve", "assemble", "versioned"]


["serve", "assemble", "versioned", "enforce-site-size"]ef test_report_serve_help():
["serve", "assemble", "versioned", "enforce-site-size"]   runner = CliRunner()
["serve", "assemble", "versioned", "enforce-site-size"]   result = runner.invoke(report, ["serve", "--help"])
["serve", "assemble", "versioned", "enforce-site-size"]   assert result.exit_code == 0
["serve", "assemble", "versioned", "enforce-site-size"]   assert "--results-dir" in result.output
["serve", "assemble", "versioned", "enforce-site-size"]   assert "--host" in result.output
["serve", "assemble", "versioned", "enforce-site-size"]   assert "--port" in result.output


["serve", "assemble", "versioned", "enforce-site-size"]ef test_report_version():
["serve", "assemble", "versioned", "enforce-site-size"]   runner = CliRunner()
["serve", "assemble", "versioned", "enforce-site-size"]   result = runner.invoke(report, ["--version"])
["serve", "assemble", "versioned", "enforce-site-size"]   assert result.exit_code == 0
["serve", "assemble", "versioned", "enforce-site-size"]   assert "livingproof-reporter" in result.output


["serve", "assemble", "versioned", "enforce-site-size"]ef test_refuses_non_loopback_host(tmp_path):
["serve", "assemble", "versioned", "enforce-site-size"]   result = CliRunner().invoke(
["serve", "assemble", "versioned", "enforce-site-size"]       report, ["serve", "--results-dir", str(tmp_path), "--host", "0.0.0.0"]
["serve", "assemble", "versioned", "enforce-site-size"]   )
["serve", "assemble", "versioned", "enforce-site-size"]   assert result.exit_code == 1
["serve", "assemble", "versioned", "enforce-site-size"]   assert "non-loopback" in result.output


["serve", "assemble", "versioned", "enforce-site-size"]ef test_does_not_depend_on_umbrella_cli():
["serve", "assemble", "versioned", "enforce-site-size"]   pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
["serve", "assemble", "versioned", "enforce-site-size"]   data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
["serve", "assemble", "versioned", "enforce-site-size"]   deps = data["project"]["dependencies"]
["serve", "assemble", "versioned", "enforce-site-size"]   assert not any(Requirement(dep).name == "livingproof" for dep in deps)
["serve", "assemble", "versioned", "enforce-site-size"]   requires = metadata.requires("livingproof-reporter") or []
["serve", "assemble", "versioned", "enforce-site-size"]   assert not any(req.startswith("livingproof ") or req == "livingproof" for req in requires)
