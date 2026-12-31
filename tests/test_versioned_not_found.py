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
    ("path", "site_prefix", "canonical", "expected", "missing"),
    [
        (
            "/release-qualification/reports/17.9.30/",
            "",
            None,
            "/release-qualification/reports/",
            True,
        ),
        (
            "/release-qualification/pr/120/reports/17.9.30/index.html",
            "",
            None,
            "/release-qualification/pr/120/reports/",
            True,
        ),
        ("/reports/1.0.0/", "", None, "/reports/", True),
        ("/missing/page", "", None, "/reports/", False),
        ("/release-qualification/docs/reports/missing", "", None, "/reports/", False),
        (
            "/release-qualification/docs/reports/missing",
            "/release-qualification",
            None,
            "/release-qualification/reports/",
            False,
        ),
        (
            "/release-qualification/missing/page",
            "/release-qualification",
            None,
            "/release-qualification/reports/",
            False,
        ),
        (
            "/project/pr/120/missing/page",
            "/other",
            None,
            "/project/pr/120/reports/",
            False,
        ),
        (
            "/pr/120",
            "",
            None,
            "/pr/120/reports/",
            False,
        ),
        (
            "/docs/pr/guide/overview",
            "",
            None,
            "/reports/",
            False,
        ),
        (
            "/project-404/missing/page",
            "",
            "https://example.com/project-404/404.html",
            "/project-404/reports/",
            False,
        ),
        (
            "/project-404/missing/page",
            "",
            "https://example.com/project-404/404/",
            "/project-404/reports/",
            False,
        ),
        (
            "/project-404/missing/page",
            "",
            "https://example.com/project-404/",
            "/project-404/reports/",
            False,
        ),
        ("//reports/1.0.0/", "", None, "/reports/", True),
        ("/\\evil.com/reports/1.0.0/", "", None, "/evil.com/reports/", True),
    ],
)
def test_not_found_link_follows_the_site_and_preview_prefix(
    path, site_prefix, canonical, expected, missing
):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to execute the 404 page script")
    import re

    page = not_found_page(None, "reports", site_prefix=site_prefix)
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
  readyState: 'complete',
  documentElement: { attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } },
  getElementById: element,
  querySelector: (sel) => (sel === 'link[rel=canonical]' && input.canonical ? {href: input.canonical} : null)
};
vm.runInNewContext(input.script, {document, location: {pathname: input.path}, URL});
process.stdout.write(JSON.stringify({
  href: element('livingproof-versioned-reports-link').attrs.href,
  heading: element('livingproof-versioned-reports-heading').textContent,
  title: document.title,
  rootState: document.documentElement.attrs['data-livingproof-reports-404'] || null
}));
"""
    result = subprocess.run(
        [node, "-e", harness],
        input=json.dumps({"script": script.group(1), "path": path, "canonical": canonical}),
        text=True,
        capture_output=True,
        check=True,
    )
    data = json.loads(result.stdout)
    assert data["href"] == expected
    if missing:
        assert data["heading"] == ""
        assert data["title"] == "Report no longer published"
        assert data["rootState"] == "missing"
    else:
        assert data["heading"] == "Page not found"
        assert data["title"] == "Page not found"
        assert data["rootState"] is None


@pytest.mark.parametrize(
    "bad_prefix",
    [
        "/../project",
        "/a/%2e%2e/b",
        "/a/%2e/b",
        "/a/%2f/b",
        "/a/%5c/b",
        "/\\evil.com",
        "/project?x=1",
        "/project#frag",
    ],
)
def test_not_found_page_rejects_invalid_site_prefix(bad_prefix):
    with pytest.raises(ValueError, match="Invalid site prefix"):
        not_found_page(None, "reports", site_prefix=bad_prefix)


def test_not_found_page_handles_reversed_markers():
    reversed_html = (
        "<!doctype html><html><body>"
        "<!-- livingproof-versioned-reports-404:end -->"
        "<!-- livingproof-versioned-reports-404:begin -->"
        "<h1>Original</h1></body></html>"
    )
    page = not_found_page(reversed_html, "reports")
    assert "This versioned report is no longer published" in page


def test_versioned_not_found_uses_previous_site_prefix_in_browser(tmp_path, viewer, node):
    import os
    import threading
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    chrome = next(
        (
            found
            for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
            if (found := shutil.which(name))
        ),
        None,
    )
    if chrome is None:
        message = "Chrome or Chromium is needed to test 404.html rendering"
        if os.environ.get("CI") == "true":
            pytest.fail(message + " (the GitHub ubuntu runner ships Google Chrome)")
        pytest.skip(message)

    servers = []

    def serve(root: Path, mount: str = ""):
        mount_prefix = f"/{mount.strip('/')}" if mount.strip("/") else ""
        published = root / "published"
        published.mkdir(parents=True, exist_ok=True)
        site = published / mount.strip("/") if mount.strip("/") else published
        site.mkdir(parents=True, exist_ok=True)

        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def send_error(self, code, message=None, explain=None):
                if code != 404:
                    super().send_error(code, message, explain)
                    return
                error_file = site / "404.html"
                data = error_file.read_bytes()
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(published)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append((server, thread))
        return site, f"http://127.0.0.1:{server.server_port}{mount_prefix}"

    def run_probe(cases):
        probe = Path(__file__).with_name("not_found_probe.mjs")
        completed = subprocess.run(
            [node, str(probe)],
            input=json.dumps({"chrome": chrome, "cases": cases}),
            text=True,
            capture_output=True,
            check=True,
        )
        return {entry["name"]: entry for entry in json.loads(completed.stdout)}

    existing_html = (
        "<!doctype html><html><head><title>Manual</title>"
        "<style>main.original{display:flex!important}</style></head>"
        '<body class="manual">'
        "<header><nav>Original site navigation</nav></header>"
        '<main class="original" style="display:flex">'
        "<h1>Original missing page</h1><p>Original site detail.</p></main>"
        '<footer class="original-footer">Original footer</footer>'
        "Original stray text"
        "</body></html>"
    )
    existing_canonical_html = existing_html.replace(
        "</head>",
        '<link rel="canonical" href="https://example.com/project/404.html"></head>',
    )

    try:
        # 1. Existing 404 page at root (no canonical, no previous_site)
        site_root_existing, base_root_existing = serve(tmp_path / "root-ex")
        # 2. Standalone 404 page at root (no original 404, no previous_site)
        site_root_solo, base_root_solo = serve(tmp_path / "root-solo")
        # 3. Project-prefixed standalone page built with --previous-site
        site_proj_solo, base_proj_solo = serve(tmp_path / "proj-solo", "project")
        # 4. Project-prefixed existing 404 page with canonical link
        site_proj_ex, base_proj_ex = serve(tmp_path / "proj-ex", "project")
        # 5. Existing 404 page without a <body> element
        site_nobody, base_nobody = serve(tmp_path / "nobody")

        # Build root existing
        (site_root_existing / "404.html").write_text(existing_html, encoding="utf-8")
        first = tmp_path / "first-root-ex"
        assert build(viewer, first, "1.0.0").exit_code == 0
        assert build(viewer, site_root_existing, "1.1.0", first).exit_code == 0
        assert not (site_root_existing / "reports/1.0.0").exists()

        # Build root standalone
        first_solo = tmp_path / "first-root-solo"
        assert build(viewer, first_solo, "1.0.0").exit_code == 0
        assert build(viewer, site_root_solo, "1.1.0", first_solo).exit_code == 0

        # Build project-prefixed standalone using --previous-site
        assert build(viewer, site_proj_solo, "1.0.0").exit_code == 0
        next_proj = tmp_path / "next-proj-solo"
        next_proj.mkdir()
        result = CliRunner().invoke(
            report,
            [
                "versioned",
                "--version",
                "1.1.0",
                "--viewer-dir",
                str(viewer),
                "--output",
                str(next_proj / "reports"),
                "--site-dir",
                str(next_proj),
                "--keep",
                "1",
                "--previous-site",
                f"{base_proj_solo}/",
            ],
        )
        assert result.exit_code == 0, result.output
        shutil.rmtree(site_proj_solo / "reports")
        (next_proj / "reports").rename(site_proj_solo / "reports")
        shutil.copy2(next_proj / "404.html", site_proj_solo / "404.html")
        assert 'href="/project/reports/"' in (site_proj_solo / "404.html").read_text(
            encoding="utf-8"
        )
        preview_catalog = site_proj_solo / "pr/120/reports"
        preview_catalog.mkdir(parents=True)
        shutil.copy2(site_proj_solo / "reports/index.html", preview_catalog / "index.html")

        # Build project-prefixed existing with canonical link
        (site_proj_ex / "404.html").write_text(existing_canonical_html, encoding="utf-8")
        first_proj_ex = tmp_path / "first-proj-ex"
        assert build(viewer, first_proj_ex, "1.0.0").exit_code == 0
        assert build(viewer, site_proj_ex, "1.1.0", first_proj_ex).exit_code == 0

        # Build existing 404 without a <body> element
        (site_nobody / "404.html").write_text(
            '<main class="original"><h1>Original missing page</h1></main>', encoding="utf-8"
        )
        assert build(viewer, site_nobody, "1.1.0").exit_code == 0

        cases = [
            {
                "name": "root_existing_pruned",
                "url": f"{base_root_existing}/reports/1.0.0/",
                "clickLink": True,
                "clickExpectedPath": "/reports/",
            },
            {
                "name": "root_existing_unrelated",
                "url": f"{base_root_existing}/missing/page",
            },
            {
                "name": "root_existing_preview_pruned",
                "url": f"{base_root_existing}/pr/120/reports/1.0.0/",
            },
            {
                "name": "root_solo_unrelated",
                "url": f"{base_root_solo}/missing/page",
                "clickLink": True,
                "clickExpectedPath": "/reports/",
            },
            {
                "name": "root_solo_docs_reports_unrelated",
                "url": f"{base_root_solo}/release-qualification/docs/reports/missing",
            },
            {
                "name": "root_solo_non_numeric_pr_unrelated",
                "url": f"{base_root_solo}/docs/pr/guide/overview",
            },
            {
                "name": "root_solo_preview_unrelated",
                "url": f"{base_root_solo}/pr/120/missing/page",
            },
            {
                "name": "proj_solo_pruned",
                "url": f"{base_proj_solo}/reports/1.0.0/",
                "clickLink": True,
                "clickExpectedPath": "/project/reports/",
            },
            {
                "name": "proj_solo_unrelated",
                "url": f"{base_proj_solo}/missing/page",
                "clickLink": True,
                "clickExpectedPath": "/project/reports/",
            },
            {
                "name": "proj_solo_preview_pruned",
                "url": f"{base_proj_solo}/pr/120/reports/1.0.0/",
                "clickLink": True,
                "clickExpectedPath": "/project/pr/120/reports/",
            },
            {
                "name": "proj_solo_preview_unrelated",
                "url": f"{base_proj_solo}/pr/120/missing/page",
            },
            {
                "name": "proj_existing_pruned",
                "url": f"{base_proj_ex}/reports/1.0.0/",
                "clickLink": True,
                "clickExpectedPath": "/project/reports/",
            },
            {
                "name": "proj_existing_unrelated",
                "url": f"{base_proj_ex}/missing/page",
            },
            {
                "name": "proj_existing_docs_reports_unrelated",
                "url": f"{base_proj_ex}/docs/reports/missing",
            },
            {
                "name": "nobody_pruned",
                "url": f"{base_nobody}/reports/1.0.0/",
            },
            {
                "name": "nobody_unrelated",
                "url": f"{base_nobody}/missing/page",
            },
        ]
        results = run_probe(cases)
    finally:
        for srv, th in servers:
            srv.shutdown()
            srv.server_close()
            th.join()

    def assert_only_retention_notice(entry, expected_href, catalog_path):
        assert entry["status"] == 404
        state = entry["state"]
        assert state["ownDisplay"] != "none"
        assert state["title"] == "Report no longer published"
        assert state["href"] == expected_href
        assert "This versioned report is no longer published" in state["bodyText"]
        for leaked in (
            "Original site navigation",
            "Original missing page",
            "Original site detail.",
            "Original footer",
            "Original stray text",
        ):
            assert leaked not in state["bodyText"]
        if state["headerDisplay"] is not None:
            assert state["headerDisplay"] == "none"
        if state["originalMainDisplay"] is not None:
            assert state["originalMainDisplay"] == "none"
        if state["footerDisplay"] is not None:
            assert state["footerDisplay"] == "none"
        if catalog_path is not None:
            assert entry["navigated"]["status"] == 200
            assert entry["navigated"]["pathname"] == catalog_path
            assert "1.1.0" in entry["navigated"]["bodyText"]

    def assert_only_original_notice(entry, expected_href):
        assert entry["status"] == 404
        state = entry["state"]
        assert state["ownDisplay"] == "none"
        assert state["href"] == expected_href
        assert "Original missing page" in state["bodyText"]
        assert "This versioned report is no longer published" not in state["bodyText"]
        assert "Page not found" not in state["bodyText"]

    assert_only_retention_notice(results["root_existing_pruned"], "/reports/", "/reports/")
    assert_only_original_notice(results["root_existing_unrelated"], "/reports/")
    assert results["root_existing_unrelated"]["state"]["title"] == "Manual"
    assert "Original site navigation" in results["root_existing_unrelated"]["state"]["bodyText"]
    assert "Original stray text" in results["root_existing_unrelated"]["state"]["bodyText"]
    assert_only_retention_notice(results["root_existing_preview_pruned"], "/pr/120/reports/", None)

    assert results["root_solo_unrelated"]["status"] == 404
    assert results["root_solo_unrelated"]["state"]["heading"] == "Page not found"
    assert results["root_solo_unrelated"]["state"]["title"] == "Page not found"
    assert results["root_solo_unrelated"]["state"]["href"] == "/reports/"
    assert results["root_solo_unrelated"]["navigated"]["status"] == 200
    assert results["root_solo_unrelated"]["navigated"]["pathname"] == "/reports/"
    assert "1.1.0" in results["root_solo_unrelated"]["navigated"]["bodyText"]
    assert results["root_solo_docs_reports_unrelated"]["state"]["href"] == "/reports/"
    assert results["root_solo_non_numeric_pr_unrelated"]["state"]["href"] == "/reports/"
    assert results["root_solo_preview_unrelated"]["state"]["href"] == "/pr/120/reports/"

    assert_only_retention_notice(
        results["proj_solo_pruned"], "/project/reports/", "/project/reports/"
    )
    assert results["proj_solo_unrelated"]["status"] == 404
    assert results["proj_solo_unrelated"]["state"]["heading"] == "Page not found"
    assert results["proj_solo_unrelated"]["state"]["title"] == "Page not found"
    assert results["proj_solo_unrelated"]["state"]["href"] == "/project/reports/"
    assert results["proj_solo_unrelated"]["navigated"]["status"] == 200
    assert results["proj_solo_unrelated"]["navigated"]["pathname"] == "/project/reports/"
    assert "1.1.0" in results["proj_solo_unrelated"]["navigated"]["bodyText"]
    assert_only_retention_notice(
        results["proj_solo_preview_pruned"],
        "/project/pr/120/reports/",
        "/project/pr/120/reports/",
    )
    assert results["proj_solo_preview_unrelated"]["state"]["href"] == "/project/pr/120/reports/"

    assert_only_retention_notice(
        results["proj_existing_pruned"], "/project/reports/", "/project/reports/"
    )
    assert_only_original_notice(results["proj_existing_unrelated"], "/project/reports/")
    assert results["proj_existing_unrelated"]["state"]["title"] == "Manual"
    assert_only_original_notice(
        results["proj_existing_docs_reports_unrelated"], "/project/reports/"
    )
    assert results["proj_existing_docs_reports_unrelated"]["state"]["title"] == "Manual"
    assert_only_retention_notice(results["nobody_pruned"], "/reports/", None)
    assert_only_original_notice(results["nobody_unrelated"], "/reports/")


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
