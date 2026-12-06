"""Authenticated base64url keyset cursor codec with composite DESC tie-breaking."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

__all__ = [
    "MAX_PAGE_LIMIT",
    "MIN_PAGE_LIMIT",
    "CursorPage",
    "CursorRecord",
    "InvalidPaginationError",
    "KeysetCursor",
    "decode_cursor",
    "encode_cursor",
    "paginate_records",
]

MIN_PAGE_LIMIT: Final[int] = 1
MAX_PAGE_LIMIT: Final[int] = 100
_CURSOR_VERSION: Final[int] = 1
_HMAC_TAG_BYTES: Final[int] = 32


class InvalidPaginationError(Exception):
    """Raised when pagination limit or authenticated keyset cursor is invalid."""

    def __init__(self, message: str, *, code: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class KeysetCursor:
    """Decoded composite keyset cursor for ``(created_at_us DESC, record_id DESC)``."""

    created_at_us: int
    record_id: str


@dataclass(frozen=True)
class CursorRecord:
    """Record ordered by microsecond timestamp and tie-breaker record ID."""

    created_at_us: int
    record_id: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class CursorPage:
    """Paginated slice of ordered records and optional next authenticated cursor."""

    items: list[CursorRecord]
    next_cursor: str | None


def _validate_secret(secret: bytes) -> None:
    if not isinstance(secret, (bytes, bytearray)) or len(secret) == 0:
        raise ValueError("Cursor HMAC secret must be non-empty bytes")


def _assert_no_lone_surrogates(value: str) -> None:
    for ch in value:
        code = ord(ch)
        if 0xD800 <= code <= 0xDFFF:
            raise InvalidPaginationError(
                "Cursor record_id contains invalid UTF-16 lone surrogate",
                code="INVALID_CURSOR",
            )


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(token: str) -> bytes:
    if not isinstance(token, str) or not token or not token.isascii():
        raise InvalidPaginationError("Malformed cursor encoding", code="INVALID_CURSOR")
    padding = "=" * ((4 - len(token) % 4) % 4)
    try:
        return base64.urlsafe_b64decode(token + padding)
    except (ValueError, TypeError) as exc:
        raise InvalidPaginationError("Invalid base64url cursor", code="INVALID_CURSOR") from exc


def encode_cursor(
    cursor: KeysetCursor,
    *,
    secret: bytes,
) -> str:
    """Encode and HMAC-SHA256 authenticate a keyset cursor as base64url."""
    _validate_secret(secret)
    if isinstance(cursor.created_at_us, bool) or not isinstance(cursor.created_at_us, int):
        raise InvalidPaginationError("Cursor timestamp must be an int", code="INVALID_CURSOR")
    if cursor.created_at_us < 0:
        raise InvalidPaginationError("Cursor timestamp must be non-negative", code="INVALID_CURSOR")
    if not isinstance(cursor.record_id, str) or not cursor.record_id:
        raise InvalidPaginationError("Cursor record_id must be non-empty", code="INVALID_CURSOR")
    _assert_no_lone_surrogates(cursor.record_id)

    payload_bytes = json.dumps(
        {
            "v": _CURSOR_VERSION,
            "ts": cursor.created_at_us,
            "id": cursor.record_id,
        },
        separators=(",", ":"),
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")
    tag = hmac.new(bytes(secret), payload_bytes, hashlib.sha256).digest()
    return f"{_b64url_encode(payload_bytes)}.{_b64url_encode(tag)}"


def decode_cursor(
    token: str,
    *,
    secret: bytes,
) -> KeysetCursor:
    """Verify HMAC-SHA256 authenticity and decode a base64url keyset cursor."""
    _validate_secret(secret)
    if not isinstance(token, str) or token.count(".") != 1:
        raise InvalidPaginationError("Cursor must have payload.tag format", code="INVALID_CURSOR")
    payload_b64, tag_b64 = token.split(".", 1)
    payload_bytes = _b64url_decode(payload_b64)
    tag_bytes = _b64url_decode(tag_b64)

    if len(tag_bytes) != _HMAC_TAG_BYTES:
        raise InvalidPaginationError("Invalid cursor MAC length", code="INVALID_CURSOR")

    expected_tag = hmac.new(bytes(secret), payload_bytes, hashlib.sha256).digest()
    if not hmac.compare_digest(tag_bytes, expected_tag):
        raise InvalidPaginationError("Cursor signature verification failed", code="INVALID_CURSOR")

    try:
        parsed = json.loads(payload_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidPaginationError("Corrupted cursor JSON", code="INVALID_CURSOR") from exc

    if not isinstance(parsed, dict) or parsed.get("v") != _CURSOR_VERSION:
        raise InvalidPaginationError("Unsupported cursor version", code="INVALID_CURSOR")

    ts = parsed.get("ts")
    record_id = parsed.get("id")
    if isinstance(ts, bool) or not isinstance(ts, int) or ts < 0:
        raise InvalidPaginationError("Invalid cursor timestamp", code="INVALID_CURSOR")
    if not isinstance(record_id, str) or not record_id:
        raise InvalidPaginationError("Invalid cursor record_id", code="INVALID_CURSOR")
    _assert_no_lone_surrogates(record_id)
    return KeysetCursor(created_at_us=ts, record_id=record_id)


def paginate_records(
    records: Sequence[CursorRecord],
    *,
    secret: bytes,
    cursor: str | None = None,
    limit: int = 50,
) -> CursorPage:
    """Paginate records in lossless ``(created_at_us DESC, record_id DESC)`` order."""
    _validate_secret(secret)
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise InvalidPaginationError("Pagination limit must be an integer", code="INVALID_PAGE_LIMIT")
    if limit < MIN_PAGE_LIMIT or limit > MAX_PAGE_LIMIT:
        raise InvalidPaginationError(
            f"Pagination limit {limit} must be between {MIN_PAGE_LIMIT} and {MAX_PAGE_LIMIT}",
            code="INVALID_PAGE_LIMIT",
        )

    decoded = decode_cursor(cursor, secret=secret) if cursor is not None else None
    ordered = sorted(
        records,
        key=lambda rec: (rec.created_at_us, rec.record_id),
        reverse=True,
    )

    if decoded is not None:
        cutoff = (decoded.created_at_us, decoded.record_id)
        filtered = [rec for rec in ordered if (rec.created_at_us, rec.record_id) < cutoff]
    else:
        filtered = ordered

    page_items = list(filtered[:limit])
    has_more = len(filtered) > limit
    next_cursor = (
        encode_cursor(
            KeysetCursor(
                created_at_us=page_items[-1].created_at_us,
                record_id=page_items[-1].record_id,
            ),
            secret=secret,
        )
        if has_more and page_items
        else None
    )
    return CursorPage(items=page_items, next_cursor=next_cursor)
