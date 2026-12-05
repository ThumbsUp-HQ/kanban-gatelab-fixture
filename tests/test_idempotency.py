"""Unit tests for gatelab.idempotency."""

from __future__ import annotations

import pytest
from gatelab.idempotency import (
    MAX_IDEMPOTENCY_KEY_LENGTH,
    IdempotencyConflictError,
    IdempotencyStore,
    InvalidIdempotencyKeyError,
)


class _FakeClock:
    def __init__(self, initial: float = 1000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_initial_execution_stores_and_returns_key_header() -> None:
    store = IdempotencyStore()
    calls = 0

    def handler() -> tuple[int, dict[str, str], dict[str, str]]:
        nonlocal calls
        calls += 1
        return 201, {"id": "iss_1"}, {"Content-Type": "application/json"}

    resp = store.execute("req-001", {"title": "Create item"}, handler)
    assert calls == 1
    assert resp.status_code == 201
    assert resp.body == {"id": "iss_1"}
    assert resp.headers["Idempotency-Key"] == "req-001"
    assert resp.headers["Content-Type"] == "application/json"


def test_replay_returns_cached_response_without_reinvoking_handler() -> None:
    store = IdempotencyStore()
    calls = 0

    def handler() -> tuple[int, dict[str, str], None]:
        nonlocal calls
        calls += 1
        return 200, {"ok": True}, None

    first = store.execute("req-002", {"a": 1, "b": 2}, handler)
    second = store.execute("req-002", {"b": 2, "a": 1}, handler)
    assert calls == 1
    assert first.body == second.body
    assert second.headers["Idempotency-Key"] == "req-002"
    assert second.headers["X-Idempotency-Replayed"] == "true"


def test_payload_mismatch_raises_409_conflict() -> None:
    store = IdempotencyStore()
    store.execute("req-003", {"amount": 100}, lambda: (201, {"ok": True}, None))

    with pytest.raises(IdempotencyConflictError) as exc_info:
        store.execute("req-003", {"amount": 200}, lambda: (201, {"ok": True}, None))

    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "IDEMPOTENCY_PAYLOAD_MISMATCH"


def test_expired_entry_allows_reexecution() -> None:
    clock = _FakeClock()
    store = IdempotencyStore(ttl_seconds=60, clock=clock)
    calls = 0

    def handler() -> tuple[int, dict[str, int], None]:
        nonlocal calls
        calls += 1
        return 200, {"attempt": calls}, None

    first = store.execute("req-004", "body", handler)
    clock.advance(61)
    second = store.execute("req-004", "body", handler)

    assert calls == 2
    assert first.body == {"attempt": 1}
    assert second.body == {"attempt": 2}
    assert "X-Idempotency-Replayed" not in second.headers


def test_purge_expired_removes_only_stale_entries() -> None:
    clock = _FakeClock()
    store = IdempotencyStore(ttl_seconds=30, clock=clock)
    store.execute("k1", b"one", lambda: (200, 1, None))
    clock.advance(15)
    store.execute("k2", b"two", lambda: (200, 2, None))
    clock.advance(20)

    purged = store.purge_expired()
    assert purged == 1
    assert store.execute("k2", b"two", lambda: (200, 99, None)).body == 2


def test_empty_key_rejected() -> None:
    store = IdempotencyStore()
    with pytest.raises(InvalidIdempotencyKeyError) as exc_info:
        store.execute("", b"{}", lambda: (200, {}, None))
    assert exc_info.value.status_code == 400


def test_overlong_key_rejected() -> None:
    store = IdempotencyStore()
    too_long = "x" * (MAX_IDEMPOTENCY_KEY_LENGTH + 1)
    with pytest.raises(InvalidIdempotencyKeyError):
        store.execute(too_long, b"{}", lambda: (200, {}, None))


def test_max_length_key_accepted() -> None:
    store = IdempotencyStore()
    exact = "x" * MAX_IDEMPOTENCY_KEY_LENGTH
    resp = store.execute(exact, b"{}", lambda: (200, {"ok": True}, None))
    assert resp.headers["Idempotency-Key"] == exact


def test_non_ascii_key_rejected() -> None:
    store = IdempotencyStore()
    with pytest.raises(InvalidIdempotencyKeyError):
        store.execute("key-\u00e9", b"{}", lambda: (200, {}, None))


def test_control_char_in_key_rejected() -> None:
    store = IdempotencyStore()
    with pytest.raises(InvalidIdempotencyKeyError):
        store.execute("key\nline", b"{}", lambda: (200, {}, None))


def test_none_and_bytes_payload_fingerprinting() -> None:
    store = IdempotencyStore()
    r1 = store.execute("none-key", None, lambda: (204, None, None))
    r2 = store.execute("none-key", b"", lambda: (204, None, None))
    assert r1.status_code == 204
    assert r2.headers["X-Idempotency-Replayed"] == "true"


def test_non_positive_ttl_raises_value_error() -> None:
    with pytest.raises(ValueError):
        IdempotencyStore(ttl_seconds=0)
