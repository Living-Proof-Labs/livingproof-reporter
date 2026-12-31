# SPDX-License-Identifier: Apache-2.0
"""Functional tests for versioned report publishing across whole-site deployments."""

import email.utils
import http.client
import io
import json
import shutil
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from click.testing import CliRunner
from livingproof_results import copy_golden, run_ids, verify_run

from livingproof_reporter import versioned
from livingproof_reporter.assemble import assemble
from livingproof_reporter.cli import report


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class Pages:
    def __init__(self, root: Path):
        self.root = root
        self.published = root / "published"
        self.published.mkdir()
        self.requests: list[str] = []
        self.on_get = None
        pages = self

        class Handler(_Quiet):
            def do_GET(self):
                pages.requests.append(self.path)
                if pages.on_get is not None and pages.on_get(self):
                    return
                super().do_GET()

        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(Handler, directory=str(self.published))
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.count = 0

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}/project/"

    def results(self, label: str) -> Path:
        self.count += 1
        folder = copy_golden(self.root / f"results-{self.count}")
        run = Path(folder) / "runs" / run_ids(Path(folder))[0]
        manifest = json.loads((run / "run.json").read_text())
        manifest["trial"]["name"] = label
        (run / "run.json").write_text(json.dumps(manifest))
        verify_run(run)
        from livingproof_results import rebuild_index

        rebuild_index(Path(folder))
        return Path(folder)

    def deploy(self, version: str, *extra: str, viewer: bool = False):
        results = self.results(f"trial-{self.count + 1}-{version}")
        site = self.root / f"next-{self.count}"
        site.mkdir()
        args = ["versioned", "--version", version, "--output", str(site / "reports")]
        if viewer:
            rolling = self.root / f"rolling-{self.count}"
            assemble(results, rolling)
            before = {
                p.relative_to(rolling): p.read_bytes() for p in rolling.rglob("*") if p.is_file()
            }
            args += ["--viewer-dir", str(rolling)]
        else:
            args += ["--results-dir", str(results)]
        args += ["--previous-site", self.url, *extra]
        result = CliRunner().invoke(report, args)
        if viewer:
            after = {
                p.relative_to(rolling): p.read_bytes() for p in rolling.rglob("*") if p.is_file()
            }
            assert before == after
        if result.exit_code == 0:
            destination = self.published / "project"
            if destination.exists():
                shutil.rmtree(destination)
            site.rename(destination)
        return result

    def versions(self) -> set[str]:
        reports = self.published / "project" / "reports"
        catalog = json.loads((reports / "index.json").read_text())
        actual = {p.name for p in reports.iterdir() if p.is_dir()}
        assert actual == set(catalog["versions"])
        return actual

    def trial(self, version: str) -> str:
        viewer = self.published / "project" / "reports" / version
        index = json.loads((viewer / "index.json").read_text())
        assert len(index["runs"]) == 1
        run = json.loads((viewer / index["runs"][0]["manifest"]).read_text())
        assert (viewer / "index.html").is_file()
        return run["trial"]["name"]


@pytest.fixture
def pages(tmp_path):
    p = Pages(tmp_path)
    (p.published / "project").mkdir()
    yield p
    p.server.shutdown()
    p.server.server_close()
    p.thread.join()


def ok(result):
    assert result.exit_code == 0, result.output + repr(result.exception)


def test_carry_forward_replace_and_prune(pages):
    ok(pages.deploy("1.9.0", "--keep", "2"))
    first = (pages.published / "project/reports/1.9.0/index.json").read_bytes()

    # Removing the saved input proves the next publication uses the previous site.
    shutil.rmtree(pages.root / f"results-{pages.count}")
    ok(pages.deploy("1.10.0", "--keep", "2", viewer=True))
    assert pages.versions() == {"1.9.0", "1.10.0"}
    assert (pages.published / "project/reports/1.9.0/index.json").read_bytes() == first

    ok(pages.deploy("1.10.0", "--keep", "2"))
    assert pages.trial("1.10.0") == f"trial-{pages.count}-1.10.0"
    assert pages.versions() == {"1.9.0", "1.10.0"}

    pages.requests.clear()
    result = pages.deploy("2.0.0", "--keep", "2")
    ok(result)
    assert "Pruned versions: 1.9.0" in result.output
    assert pages.versions() == {"1.10.0", "2.0.0"}
    assert not any("/1.9.0/" in request for request in pages.requests)


def test_default_keeps_ten_versions(pages):
    for minor in range(11):
        ok(pages.deploy(f"3.{minor}.0"))
    assert pages.versions() == {f"3.{minor}.0" for minor in range(1, 11)}
    catalog = json.loads((pages.published / "project/reports/index.json").read_text())
    assert catalog["keep"] == 10


def test_missing_previous_file_fails_without_output(pages, tmp_path):
    ok(pages.deploy("1.0.0"))
    (pages.published / "project/reports/1.0.0/index.html").unlink()
    output = tmp_path / "failed"
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--version",
            "1.1.0",
            "--results-dir",
            str(pages.results("next")),
            "--output",
            str(output),
            "--previous-dir",
            str(pages.published / "project/reports"),
        ],
    )
    assert result.exit_code != 0
    assert "Previously published report file is missing" in result.output
    assert not output.exists()


@pytest.mark.parametrize(
    "extra",
    [
        ["--version", "../escape"],
        ["--keep", "0"],
    ],
)
def test_invalid_settings_are_refused(pages, tmp_path, extra):
    output = tmp_path / "invalid"
    args = {
        "--version": "1.0.0",
        "--results-dir": str(pages.results("input")),
        "--output": str(output),
    }
    args[extra[0]] = extra[1]
    result = CliRunner().invoke(
        report, ["versioned", *[item for pair in args.items() for item in pair]]
    )
    assert result.exit_code != 0
    assert not output.exists()


def test_temporary_503_retries_and_succeeds(pages, monkeypatch):
    ok(pages.deploy("1.0.0"))
    original_index = (pages.published / "project/reports/1.0.0/index.json").read_bytes()

    delays: list[float] = []
    monkeypatch.setattr(versioned.time, "sleep", delays.append)

    lock = threading.Lock()
    remaining_failures = {"count": 2}

    def fail_twice(handler):
        if handler.path.startswith("/project/reports/1.0.0/index.json"):
            with lock:
                if remaining_failures["count"] > 0:
                    remaining_failures["count"] -= 1
                    handler.send_response(503)
                    handler.end_headers()
                    return True
        return False

    pages.on_get = fail_twice
    ok(pages.deploy("1.1.0"))
    assert pages.versions() == {"1.0.0", "1.1.0"}
    assert (pages.published / "project/reports/1.0.0/index.json").read_bytes() == original_index
    assert len(delays) == 2
    assert 0.25 <= delays[0] <= 0.5
    assert 0.5 <= delays[1] <= 1.0


def test_persistent_503_fails_without_output(pages, tmp_path, monkeypatch):
    ok(pages.deploy("1.0.0"))

    delays: list[float] = []
    monkeypatch.setattr(versioned.time, "sleep", delays.append)

    def always_503(handler):
        if handler.path.startswith("/project/reports/1.0.0/index.json"):
            handler.send_response(503)
            handler.end_headers()
            return True
        return False

    pages.on_get = always_503
    output = tmp_path / "failed"
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--version",
            "1.1.0",
            "--results-dir",
            str(pages.results("next")),
            "--output",
            str(output),
            "--previous-site",
            pages.url,
        ],
    )
    assert result.exit_code != 0
    assert "HTTP 503" in result.output
    assert not output.exists()
    assert len(delays) == versioned._READ_MAX_ATTEMPTS - 1


@pytest.mark.parametrize("status", [429, 500, 502, 504])
def test_other_transient_http_statuses_retry_and_honor_retry_after(pages, monkeypatch, status):
    ok(pages.deploy("1.0.0"))

    delays: list[float] = []
    if status == 429:
        from test_versioned_rate_limit import Clock, ClockInstance

        clock = Clock()
        delays = clock.sleeps
        monkeypatch.setattr(versioned, "time", ClockInstance(clock))
    else:
        monkeypatch.setattr(versioned.time, "sleep", delays.append)

    lock = threading.Lock()
    failed_once = {"done": False}

    def fail_once(handler):
        if handler.path.startswith("/project/reports/1.0.0/index.json"):
            with lock:
                if not failed_once["done"]:
                    failed_once["done"] = True
                    handler.send_response(status)
                    if status == 429:
                        handler.send_header("Retry-After", "3")
                    handler.end_headers()
                    return True
        return False

    pages.on_get = fail_once
    ok(pages.deploy("1.1.0"))
    assert pages.versions() == {"1.0.0", "1.1.0"}
    assert len(delays) == 1
    if status == 429:
        assert delays[0] >= 3.0


def test_parse_retry_after_supports_seconds_and_http_date():
    now = datetime(2026, 12, 31, 9, 0, 0, tzinfo=UTC)
    future = email.utils.format_datetime(now + timedelta(seconds=12), usegmt=True)
    past = email.utils.format_datetime(now - timedelta(seconds=5), usegmt=True)
    assert versioned._parse_retry_after({"Retry-After": "4"}) == 4.0
    assert versioned._parse_retry_after({"Retry-After": "-5"}) == 0.0
    assert versioned._parse_retry_after({"Retry-After": "999"}) == (
        versioned._READ_MAX_RETRY_AFTER_SECONDS
    )
    assert versioned._parse_retry_after({"Retry-After": "nan"}) is None
    assert versioned._parse_retry_after({"Retry-After": "inf"}) is None
    assert versioned._parse_retry_after({"Retry-After": ""}) is None
    assert versioned._parse_retry_after({"Retry-After": future}, now=now) == 12.0
    assert versioned._parse_retry_after({"Retry-After": past}, now=now) == 0.0
    assert versioned._parse_retry_after({"Retry-After": "not-a-date"}) is None
    assert versioned._parse_retry_after({}) is None
    assert versioned._parse_retry_after(None) is None


def test_transient_network_errors_retry_and_non_retryable_fails_immediately(monkeypatch):
    delays: list[float] = []
    monkeypatch.setattr(versioned.time, "sleep", delays.append)
    previous = versioned._Previous("https://example.test", local_directory=False)

    class _FakeResponse:
        def __init__(self, body: bytes):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self) -> bytes:
            return self.body

    calls = 0

    def flaky_urlerror(request, timeout=60):
        nonlocal calls
        calls += 1
        if calls < 3:
            raise urllib.error.URLError("temporary reset")
        return _FakeResponse(b"ok")

    monkeypatch.setattr(urllib.request, "urlopen", flaky_urlerror)
    assert previous.read("index.json") == b"ok"
    assert calls == 3
    assert len(delays) == 2

    delays.clear()

    def incomplete_once(request, timeout=60):
        class _Incomplete:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self) -> bytes:
                raise http.client.IncompleteRead(b"partial")

        if not delays:
            return _Incomplete()
        return _FakeResponse(b"recovered")

    monkeypatch.setattr(urllib.request, "urlopen", incomplete_once)
    assert previous.read("index.json") == b"recovered"
    assert len(delays) == 1

    delays.clear()

    def timeout_once(request, timeout=60):
        if not delays:
            raise TimeoutError("timed out")
        return _FakeResponse(b"after-timeout")

    monkeypatch.setattr(urllib.request, "urlopen", timeout_once)
    assert previous.read("index.json") == b"after-timeout"
    assert len(delays) == 1

    delays.clear()

    def persistent_urlerror(request, timeout=60):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", persistent_urlerror)
    with pytest.raises(versioned.VersionedReportError, match="connection refused"):
        previous.read("index.json")
    assert len(delays) == versioned._READ_MAX_ATTEMPTS - 1

    delays.clear()

    def forbidden(request, timeout=60):
        raise urllib.error.HTTPError(
            request.full_url, 403, "Forbidden", hdrs=None, fp=io.BytesIO(b"")
        )

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    with pytest.raises(versioned.VersionedReportError, match="HTTP 403"):
        previous.read("index.json")
    assert delays == []

    def not_found(request, timeout=60):
        raise urllib.error.HTTPError(
            request.full_url, 404, "Not Found", hdrs=None, fp=io.BytesIO(b"")
        )

    monkeypatch.setattr(urllib.request, "urlopen", not_found)
    assert previous.read("index.json") is None
    assert delays == []


def test_digest_check_still_fails_after_retry(pages, tmp_path, monkeypatch):
    ok(pages.deploy("1.0.0"))
    delays: list[float] = []
    monkeypatch.setattr(versioned.time, "sleep", delays.append)

    lock = threading.Lock()
    failed_once = {"done": False}

    def fail_then_corrupt(handler):
        if handler.path.startswith("/project/reports/1.0.0/index.json"):
            with lock:
                if not failed_once["done"]:
                    failed_once["done"] = True
                    handler.send_response(503)
                    handler.end_headers()
                    return True
            body = b'{"corrupted": true}'
            handler.send_response(200)
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)
            return True
        return False

    pages.on_get = fail_then_corrupt
    output = tmp_path / "failed"
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--version",
            "1.1.0",
            "--results-dir",
            str(pages.results("next")),
            "--output",
            str(output),
            "--previous-site",
            pages.url,
        ],
    )
    assert result.exit_code != 0
    assert "failed its digest check" in result.output
    assert not output.exists()
    assert len(delays) == 1


def test_preserve_previous_carries_forward_and_prunes(pages, tmp_path):
    ok(pages.deploy("1.0.0", "--keep", "3"))
    ok(pages.deploy("1.1.0", "--keep", "3"))
    ok(pages.deploy("1.2.0", "--keep", "3"))
    v11 = (pages.published / "project/reports/1.1.0/index.json").read_bytes()
    v12 = (pages.published / "project/reports/1.2.0/index.json").read_bytes()

    site = tmp_path / "preview-site"
    site.mkdir()
    (site / "404.html").write_text("<html><body><h1>Manual not found</h1></body></html>")
    pages.requests.clear()
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--preserve-previous",
            "--output",
            str(site / "reports"),
            "--previous-site",
            pages.url,
            "--keep",
            "2",
        ],
    )
    ok(result)
    assert "Retained versions: 1.2.0, 1.1.0" in result.output
    assert "Pruned versions: 1.0.0" in result.output
    assert not any("/1.0.0/" in request for request in pages.requests)
    assert (site / "reports/1.1.0/index.json").read_bytes() == v11
    assert (site / "reports/1.2.0/index.json").read_bytes() == v12
    assert not (site / "reports/1.0.0").exists()
    catalog = json.loads((site / "reports/index.json").read_text())
    assert set(catalog["versions"]) == {"1.1.0", "1.2.0"}
    assert "livingproof-versioned-reports-404:begin" in (site / "404.html").read_text()
    assert "Manual not found" in (site / "404.html").read_text()


def test_preserve_previous_empty_site_succeeds(pages, tmp_path, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    site = tmp_path / "empty-site"
    site.mkdir()
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--preserve-previous",
            "--output",
            str(site / "reports"),
            "--previous-site",
            pages.url,
            "--protect",
            "0.1.0",
        ],
    )
    ok(result)
    assert "Retained versions: none" in result.output
    assert "protected versions are not published" in result.output
    catalog = json.loads((site / "reports/index.json").read_text())
    assert catalog == {"format": versioned.FORMAT, "keep": 10, "protected": [], "versions": {}}
    assert "No report versions have been published." in (site / "reports/index.html").read_text()
    assert (site / "404.html").is_file()
    assert "Retained versions: none" in summary.read_text()


def test_preserve_previous_keeps_protected_and_workflow_state(pages, tmp_path):
    ok(pages.deploy("1.0.0", "--keep", "2"))
    ok(pages.deploy("1.1.0", "--keep", "2"))
    catalog_path = pages.published / "project/reports/index.json"
    catalog = json.loads(catalog_path.read_text())
    catalog["workflow"] = "Living-Proof-Labs/example:qualify.yml"
    catalog["through_run"] = 42
    catalog["pending_runs"] = []
    catalog_path.write_text(json.dumps(catalog))

    site = tmp_path / "site"
    site.mkdir()
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--preserve-previous",
            "--output",
            str(site / "reports"),
            "--previous-site",
            pages.url,
            "--keep",
            "1",
            "--protect",
            "1.0.0",
        ],
    )
    ok(result)
    updated = json.loads((site / "reports/index.json").read_text())
    assert set(updated["versions"]) == {"1.0.0", "1.1.0"}
    assert updated["protected"] == ["1.0.0"]
    assert updated["workflow"] == "Living-Proof-Labs/example:qualify.yml"
    assert updated["through_run"] == 42
    assert updated["pending_runs"] == []


def test_preserve_previous_rejects_unversioned_and_missing_files(pages, tmp_path):
    legacy = pages.published / "project/reports"
    legacy.mkdir()
    (legacy / "index.json").write_text(json.dumps({"runs": []}))
    output = tmp_path / "legacy-out"
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--preserve-previous",
            "--output",
            str(output),
            "--previous-site",
            pages.url,
        ],
    )
    assert result.exit_code != 0
    assert "not a versioned report catalog" in result.output
    assert not output.exists()

    shutil.rmtree(legacy)
    ok(pages.deploy("1.0.0"))
    (pages.published / "project/reports/1.0.0/index.html").unlink()
    missing_out = tmp_path / "missing-out"
    result = CliRunner().invoke(
        report,
        [
            "versioned",
            "--preserve-previous",
            "--output",
            str(missing_out),
            "--previous-dir",
            str(pages.published / "project/reports"),
        ],
    )
    assert result.exit_code != 0
    assert "Previously published report file is missing" in result.output
    assert not missing_out.exists()


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ([], "requires --previous-site or --previous-dir"),
        (
            ["--previous-site", "http://127.0.0.1:9/", "--previous-dir", "{prev}"],
            "only one of --previous-site or --previous-dir",
        ),
        (["--previous-dir", "{prev}", "--version", "1.0.0"], "cannot be combined with --version"),
        (["--previous-dir", "{prev}", "--version", ""], "cannot be combined with --version"),
        (["--previous-dir", "{prev}", "--version", "   "], "cannot be combined with --version"),
        (["--previous-dir", "{prev}", "--results-dir", "{prev}"], "--results-dir"),
        (["--previous-dir", "{prev}", "--viewer-dir", "{prev}"], "--viewer-dir"),
        (["--previous-dir", "{prev}", "--compress"], "compression options"),
        (["--previous-dir", "{prev}", "--compress-trial-data"], "compression options"),
        (["--previous-dir", "{prev}", "--compress-rolling", "{prev}"], "compression options"),
        (["--previous-dir", "{prev}", "--compress-above-bytes", "500000"], "compression options"),
        (["--previous-dir", "{prev}", "--github-repository", "owner/repo"], "--github-repository"),
        (["--previous-dir", "{prev}", "--github-workflow", "verify.yml"], "--github-workflow"),
        (["--previous-dir", "{prev}", "--rolling-viewer", "{prev}"], "--rolling-viewer"),
    ],
)
def test_preserve_previous_rejects_conflicting_flags(tmp_path, extra, expected):
    prev = tmp_path / "prev"
    prev.mkdir()
    output = tmp_path / "out"
    args = [arg.format(prev=prev) for arg in extra]
    result = CliRunner().invoke(
        report, ["versioned", "--preserve-previous", "--output", str(output), *args]
    )
    assert result.exit_code != 0
    assert expected in result.output
    assert not output.exists()


def test_preserve_previous_direct_rejects_whitespace_version_and_workflow_state(tmp_path):
    prev = tmp_path / "prev"
    prev.mkdir()
    with pytest.raises(versioned.VersionedReportError, match="--version"):
        versioned.build_versioned(
            output=tmp_path / "out-ws",
            version="   ",
            previous_dir=prev,
            preserve_previous=True,
        )
    with pytest.raises(versioned.VersionedReportError, match="workflow state"):
        versioned.build_versioned(
            output=tmp_path / "out-wf",
            previous_dir=prev,
            workflow_state={"workflow": "owner/repo:wf.yml"},
            preserve_previous=True,
        )
