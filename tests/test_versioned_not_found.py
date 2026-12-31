# SPDX-License-Identifier: Apache-2.0
"""The versioned site generates the page served for pruned report links."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner
from livingproof_results import copy_golden

from livingproof_reporter.assemble import assemble
from livingproof_reporter.cli import report
from livingproof_reporter.not_found import not_found_page
from test_versioned_workflows import snapshot


@pytest.fixture
def viewer(tmp_path: Path) -> Path:
    target = tmp_path / "viewer"
    assemble(Path(copy_golden(tmp_path / "source")), target)
    return target


def build(viewer: Path, site: Path, version: str, previous: Path | None = None, *extra: str):
    args = [
        "versioned",
        "--version",
        version,
        "--viewer-dir",
        str(viewer),
        "--output",
        str(site / "reports"),
        "--site-dir",
        str(site),
        "--keep",
        "1",
        *extra,
    ]
    if previous is not None:
        args += ["--previous-dir", str(previous / "reports")]
    site.mkdir(exist_ok=True)
    return CliRunner().invoke(report, args)


@pytest.mark.parametrize("existing", [False, True])
def test_pruned_versions_get_a_site_level_not_found_page(tmp_path, viewer, existing):
    first = tmp_path / "first"
    original = (
        "<!doctype html><html><head><title>Manual</title></head>"
        '<body class="manual"><h1>Manual page missing</h1></body></html>'
    )
    first.mkdir()
    if existing:
        (first / "404.html").write_text(original, encoding="utf-8")
    result = build(viewer, first, "1.0.0")
    assert result.exit_code == 0, result.output

    second = tmp_path / "second"
    second.mkdir()
    shutil.copy2(first / "404.html", second / "404.html")
    result = build(viewer, second, "1.1.0", first)
    assert result.exit_code == 0, result.output
    assert not (second / "reports/1.0.0").exists()
    page = (second / "404.html").read_text(encoding="utf-8")
    assert "This versioned report is no longer published" in page
    assert 'href="/reports/"' in page
    assert page.count("<!-- livingproof-versioned-reports-404:begin -->") == 1
    assert "<style" in page
    if existing:
        assert "<h1>Manual page missing</h1>" in page

    # Carrying another version forward does not alter previously published versions.
    third = tmp_path / "third"
    result = build(viewer, third, "1.2.0", second, "--protect", "1.1.0")
    assert result.exit_code == 0, result.output
    assert snapshot(third / "reports/1.1.0") == snapshot(second / "reports/1.1.0")


def test_default_reports_output_writes_not_found_page(tmp_path, viewer):
    output = tmp_path / "site" / "reports"
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--version",
            "1.0.0",
            "--viewer-dir",
            str(viewer),
            "--output",
            str(output),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "This versioned report is no longer published" in (output.parent / "404.html").read_text(
        encoding="utf-8"
    )


def test_not_found_page_counts_toward_limit_and_is_unchanged_on_failure(tmp_path, viewer):
    baseline = tmp_path / "baseline"
    assert build(viewer, baseline, "1.0.0").exit_code == 0
    size = sum(p.stat().st_size for p in baseline.rglob("*") if p.is_file())

    exact = tmp_path / "exact"
    result = build(viewer, exact, "1.0.0", None, "--max-site-size-mb", str(size / 1_000_000))
    assert result.exit_code == 0, result.output

    failed = tmp_path / "failed"
    failed.mkdir()
    original = b"<html><body>Original missing page</body></html>"
    (failed / "404.html").write_bytes(original)
    before = snapshot(failed)
    expected = not_found_page(original.decode("utf-8"), "reports").encode("utf-8")
    failed_size = size - len((baseline / "404.html").read_bytes()) + len(expected)
    result = build(
        viewer,
        failed,
        "1.0.0",
        None,
        "--max-site-size-mb",
        str((failed_size - 1) / 1_000_000),
    )
    assert result.exit_code != 0
    assert "Nothing was published" in result.output
    assert snapshot(failed) == before


def test_not_found_page_rejects_symlink(tmp_path, viewer):
    site = tmp_path / "site"
    site.mkdir()
    outside = tmp_path / "outside.html"
    outside.write_text("untouched", encoding="utf-8")
    (site / "404.html").symlink_to(outside)
    result = build(viewer, site, "1.0.0")
    assert result.exit_code != 0
    assert outside.read_text(encoding="utf-8") == "untouched"
    assert not (site / "reports").exists()


@pytest.mark.parametrize(
    ("path", "expected", "missing"),
    [
        ("/release-qualification/reports/17.9.30/", "/release-qualification/reports/", True),
        (
            "/release-qualification/pr/120/reports/17.9.30/index.html",
            "/release-qualification/pr/120/reports/",
            True,
        ),
        ("/reports/1.0.0/", "/reports/", True),
        ("/release-qualification/docs/reports/missing", "/release-qualification/reports/", False),
    ],
)
def test_not_found_link_follows_the_site_and_preview_prefix(
    tmp_path, viewer, path, expected, missing
):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to execute the 404 page script")
    site = tmp_path / "site"
    assert build(viewer, site, "1.0.0").exit_code == 0
    import re

    page = (site / "404.html").read_text(encoding="utf-8")
    script = re.search(r"<script>(.*?)</script>", page, flags=re.DOTALL)
    assert script is not None
    harness = """
const vm = require('vm');
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const elements = {};
function element(id) {
  if (!elements[id]) elements[id] = {
    id, tagName: 'DIV', style: {}, textContent: '', attrs: {},
    setAttribute(k, v) { this.attrs[k] = v; }, parentNode: {children: []}
  };
  return elements[id];
}
const document = {
  title: '',
  getElementById: element,
  querySelector: () => null
};
vm.runInNewContext(input.script, {document, location: {pathname: input.path}, URL});
process.stdout.write(JSON.stringify({
  href: element('livingproof-versioned-reports-link').attrs.href,
  heading: element('livingproof-versioned-reports-heading').textContent
}));
"""
    result = subprocess.run(
        [node, "-e", harness],
        input=json.dumps({"script": script.group(1), "path": path}),
        text=True,
        capture_output=True,
        check=True,
    )
    data = json.loads(result.stdout)
    assert data["href"] == expected
    if missing:
        assert data["heading"] == ""
    else:
        assert data["heading"] == "Page not found"


def test_nested_viewer_needs_only_its_own_directory_writable(tmp_path, viewer):
    parent = tmp_path / "parent"
    parent.mkdir()
    site = parent / "site"
    shutil.copytree(viewer, site)
    parent.chmod(0o555)
    try:
        for number, version in enumerate(("1.0.0", "1.1.0")):
            args = [
                "versioned",
                "--version",
                version,
                "--viewer-dir",
                str(site),
                "--output",
                str(site / "reports"),
            ]
            if number:
                previous = tmp_path / "previous"
                (site / "reports").rename(previous)
                args += ["--previous-dir", str(previous)]
            result = CliRunner().invoke(report, args)
            assert result.exit_code == 0, result.output + repr(result.exception)
            published = site / "reports" / version
            assert (published / "index.html").is_file()
            assert not any(p.name.startswith(".versioned-reports-") for p in published.iterdir())
            assert not (published / "404.html").exists()
    finally:
        parent.chmod(0o755)
    assert sorted(p.name for p in site.joinpath("reports").iterdir() if p.is_dir()) == [
        "1.0.0",
        "1.1.0",
    ]
    assert not any(p.name.startswith(".versioned-reports-") for p in site.iterdir())
