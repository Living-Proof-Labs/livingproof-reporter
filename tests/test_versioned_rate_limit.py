# SPDX-License-Identifier: Apache-2.0
"""Rate limiting while carrying reports forward from a published site."""

import threading
import time
import urllib.parse
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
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
    if retry_after is None:
        # Longer backoff than for other server errors: at least 31 seconds in total.
        assert sum(clock.sleeps) >= 31
        assert clock.sleeps[0] >= 1
    elif retry_after == "4":
        assert max(clock.sleeps) == 4
    else:
        assert max(clock.sleeps) == 60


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
