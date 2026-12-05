"""Unit tests for gatelab.ratelimit."""

from __future__ import annotations

import pytest
from gatelab.ratelimit import PayloadTooLargeError, SlidingWindowLimiter


class _FakeClock:
    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_allows_first_100_requests_and_decrements_remaining() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowLimiter(clock=clock)

    first = limiter.handle_request("client-1", b"hello")
    assert first["status_code"] == 200
    assert first["headers"] == {"X-RateLimit-Remaining": "99"}

    for _ in range(98):
        limiter.handle_request("client-1", b"hello")

    hundredth = limiter.handle_request("client-1", b"hello")
    assert hundredth["status_code"] == 200
    assert hundredth["headers"] == {"X-RateLimit-Remaining": "0"}


def test_101st_request_returns_429_with_retry_after() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowLimiter(clock=clock)

    for _ in range(100):
        limiter.handle_request("client-2", b"{}")

    blocked = limiter.handle_request("client-2", b"{}")
    assert blocked["status_code"] == 429
    assert blocked["code"] == "RATE_LIMIT_EXCEEDED"
    assert blocked["headers"]["X-RateLimit-Remaining"] == "0"
    assert int(blocked["headers"]["Retry-After"]) == 60


def test_window_expiration_restores_quota() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowLimiter(limit=2, window_seconds=10.0, clock=clock)

    assert limiter.handle_request("k", b"1")["status_code"] == 200
    clock.advance(4.0)
    assert limiter.handle_request("k", b"2")["status_code"] == 200

    blocked = limiter.handle_request("k", b"3")
    assert blocked["status_code"] == 429
    assert blocked["headers"]["Retry-After"] == "6"

    clock.advance(6.1)
    allowed = limiter.handle_request("k", b"4")
    assert allowed["status_code"] == 200


def test_keys_are_isolated() -> None:
    limiter = SlidingWindowLimiter(limit=1)
    assert limiter.handle_request("tenant-a", b"x")["status_code"] == 200
    assert limiter.handle_request("tenant-a", b"x")["status_code"] == 429
    assert limiter.handle_request("tenant-b", b"x")["status_code"] == 200


def test_payload_under_limit_succeeds() -> None:
    limiter = SlidingWindowLimiter()
    resp = limiter.handle_request("client-3", b"a" * 65535)
    assert resp["status_code"] == 200


def test_payload_over_limit_raises_413() -> None:
    limiter = SlidingWindowLimiter()
    with pytest.raises(PayloadTooLargeError) as exc_info:
        limiter.handle_request("client-4", b"a" * 65537)
    assert exc_info.value.status_code == 413
    assert exc_info.value.code == "PAYLOAD_TOO_LARGE"


def test_async_accepted_returns_202() -> None:
    limiter = SlidingWindowLimiter()
    resp = limiter.handle_request("client-5", b'{"job":"sync"}', async_accepted=True)
    assert resp["status_code"] == 202
    assert resp["body"] == {"accepted": True}


def test_empty_payload_succeeds() -> None:
    limiter = SlidingWindowLimiter()
    resp = limiter.handle_request("client-6", b"")
    assert resp["status_code"] == 200


def test_invalid_limit_raises_value_error() -> None:
    with pytest.raises(ValueError, match="limit"):
        SlidingWindowLimiter(limit=0)


def test_invalid_window_raises_value_error() -> None:
    with pytest.raises(ValueError, match="window_seconds"):
        SlidingWindowLimiter(window_seconds=-1.0)
