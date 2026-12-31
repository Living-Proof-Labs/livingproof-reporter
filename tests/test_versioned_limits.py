# SPDX-License-Identifier: Apache-2.0
"""Functional tests for protected report versions and the site size limit."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from livingproof_reporter import versioned, versioned_workflows
from livingproof_reporter.cli import report
from test_versioned_workflows import REPO, FakeGitHub, read, snapshot

MB = 1_000_000


def size(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


@pytest.fixture
def gh(tmp_path, monkeypatch):
    github = FakeGitHub(tmp_path)
    monkeypatch.setattr(versioned_workflows, "GitHub", lambda repository, token: github)
    return github


def publish(gh, name, source_run, version, previous=None, *extra, workflow=False):
    site = gh.site(name, gh.results[source_run])
    if workflow:
        args = [
            "versioned",
            "--github-repository",
            REPO,
            "--github-workflow",
            "qualify.yml",
            "--output",
            str(site / "reports"),
            "--rolling-viewer",
            str(site / "docs/reports"),
        ]
    else:
        args = [
            "versioned",
            "--version",
            version,
            "--viewer-dir",
            str(site / "docs/reports"),
            "--output",
            str(site / "reports"),
        ]
    if previous is not None:
        args += ["--previous-dir", str(previous / "reports")]
    result = CliRunner().invoke(report, [*args, *extra])
    return site, result


def versions(site):
    return set(read(site / "reports/index.json")["versions"])


def ok(result):
    assert result.exit_code == 0, result.output + repr(result.exception)


def test_protected_versions_survive_and_do_not_count_toward_keep(gh):
    gh.add_run(10, "1.0.0", cases=1)
    first, result = publish(gh, "first", 10, "1.0.0")
    ok(result)
    original = snapshot(first / "reports/1.0.0")
    second, result = publish(gh, "second", 10, "1.1.0", first)
    ok(result)

    third, result = publish(
        gh,
        "third",
        10,
        "1.2.0",
        second,
        "--keep",
        "1",
        "--protect",
        "1.0.0",
        "--protect",
        "1.1.0",
    )
    ok(result)
    assert versions(third) == {"1.0.0", "1.1.0", "1.2.0"}
    assert read(third / "reports/index.json")["protected"] == ["1.1.0", "1.0.0"]
    assert snapshot(third / "reports/1.0.0") == original

    fourth, result = publish(gh, "fourth", 10, "1.3.0", third, "--keep", "2", "--protect", "1.0.0")
    ok(result)
    assert versions(fourth) == {"1.0.0", "1.2.0", "1.3.0"}
    assert not (fourth / "reports/1.1.0").exists()

    fifth, result = publish(gh, "fifth", 10, "1.4.0", fourth, "--keep", "1", "--protect", "0.9.0")
    ok(result)
    assert versions(fifth) == {"1.4.0"}
    assert "protected versions are not published" in result.output


@pytest.mark.parametrize("compressed", [False, True])
def test_size_limit_counts_whole_site_and_leaves_site_unchanged(gh, tmp_path, compressed):
    gh.add_run(10, "1.0.0", cases=1)
    first, result = publish(gh, "first", 10, "1.0.0")
    ok(result)
    flags = ["--keep", "1", "--protect", "1.0.0"]

    def build(name, limit=None):
        site = gh.site(name, gh.results[10])
        args = [
            "versioned",
            "--version",
            "1.1.0",
            "--viewer-dir",
            str(site / "docs/reports"),
            "--output",
            str(site / "reports"),
            "--previous-dir",
            str(first / "reports"),
            *flags,
        ]
        if compressed:
            args += [
                "--compress",
                "--compress-above-bytes",
                "32768",
                "--compress-rolling",
                str(site / "docs/reports"),
            ]
        if limit is not None:
            args += [
                "--max-site-size-mb",
                str(limit / MB),
                "--site-dir",
                str(site),
            ]
        return site, args

    baseline, args = build("baseline")
    ok(CliRunner().invoke(report, args))
    actual = size(baseline)
    reports_only = size(baseline / "reports")
    assert reports_only < actual

    site, args = build("limited", (reports_only + actual) // 2)
    before = snapshot(site)
    result = CliRunner().invoke(report, args)
    assert result.exit_code != 0
    assert f"({actual} bytes)" in result.output
    assert f"({((reports_only + actual) // 2)} bytes)" in result.output or (
        "exceeding the limit" in result.output
    )
    assert "exceeding the limit" in result.output
    assert "Nothing was published" in result.output
    assert not (site / "reports").exists()
    assert snapshot(site) == before
    assert sorted(p.name for p in site.iterdir()) == ["docs"]

    allowed, args = build("allowed", actual + 1000)
    ok(CliRunner().invoke(report, args))
    assert versions(allowed) == {"1.0.0", "1.1.0"}


def test_default_size_limit_is_950_mb(gh, monkeypatch):
    gh.add_run(10, "1.0.0", cases=1)
    original = versioned._tree_size

    def oversized(root, exclude=None):
        return original(root, exclude) + 951_000_000

    site, result = publish(gh, "normal", 10, "1.0.0")
    ok(result)
    monkeypatch.setattr(versioned, "_tree_size", oversized)
    site, result = publish(gh, "default", 10, "1.0.0")
    assert result.exit_code != 0
    assert "limit of 950 MB (950000000 bytes)" in result.output
    assert not (site / "reports").exists()


def test_nested_site_size_check(gh):
    gh.add_run(10, "1.0.0", cases=1)
    site = gh.site("base", gh.results[10])
    viewer = site / "docs/reports"
    before = snapshot(viewer)

    def run(*extra):
        return CliRunner().invoke(
            report,
            [
                "versioned",
                "--version",
                "1.0.0",
                "--viewer-dir",
                str(viewer),
                "--output",
                str(viewer / "reports"),
                *extra,
            ],
        )

    result = run("--max-site-size-mb", str((size(viewer) + 10) / MB))
    assert result.exit_code != 0
    assert "exceeding the limit" in result.output
    assert snapshot(viewer) == before
    ok(run())
    assert (viewer / "reports/1.0.0/index.html").is_file()


def test_workflow_mode_protects_versions_and_enforces_limit(gh):
    gh.add_run(10, "1.0.0", cases=1)
    first, result = publish(
        gh, "first", 10, "", None, "--keep", "1", "--protect", "1.0.0", workflow=True
    )
    ok(result)
    gh.add_run(20, "1.1.0", cases=1)
    failed, result = publish(
        gh,
        "failed",
        20,
        "",
        first,
        "--keep",
        "1",
        "--protect",
        "1.0.0",
        "--compress",
        "--compress-above-bytes",
        "32768",
        "--max-site-size-mb",
        "0.001",
        workflow=True,
    )
    assert result.exit_code != 0
    assert "exceeding the limit" in result.output
    assert not (failed / "reports").exists()

    second, result = publish(
        gh, "second", 20, "", first, "--keep", "1", "--protect", "1.0.0", workflow=True
    )
    ok(result)
    assert versions(second) == {"1.0.0", "1.1.0"}
