"""Sliding-window rate limiter and request payload size guard."""

from __future__ import annotations

import math
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_LIMIT = 100
DEFAULT_WINDOW_SECONDS = 60.0
MAX_PAYLOAD_BYTES = 65536


class PayloadTooLargeError(Exception):
    """Raised when a request body exceeds the maximum permitted byte size."""

    def __init__(self, size: int, limit: int = MAX_PAYLOAD_BYTES) -> None:
        super().__init__(f"Payload size {size} exceeds limit of {limit} bytes")
        self.status_code = 413
        self.code = "PAYLOAD_TOO_LARGE"


@dataclass(frozen=True)
class RateLimitDecision:
    """Result of evaluating a request against the sliding window."""

    allowed: bool
    remaining: int
    retry_after: int


class SlidingWindowLimiter:
    """Per-key sliding-window rate limiter with payload size enforcement."""

    def __init__(
        self,
        *,
        limit: int = DEFAULT_LIMIT,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        max_payload_bytes: int = MAX_PAYLOAD_BYTES,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if limit <= 0:
            raise ValueError("limit must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.limit = limit
        self.window_seconds = window_seconds
        self.max_payload_bytes = max_payload_bytes
        self._clock = clock or time.monotonic
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, bucket: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def check(self, key: str) -> RateLimitDecision:
        """Record a request for key if under limit, or return retry-after metadata."""
        now = self._clock()
        bucket = self._buckets[key]
        self._prune(bucket, now)

        if len(bucket) >= self.limit:
            oldest = bucket[0]
            retry_after = max(1, math.ceil((oldest + self.window_seconds) - now))
            return RateLimitDecision(allowed=False, remaining=0, retry_after=retry_after)

        bucket.append(now)
        remaining = self.limit - len(bucket)
        return RateLimitDecision(allowed=True, remaining=remaining, retry_after=0)

    def handle_request(
        self,
        key: str,
        body: bytes,
        *,
        async_accepted: bool = False,
    ) -> dict[str, object]:
        """Validate payload size and rate limit, returning an HTTP response dict."""
        if len(body) >= self.max_payload_bytes:
            raise PayloadTooLargeError(len(body), self.max_payload_bytes)

        decision = self.check(key)
        if not decision.allowed:
            return {
                "status_code": 429,
                "code": "RATE_LIMIT_EXCEEDED",
                "headers": {
                    "Retry-After": str(decision.retry_after),
                    "X-RateLimit-Remaining": "0",
                },
            }

        if async_accepted:
            return {
                "status_code": 202,
                "body": {"accepted": True},
                "headers": {},
            }

        return {
            "status_code": 200,
            "body": {"ok": True},
            "headers": {
                "X-RateLimit-Remaining": str(decision.remaining),
            },
        }
