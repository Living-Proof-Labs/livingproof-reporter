# SPDX-License-Identifier: Apache-2.0
"""Retry transient failures while reading a previously published site."""

import threading
import urllib.parse
from collections.abc import Callable, Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from click.testing import CliRunner
from livingproof_results import copy_golden

from livingproof_reporter import versioned
from livingproof_reporter.cli import report


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class FakeSite:
    def __init__(self, root: Path):
        self.root = root
        self.requests: list[tuple[str, str]] = []
        self.faults: dict[str, list[str]] = {}
        site = self

        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                path = urllib.parse.urlsplit(self.path).path
                faults = site.faults.get(path, [])
                fault = "normal"
                if faults:
                    # A trailing persistent marker repeats its preceding fault.
                    fault = faults[0]
                    if not (len(faults) == 2 and faults[1] == "persist"):
                        faults.pop(0)
                if fault == "disconnect":
                    site.requests.append((path, fault))
                    self.close_connection = True
                    self.connection.shutdown(2)
                    self.connection.close()
                    return
                if fault != "normal":
                    site.requests.append((path, fault))
                    self.send_error(int(fault))
                    return
                target = root / path.lstrip("/")
                site.requests.append((path, "200" if target.is_file() else "404"))
                super().do_GET()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(root)))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/"

    def statuses(self, path: str) -> list[str]:
        return [status for requested, status in self.requests if requested == path]


@pytest.fixture
def delays(monkeypatch) -> list[float]:
    recorded: list[float] = []

    class Clock:
        time_ns = staticmethod(versioned.time.time_ns)
        sleep = staticmethod(recorded.append)

    monkeypatch.setattr(versioned, "time", Clock)
    return recorded


@pytest.fixture
def site(tmp_path) -> Iterator[FakeSite]:
    root = tmp_path / "site"
    root.mkdir()
    s = FakeSite(root)
    yield s
    s.server.shutdown()
    s.server.server_close()
    s.thread.join()


@pytest.fixture
def publish(tmp_path, site: FakeSite, delays) -> Callable:
    results = Path(copy_golden(tmp_path / "results"))
    counter = 0

    def run(version: str):
        nonlocal counter
        counter += 1
        output = tmp_path / f"next-{counter}" / "reports"
        result = CliRunner().invoke(
            report,
            [
                "versioned",
                "--version",
                version,
                "--results-dir",
                str(results),
                "--output",
                str(output),
                "--previous-site",
                site.url,
            ],
        )
        return result, output

    return run


@pytest.mark.parametrize("fault", ["500", "502", "503", "504", "429", "disconnect"])
def test_transient_failure_then_success_carries_files_forward(site, publish, delays, fault):
    site.faults["/reports/index.json"] = [fault]
    first, output = publish("1.0.0")
    assert first.exit_code == 0, first.output + repr(first.exception)
    assert site.statuses("/reports/index.json") == [fault, "404", "404"]
    output.rename(site.root / "reports")
    original = tree(site.root / "reports/1.0.0")
    delays.clear()

    target = "/reports/1.0.0/index.json"
    site.requests.clear()
    site.faults[target] = [fault]
    second, output = publish("1.1.0")
    assert second.exit_code == 0, second.output + repr(second.exception)
    assert site.statuses(target) == [fault, "200"]
    assert tree(output / "1.0.0") == original
    assert len(delays) == 1
    assert delays[0] > 0


@pytest.mark.parametrize("fault", ["503", "disconnect"])
@pytest.mark.parametrize("target", ["/reports/index.json", "/reports/1.0.0/index.json"])
def test_persistent_failure_stops_after_bounded_attempts(site, publish, delays, fault, target):
    first, output = publish("1.0.0")
    assert first.exit_code == 0, first.output + repr(first.exception)
    output.rename(site.root / "reports")
    original = tree(site.root)
    site.requests.clear()
    site.faults[target] = [fault, "persist"]

    result, output = publish("1.1.0")

    assert result.exit_code != 0
    assert "Could not read" in result.output
    assert "after 5 attempts" in result.output
    if fault == "503":
        assert "HTTP 503" in result.output
    assert site.statuses(target) == [fault] * 5
    assert len(delays) == 4
    assert delays == sorted(delays) and delays[-1] > delays[0] > 0
    assert not output.exists()
    assert tree(site.root) == original


@pytest.mark.parametrize("target", ["/reports/1.0.0/index.json", "/reports/1.0.0/files.json"])
def test_missing_retained_file_fails_without_retry(site, publish, delays, target):
    first, output = publish("1.0.0")
    assert first.exit_code == 0, first.output + repr(first.exception)
    output.rename(site.root / "reports")
    site.requests.clear()
    # If 404 were retried, the following response would wrongly make this succeed.
    site.faults[target] = ["404"]

    result, output = publish("1.1.0")

    assert result.exit_code != 0
    assert "Previously published report file is missing" in result.output
    assert site.statuses(target) == ["404"]
    assert delays == []
    assert not output.exists()


def test_first_publication_treats_missing_catalog_as_empty(site, publish, delays):
    result, _ = publish("1.0.0")
    assert result.exit_code == 0, result.output + repr(result.exception)
    assert site.statuses("/reports/index.json") == ["404", "404"]
    assert delays == []


@pytest.mark.parametrize("status", ["403", "501"])
def test_other_nontransient_errors_fail_without_retry(site, publish, delays, status):
    site.faults["/reports/index.json"] = [status]
    result, output = publish("1.0.0")
    assert result.exit_code != 0
    assert f"HTTP {status}" in result.output
    assert site.statuses("/reports/index.json") == [status]
    assert delays == []
    assert not output.exists()


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("3", 3.0),
        ("Thu, 01 Jan 1970 00:00:00 GMT", 0.0),
        ("invalid", None),
        ("nan", None),
        (None, None),
    ],
)
def test_retry_after_parsing(header, expected):
    headers = {} if header is None else {"Retry-After": header}
    assert versioned._retry_after(headers) == expected


def test_retry_after_is_honored_but_bounded(monkeypatch, delays):
    import email.message
    import io
    import urllib.error

    calls = []

    def fail(request, timeout):
        calls.append(request.full_url)
        headers = email.message.Message()
        value = "120" if response_limit[0] else "3"
        headers["Retry-After"] = value
        raise urllib.error.HTTPError(request.full_url, 503, "Unavailable", headers, io.BytesIO())

    response_limit = [False]
    monkeypatch.setattr(versioned.urllib.request, "urlopen", fail)
    previous = versioned._Previous("http://127.0.0.1", False)
    with pytest.raises(versioned.VersionedReportError, match="after 5 attempts"):
        previous.read("index.json")
    assert delays[-1] >= 3
    assert delays[0] == 3

    calls.clear()
    delays.clear()
    response_limit[0] = True
    with pytest.raises(versioned.VersionedReportError, match="Retry-After"):
        previous.read("index.json")
    assert len(calls) == 1
    assert delays == []
