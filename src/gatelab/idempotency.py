"""Request idempotency store with SHA-256 payload fingerprinting."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

MAX_IDEMPOTENCY_KEY_LENGTH = 128


class IdempotencyError(Exception):
    """Base error for idempotency validation and conflict failures."""

    def __init__(self, message: str, *, status_code: int, code: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class InvalidIdempotencyKeyError(IdempotencyError):
    """Raised when the Idempotency-Key header is malformed."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=400, code="INVALID_IDEMPOTENCY_KEY")


class IdempotencyConflictError(IdempotencyError):
    """Raised when an idempotency key is reused with a different payload."""

    def __init__(self, message: str = "Idempotency key reused with different payload") -> None:
        super().__init__(message, status_code=409, code="IDEMPOTENCY_PAYLOAD_MISMATCH")


@dataclass(frozen=True)
class IdempotencyResponse:
    """HTTP-style response returned by IdempotencyStore."""

    status_code: int
    body: Any
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class _CachedEntry:
    fingerprint: str
    status_code: int
    body: Any
    headers: dict[str, str]
    expires_at: float


def _validate_key(key: str) -> None:
    if not key or len(key) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise InvalidIdempotencyKeyError(
            f"Idempotency-Key must be between 1 and {MAX_IDEMPOTENCY_KEY_LENGTH} characters"
        )
    if not all(32 <= ord(ch) <= 126 for ch in key):
        raise InvalidIdempotencyKeyError(
            "Idempotency-Key must contain only printable ASCII characters"
        )


def _compute_fingerprint(payload: bytes | str | dict[str, Any] | list[Any] | None) -> str:
    if payload is None:
        raw = b""
    elif isinstance(payload, bytes):
        raw = payload
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class IdempotencyStore:
    """In-memory TTL-backed idempotency store for mutating API endpoints."""

    def __init__(
        self,
        *,
        ttl_seconds: int = 3600,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self.ttl_seconds = ttl_seconds
        self._clock = clock or time.monotonic
        self._entries: dict[str, _CachedEntry] = {}

    def purge_expired(self) -> int:
        """Remove expired entries and return the number of purged records."""
        now = self._clock()
        expired = [k for k, entry in self._entries.items() if entry.expires_at <= now]
        for key in expired:
            del self._entries[key]
        return len(expired)

    def execute(
        self,
        key: str,
        payload: bytes | str | dict[str, Any] | list[Any] | None,
        handler: Callable[[], tuple[int, Any, dict[str, str] | None]],
    ) -> IdempotencyResponse:
        """Execute handler or return cached response for an idempotency key."""
        _validate_key(key)
        fingerprint = _compute_fingerprint(payload)
        now = self._clock()

        existing = self._entries.get(key)
        if existing is not None:
            if existing.expires_at <= now:
                del self._entries[key]
            else:
                if existing.fingerprint != fingerprint:
                    raise IdempotencyConflictError()
                replay_headers = dict(existing.headers)
                replay_headers["Idempotency-Key"] = key
                replay_headers["X-Idempotency-Replayed"] = "true"
                return IdempotencyResponse(
                    status_code=existing.status_code,
                    body=existing.body,
                    headers=replay_headers,
                )

        status_code, body, extra_headers = handler()
        stored_headers = dict(extra_headers or {})
        self._entries[key] = _CachedEntry(
            fingerprint=fingerprint,
            status_code=status_code,
            body=body,
            headers=stored_headers,
            expires_at=now + self.ttl_seconds,
        )

        response_headers = dict(stored_headers)
        response_headers["Idempotency-Key"] = key
        return IdempotencyResponse(
            status_code=status_code,
            body=body,
            headers=response_headers,
        )
