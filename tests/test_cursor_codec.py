"""Unit tests for gatelab.cursor_codec."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json

import pytest

from gatelab.cursor_codec import (
    MAX_PAGE_LIMIT,
    MIN_PAGE_LIMIT,
    CursorPage,
    CursorRecord,
    InvalidPaginationError,
    KeysetCursor,
    decode_cursor,
    encode_cursor,
    paginate_records,
)

SECRET = b"cursor_hmac_signing_key_0123456789"


def _make_signed_token(payload_obj: object, secret: bytes = SECRET) -> str:
    payload_bytes = json.dumps(payload_obj, separators=(",", ":")).encode("utf-8")
    tag = hmac.new(secret, payload_bytes, hashlib.sha256).digest()
    p_b64 = base64.urlsafe_b64encode(payload_bytes).rstrip(b"=").decode("ascii")
    t_b64 = base64.urlsafe_b64encode(tag).rstrip(b"=").decode("ascii")
    return f"{p_b64}.{t_b64}"


def test_encode_decode_cursor_round_trip() -> None:
    cursor = KeysetCursor(created_at_us=1_700_000_123_456, record_id="rec-0099")
    token = encode_cursor(cursor, secret=SECRET)
    assert "=" not in token
    assert "." in token
    decoded = decode_cursor(token, secret=SECRET)
    assert decoded == cursor


def test_decode_rejects_tampered_payload_or_tag_or_wrong_secret() -> None:
    token = encode_cursor(KeysetCursor(created_at_us=500, record_id="rec-1"), secret=SECRET)
    payload_part, tag_part = token.split(".", 1)

    tampered_payload = base64.urlsafe_b64encode(b'{"id":"rec-9","ts":500,"v":1}').rstrip(
        b"="
    ).decode("ascii")
    for bad in (
        f"{tampered_payload}.{tag_part}",
        f"{payload_part}.{'A' * 43}",
        f"{payload_part}.YQ",
        "no-dot-token",
        "",
        "nonascii-\u00e9.tag",
        "!!!.!!!",
        "a.b",
    ):
        with pytest.raises(InvalidPaginationError) as exc_info:
            decode_cursor(bad, secret=SECRET)
        assert exc_info.value.code == "INVALID_CURSOR"

    with pytest.raises(InvalidPaginationError) as exc_wrong_key:
        decode_cursor(token, secret=b"different-secret")
    assert exc_wrong_key.value.code == "INVALID_CURSOR"


def test_decode_rejects_malformed_authenticated_payloads() -> None:
    bad_payloads: list[object] = [
        ["not-a-dict"],
        {"v": 99, "ts": 10, "id": "rec-1"},
        {"v": 1, "ts": -1, "id": "rec-1"},
        {"v": 1, "ts": True, "id": "rec-1"},
        {"v": 1, "ts": 10, "id": ""},
    ]
    for payload_obj in bad_payloads:
        token = _make_signed_token(payload_obj)
        with pytest.raises(InvalidPaginationError) as exc_info:
            decode_cursor(token, secret=SECRET)
        assert exc_info.value.code == "INVALID_CURSOR"

    raw_bytes = b"{not-valid-json"
    tag = hmac.new(SECRET, raw_bytes, hashlib.sha256).digest()
    raw_token = (
        base64.urlsafe_b64encode(raw_bytes).rstrip(b"=").decode("ascii")
        + "."
        + base64.urlsafe_b64encode(tag).rstrip(b"=").decode("ascii")
    )
    with pytest.raises(InvalidPaginationError) as exc_json:
        decode_cursor(raw_token, secret=SECRET)
    assert exc_json.value.code == "INVALID_CURSOR"


def test_encode_cursor_validation_errors() -> None:
    for bad_cursor in (
        KeysetCursor(created_at_us=-1, record_id="a"),
        KeysetCursor(created_at_us=True, record_id="a"),  # type: ignore[arg-type]
        KeysetCursor(created_at_us=10, record_id=""),
        KeysetCursor(created_at_us=10, record_id="bad-\ud800"),
    ):
        with pytest.raises(InvalidPaginationError) as exc_info:
            encode_cursor(bad_cursor, secret=SECRET)
        assert exc_info.value.code == "INVALID_CURSOR"

    with pytest.raises(ValueError, match="non-empty"):
        encode_cursor(KeysetCursor(1, "a"), secret=b"")


@pytest.mark.parametrize("bad_limit", [0, -5, 101, True, "10"])
def test_paginate_enforces_limit_bounds(bad_limit: object) -> None:
    with pytest.raises(InvalidPaginationError) as exc_info:
        paginate_records([], secret=SECRET, limit=bad_limit)  # type: ignore[arg-type]
    assert exc_info.value.code == "INVALID_PAGE_LIMIT"


def test_paginate_lossless_across_identical_timestamp_bursts() -> None:
    burst_ts = 1_700_000_000_000_000
    records = [
        CursorRecord(created_at_us=burst_ts, record_id=f"rec-{idx:02d}", payload={"n": idx})
        for idx in range(1, 8)
    ] + [
        CursorRecord(created_at_us=burst_ts - 10, record_id="rec-00", payload={"n": 0}),
        CursorRecord(created_at_us=burst_ts + 10, record_id="rec-99", payload={"n": 99}),
    ]

    collected: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        page = paginate_records(records, secret=SECRET, cursor=cursor, limit=3)
        assert isinstance(page, CursorPage)
        collected.extend(item.record_id for item in page.items)
        pages += 1
        if page.next_cursor is None:
            break
        cursor = page.next_cursor

    assert pages == 3
    assert collected == [
        "rec-99",
        "rec-07",
        "rec-06",
        "rec-05",
        "rec-04",
        "rec-03",
        "rec-02",
        "rec-01",
        "rec-00",
    ]


def test_paginate_boundary_limits_1_and_100() -> None:
    records = [
        CursorRecord(created_at_us=idx, record_id=f"id-{idx:03d}", payload={})
        for idx in range(MAX_PAGE_LIMIT)
    ]
    full_page = paginate_records(records, secret=SECRET, limit=MAX_PAGE_LIMIT)
    assert len(full_page.items) == MAX_PAGE_LIMIT
    assert full_page.next_cursor is None

    single_page = paginate_records(records, secret=SECRET, limit=MIN_PAGE_LIMIT)
    assert len(single_page.items) == 1
    assert single_page.items[0].record_id == "id-099"
    assert single_page.next_cursor is not None
