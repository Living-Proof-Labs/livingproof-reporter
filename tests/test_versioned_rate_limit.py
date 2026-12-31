# SPDX-License-Identifier: Apache-2.0
"""Rate limiting while carrying reports forward from a published site."""

import io
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email.message import Message
from email.utils import format_datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from click.testing import CliRunner
from livingproof_results import copy_golden

from livingproof_reporter import versioned
from livingproof_reporter.cli import report

TARGET = "/reports/1.0.0/index.json"


class Clock:
    time_ns = staticmethod(time.time_ns)

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []
        self.lock = threading.Lock()

    def monotonic(self) -> float:
        with self.lock:
            return self.now

    def sleep(self, seconds: float) -> None:
        with self.lock:
            self.sleeps.append(seconds)
            self.now += seconds


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class Site:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.Lock()
        self.target_statuses: list[int] = []
        self.mode = "normal"
        self.retry_after: str | None = None
        self.active = 0
        self.peak = 0
        self.peak_after_limit = 0
        self.limited = False
        site = self

        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                path = urllib.parse.urlsplit(self.path).path
                with site.lock:
                    site.active += 1
                    site.peak = max(site.peak, site.active)
                    if site.limited:
                        site.peak_after_limit = max(site.peak_after_limit, site.active)
                    limited = path == TARGET and (
                        site.mode == "persistent"
                        or (site.mode == "temporary" and not site.target_statuses)
                    )
                    if limited:
                        site.limited = True
                    if path == TARGET:
                        site.target_statuses.append(429 if limited else 200)
                try:
                    if limited:
                        self.send_response(429)
                        if site.retry_after is not None:
                            self.send_header("Retry-After", site.retry_after)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    if site.mode != "normal":
                        time.sleep(0.01)
                    super().do_GET()
                finally:
                    with site.lock:
                        site.active -= 1

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(root)))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()


@pytest.fixture
def clock(monkeypatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(versioned, "time", ClockInstance(c))
    return c


class ClockInstance:
    def __init__(self, clock: Clock) -> None:
        self.time_ns = clock.time_ns
        self.monotonic = clock.monotonic
        self.sleep = clock.sleep


@pytest.fixture
def site(tmp_path) -> Iterator[Site]:
    root = tmp_path / "site"
    root.mkdir()
    s = Site(root)
    yield s
    s.server.shutdown()
    s.server.server_close()
    s.thread.join()


@pytest.fixture
def publisher(tmp_path, site, clock):
    results = Path(copy_golden(tmp_path / "results"))

    def publish(name: str, number: str):
        output = tmp_path / name / "reports"
        result = CliRunner().invoke(
            report,
            [
                "versioned",
                "--version",
                number,
                "--results-dir",
                str(results),
                "--output",
                str(output),
                "--previous-site",
                f"http://127.0.0.1:{site.server.server_address[1]}/",
            ],
        )
        return result, output

    first, output = publish("first", "1.0.0")
    assert first.exit_code == 0, first.output + repr(first.exception)
    output.rename(site.root / "reports")
    return publish


@pytest.mark.parametrize("header_kind", ["seconds", "date", "excessive"])
def test_429_with_retry_after_then_200(site, publisher, clock, header_kind):
    original = tree(site.root / "reports/1.0.0")
    site.mode = "temporary"
    if header_kind == "seconds":
        site.retry_after = "12"
        expected = 12.0
    elif header_kind == "date":
        site.retry_after = format_datetime(datetime.now(UTC) + timedelta(seconds=20), usegmt=True)
        expected = 20.0
    else:
        site.retry_after = "3600"
        expected = 60.0

    result, output = publisher("second", "1.1.0")

    assert result.exit_code == 0, result.output + repr(result.exception)
    assert site.target_statuses == [429, 200]
    assert tree(output / "1.0.0") == original
    assert clock.sleeps
    assert expected - 1.5 <= max(clock.sleeps) <= min(60.0, expected + 0.5)
    assert site.peak <= 8
    assert "Retrying GET reports/1.0.0/index.json (attempt 1/6): HTTP 429" in result.stderr
    assert "concurrency reduced from 8 to 2" in result.stderr
    assert "Recovered GET reports/1.0.0/index.json on attempt 2." in result.stderr
    if header_kind == "excessive":
        assert "Retry-After: 3600, capped at 60s" in result.stderr
    elif header_kind == "seconds":
        assert "Retry-After: 12" in result.stderr
        assert "capped at 60s" not in result.stderr
    else:
        assert f"Retry-After: {site.retry_after}" in result.stderr
        assert "capped at 60s" not in result.stderr


@pytest.mark.parametrize("retry_after", [None, "4", "3600"])
def test_persistent_429_fails_after_bounded_attempts(site, publisher, clock, retry_after):
    original = tree(site.root)
    site.mode = "persistent"
    site.retry_after = retry_after

    result, output = publisher("second", "1.1.0")

    assert result.exit_code != 0
    assert "Could not read" in result.output
    assert "HTTP 429" in result.output
    assert "gave up after 6 attempts" in result.output
    assert site.target_statuses == [429] * 6
    assert not output.exists()
    assert tree(site.root) == original
    assert all(0 <= delay <= 60 for delay in clock.sleeps)
    for attempt in range(1, 6):
        assert f"Retrying GET reports/1.0.0/index.json (attempt {attempt}/6): HTTP 429" in (
            result.stderr
        )
    assert "Failed GET reports/1.0.0/index.json (attempt 6/6): HTTP 429" in result.stderr
    assert result.stderr.count("concurrency reduced from 8 to 2") == 1
    assert "concurrency 2" in result.stderr
    if retry_after is None:
        # Longer backoff than for other server errors: at least 31 seconds in total.
        assert sum(clock.sleeps) >= 31
        assert clock.sleeps[0] >= 1
        assert "no Retry-After" in result.stderr
    elif retry_after == "4":
        assert max(clock.sleeps) == 4
        assert "Retry-After: 4" in result.stderr
        assert "capped at 60s" not in result.stderr
    else:
        assert max(clock.sleeps) == 60
        assert "Retry-After: 3600, capped at 60s" in result.stderr


def test_rate_limit_reduces_shared_concurrency_and_pauses_other_workers(site, clock):
    (site.root / "reports/1.0.0").mkdir(parents=True)
    (site.root / "reports/1.0.0/index.json").write_bytes(b"{}")
    (site.root / "reports/other.json").write_bytes(b"other")
    previous = versioned._Previous(f"http://127.0.0.1:{site.server.server_address[1]}/", False)

    # Simulate another worker receiving a rate limit without letting it wait yet.
    site.mode = "temporary"
    site.retry_after = "5"
    assert previous.read("1.0.0/index.json") == b"{}"
    assert previous._limit == 2

    previous._rate_limited(7)
    clock.sleeps.clear()
    assert previous.read("other.json") == b"other"
    assert clock.sleeps == [7]


def test_retry_after_details_and_sanitization():
    now = datetime(2026, 12, 31, 9, 0, 0, tzinfo=UTC)
    far_future = format_datetime(now + timedelta(seconds=120), usegmt=True)
    near_future = format_datetime(now + timedelta(seconds=12), usegmt=True)
    assert versioned._parse_retry_after_details({"Retry-After": "999"}) == ("999", 60.0, True)
    assert versioned._parse_retry_after_details({"Retry-After": "12"}) == ("12", 12.0, False)
    assert versioned._parse_retry_after_details({"Retry-After": far_future}, now=now) == (
        far_future,
        60.0,
        True,
    )
    assert versioned._parse_retry_after_details({"Retry-After": near_future}, now=now) == (
        near_future,
        12.0,
        False,
    )
    assert versioned._parse_retry_after_details(
        {"Retry-After": "bad\x1b[2J\x00\x07\x7f\nline"}
    ) == (
        "bad [2J line",
        None,
        False,
    )
    assert versioned._sanitize_log_text("a\x9b31mb") == "a 31mb"
    assert versioned._parse_retry_after_details({"Retry-After": ""}) == (None, None, False)
    assert versioned._parse_retry_after_details(None) == (None, None, False)
    assert versioned._format_retry_after("bad line", None, False) == (
        "Retry-After: bad line, unrecognized"
    )
    assert versioned._format_retry_after("999", 60.0, True) == "Retry-After: 999, capped at 60s"


def test_retry_logging_for_5xx_head_and_transport_errors(monkeypatch, capsys, clock):
    def headers(**values: str) -> Message:
        message = Message()
        for key, value in values.items():
            message[key] = value
        return message

    class _FakeResponse:
        def __init__(self, body: bytes, response_headers: dict[str, str] | None = None) -> None:
            self.body = body
            self.headers = response_headers or {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self) -> bytes:
            return self.body

    previous = versioned._Previous("https://user:secret@example.test", local_directory=False)
    calls = 0

    def flaky_503_head(request, timeout=60):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise urllib.error.HTTPError(
                request.full_url,
                503,
                "Service Unavailable",
                headers(**{"Retry-After": "2"}),
                io.BytesIO(),
            )
        return _FakeResponse(b"", {"Content-Length": "42"})

    monkeypatch.setattr(urllib.request, "urlopen", flaky_503_head)
    assert previous.read("1.0.0/index.json", head=True) == b"42"
    err = capsys.readouterr().err
    assert "Retrying HEAD reports/1.0.0/index.json (attempt 1/5): HTTP 503 (Retry-After: 2);" in (
        err
    )
    assert "Recovered HEAD reports/1.0.0/index.json on attempt 2." in err
    assert "user" not in err and "secret" not in err and "versioned-reports=" not in err

    calls = 0

    def flaky_urlerror(request, timeout=60):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise urllib.error.URLError("reset\x1b[31m\nby peer")
        return _FakeResponse(b"ok")

    monkeypatch.setattr(urllib.request, "urlopen", flaky_urlerror)
    assert previous.read("1.0.0/index.json") == b"ok"
    err = capsys.readouterr().err
    assert "Retrying GET reports/1.0.0/index.json (attempt 1/5): reset [31m by peer;" in err
    assert "Recovered GET reports/1.0.0/index.json on attempt 2." in err

    calls = 0

    def empty_errors(request, timeout=60):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise urllib.error.URLError("")
        if calls == 2:
            raise TimeoutError()
        return _FakeResponse(b"ok")

    monkeypatch.setattr(urllib.request, "urlopen", empty_errors)
    assert previous.read("1.0.0/index.json") == b"ok"
    err = capsys.readouterr().err
    assert "Retrying GET reports/1.0.0/index.json (attempt 1/5): URLError;" in err
    assert "Retrying GET reports/1.0.0/index.json (attempt 2/5): TimeoutError;" in err
    assert "Recovered GET reports/1.0.0/index.json on attempt 3." in err

    calls = 0

    def mixed_429_503(request, timeout=60):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise urllib.error.HTTPError(
                request.full_url, 429, "Too Many Requests", headers(), io.BytesIO()
            )
        if calls == 2:
            raise urllib.error.HTTPError(
                request.full_url, 503, "Service Unavailable", headers(), io.BytesIO()
            )
        return _FakeResponse(b"mixed")

    monkeypatch.setattr(urllib.request, "urlopen", mixed_429_503)
    assert previous.read("1.0.0/index.json") == b"mixed"
    err = capsys.readouterr().err
    assert "attempt 1/6): HTTP 429 (no Retry-After);" in err
    assert "attempt 2/5): HTTP 503 (no Retry-After);" in err
    assert "Recovered GET reports/1.0.0/index.json on attempt 3." in err
    assert "user" not in err and "secret" not in err and "versioned-reports=" not in err

    def persistent_503(request, timeout=60):
        raise urllib.error.HTTPError(
            request.full_url,
            503,
            "Service Unavailable",
            headers(),
            io.BytesIO(),
        )

    monkeypatch.setattr(urllib.request, "urlopen", persistent_503)
    with pytest.raises(versioned.VersionedReportError, match="HTTP 503"):
        previous.read("1.0.0/index.json")
    err = capsys.readouterr().err
    assert "Retrying GET reports/1.0.0/index.json (attempt 4/5): HTTP 503 (no Retry-After);" in err
    assert "Failed GET reports/1.0.0/index.json (attempt 5/5): HTTP 503 (no Retry-After);" in err

    def not_found(request, timeout=60):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", headers(), io.BytesIO())

    monkeypatch.setattr(urllib.request, "urlopen", not_found)
    assert previous.read("1.0.0/index.json") is None
    assert capsys.readouterr().err == ""

    def forbidden(request, timeout=60):
        raise urllib.error.HTTPError(
            request.full_url,
            403,
            "Forbidden",
            headers(),
            io.BytesIO(),
        )

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    with pytest.raises(versioned.VersionedReportError, match="HTTP 403"):
        previous.read("1.0.0/index.json")
    assert capsys.readouterr().err == ""
