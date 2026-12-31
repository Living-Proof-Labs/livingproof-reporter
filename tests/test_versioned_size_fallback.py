# SPDX-License-Identifier: Apache-2.0
"""The size budget keeps protected and newest versions and drops older ones."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner
from livingproof_results import copy_golden

from livingproof_reporter.assemble import assemble
from livingproof_reporter.cli import report
from test_versioned_workflows import read, snapshot

MB = 1_000_000


@pytest.fixture
def history(tmp_path: Path):
    source = Path(copy_golden(tmp_path / "source"))
    viewer = tmp_path / "viewer"
    assemble(source, viewer)
    previous = None
    for number, version in enumerate(["1.0.0", "1.1.0", "1.2.0", "1.3.0"]):
        site = tmp_path / f"history-{number}"
        args = [
            "versioned",
            "--version",
            version,
            "--viewer-dir",
            str(viewer),
            "--output",
            str(site / "reports"),
        ]
        if previous is not None:
            args += ["--previous-dir", str(previous / "reports")]
        result = CliRunner().invoke(report, args)
        assert result.exit_code == 0, result.output
        previous = site
    assert previous is not None
    return viewer, previous


def total(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def publish(tmp_path, history, name, flags):
    viewer, previous = history
    site = tmp_path / name
    rolling = site / "docs/reports"
    shutil.copytree(viewer, rolling)
    command = [
        "versioned",
        "--version",
        "1.4.0",
        "--viewer-dir",
        str(rolling),
        "--output",
        str(site / "reports"),
        "--site-dir",
        str(site),
        "--previous-dir",
        str(previous / "reports"),
        "--protect",
        "1.0.0",
        "--keep",
        "4",
    ]
    return site, command + flags


@pytest.mark.parametrize("compress_rolling", [False, True])
def test_size_budget_prunes_oldest_unprotected_versions(
    tmp_path, history, monkeypatch, compress_rolling
):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    flags = ["--compress-rolling"]
    trial = lambda name: str(tmp_path / name / "docs/reports")

    baseline, command = publish(tmp_path, history, "baseline", [])
    if compress_rolling:
        command += flags + [trial("baseline")]
    monkeypatch.delenv("GITHUB_STEP_SUMMARY")
    result = CliRunner().invoke(report, command)
    assert result.exit_code == 0, result.output
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    removed = total(baseline / "reports/1.1.0") + total(baseline / "reports/1.2.0")
    limit = total(baseline) - removed + 4096
    site, command = publish(tmp_path, history, "limited", ["--max-site-size-mb", str(limit / MB)])
    if compress_rolling:
        command += flags + [trial("limited")]
    index_before = (site / "docs/reports/index.json").read_bytes()
    result = CliRunner().invoke(report, command)
    assert result.exit_code == 0, result.output + repr(result.exception)

    catalog = read(site / "reports/index.json")
    assert set(catalog["versions"]) == {"1.0.0", "1.3.0", "1.4.0"}
    assert catalog["protected"] == ["1.0.0"]
    assert [item["version"] for item in catalog["pruned_for_size"]] == ["1.2.0", "1.1.0"]
    assert sorted(p.name for p in (site / "reports").iterdir() if p.is_dir()) == [
        "1.0.0",
        "1.3.0",
        "1.4.0",
    ]
    assert total(site) <= limit
    _, previous = history
    assert snapshot(site / "reports/1.0.0") == snapshot(previous / "reports/1.0.0")
    assert (site / "docs/reports/index.json").read_bytes() == index_before
    for version in ("1.1.0", "1.2.0"):
        assert f"Pruned version {version}" in result.stderr
        assert f"Pruned for size: {version}" in result.stdout
        assert f"- {version}:" in summary.read_text()
        assert f'href="{version}/index.html"' not in (site / "reports/index.html").read_text()

    # A later publication does not bring back versions removed by the budget.
    again = tmp_path / "again"
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--version",
            "1.5.0",
            "--viewer-dir",
            str(history[0]),
            "--output",
            str(again / "reports"),
            "--previous-dir",
            str(site / "reports"),
            "--protect",
            "1.0.0",
        ],
    )
    assert result.exit_code == 0, result.output
    assert set(read(again / "reports/index.json")["versions"]) == {
        "1.0.0",
        "1.3.0",
        "1.4.0",
        "1.5.0",
    }


@pytest.mark.parametrize("compress_rolling", [False, True])
def test_size_budget_fails_when_protected_and_newest_do_not_fit(
    tmp_path, history, compress_rolling, monkeypatch
):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    baseline, command = publish(tmp_path, history, "baseline", [])
    if compress_rolling:
        command += ["--compress-rolling", str(baseline / "docs/reports")]
    result = CliRunner().invoke(report, command)
    assert result.exit_code == 0, result.output
    summary.unlink()

    optional = sum(total(baseline / "reports" / v) for v in ("1.1.0", "1.2.0", "1.3.0"))
    # Smaller than the rolling viewer, protected version, and newest version together.
    limit = total(baseline) - optional - 4096
    site, command = publish(tmp_path, history, "limited", ["--max-site-size-mb", str(limit / MB)])
    if compress_rolling:
        command += ["--compress-rolling", str(site / "docs/reports")]
    before = snapshot(site)
    _, previous = history
    saved = snapshot(previous)

    result = CliRunner().invoke(report, command)
    assert result.exit_code != 0
    assert "Nothing was published" in result.output
    assert "1.0.0" in result.output and "1.4.0" in result.output
    assert snapshot(site) == before
    assert snapshot(previous) == saved
    assert not summary.exists()


def test_version_list_uses_the_report_viewer_stylesheet(history):
    from importlib.resources import files

    _, previous = history
    page = (previous / "reports/index.html").read_text(encoding="utf-8")
    assert '<link rel="stylesheet" href="1.3.0/style.css">' in page
    assert 'class="page-header"' in page
    assert 'class="card version-list"' in page
    stylesheet = files("livingproof_reporter").joinpath("static", "style.css").read_bytes()
    assert (previous / "reports/1.3.0/style.css").read_bytes() == stylesheet
    assert (previous / "reports/1.3.0/dm-sans-latin.woff2").is_file()
    for version in ("1.0.0", "1.1.0", "1.2.0", "1.3.0"):
        assert f'href="{version}/index.html"' in page
