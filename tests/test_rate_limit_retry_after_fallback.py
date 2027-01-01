# SPDX-License-Identifier: Apache-2.0
"""HTTP 429 carry-forward retries back off unless the server asks for a positive delay."""

import io
import urllib.error
import urllib.request
from email.message import Message

import pytest

from livingproof_reporter import versioned


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def time_ns(self) -> int:
        return 1

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def carry_forward(monkeypatch, retry_after: str | None) -> tuple[Clock, versioned._Previous]:
    clock = Clock()
    monkeypatch.setattr(versioned, "time", clock)
    monkeypatch.setattr(versioned.random, "random", lambda: 1.0)
    calls = 0

    def urlopen(request, timeout=60):
        nonlocal calls
        calls += 1
        if calls <= 5:
            headers = Message()
            if retry_after is not None:
                headers["Retry-After"] = retry_after
            raise urllib.error.HTTPError(
                request.full_url, 429, "Too Many Requests", headers, io.BytesIO()
            )
        return io.BytesIO(b"ok")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    previous = versioned._Previous("https://example.test/", False)
    assert previous.read("1.0.0/index.json") == b"ok"
    assert calls == 6
    return clock, previous


def test_429_with_zero_retry_after_uses_exponential_cooldown(monkeypatch):
    clock, previous = carry_forward(monkeypatch, "0")
    assert clock.sleeps == [2.0, 4.0, 8.0, 16.0, 32.0]
    assert previous._cooldown_until == pytest.approx(clock.now)
    assert clock.now == pytest.approx(1062.0)


def test_429_without_retry_after_uses_exponential_cooldown(monkeypatch):
    clock, previous = carry_forward(monkeypatch, None)
    assert clock.sleeps == [2.0, 4.0, 8.0, 16.0, 32.0]
    assert previous._cooldown_until == pytest.approx(clock.now)
    assert clock.now == pytest.approx(1062.0)

    # Zero and missing headers must produce the same shared cooldown.
    zero_clock, _ = carry_forward(monkeypatch, "0")
    assert zero_clock.sleeps == clock.sleeps


@pytest.mark.parametrize(
    "retry_after", ["not-a-date", "", "nan", "-5", "Wed, 21 Oct 2015 07:28:00 GMT"]
)
def test_429_with_unusable_retry_after_uses_exponential_cooldown(monkeypatch, retry_after):
    clock, _ = carry_forward(monkeypatch, retry_after)
    assert clock.sleeps == [2.0, 4.0, 8.0, 16.0, 32.0]


@pytest.mark.parametrize(("retry_after", "expected"), [("4", 4.0), ("12", 12.0), ("3600", 60.0)])
def test_429_honours_positive_retry_after(monkeypatch, retry_after, expected):
    clock, _ = carry_forward(monkeypatch, retry_after)
    assert clock.sleeps == [expected] * 5
