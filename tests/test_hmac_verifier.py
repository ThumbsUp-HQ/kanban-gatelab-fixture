"""Unit tests for gatelab.hmac_verifier."""

from __future__ import annotations

import pytest

from gatelab.hmac_verifier import (
    DEFAULT_MAX_SKEW_SECONDS,
    VerifiedWebhook,
    WebhookAuthError,
    WebhookSignatureVerifier,
    compute_webhook_signature,
)

SECRET = b"whsec_super_secret_32_byte_key_material"


def test_verify_valid_signature_at_exact_300s_boundaries() -> None:
    now = 1_700_000_500
    verifier = WebhookSignatureVerifier(SECRET, clock=lambda: float(now))
    body = b'{"event":"issue.updated","id":"GATELAB-11"}'

    for delta in (0, DEFAULT_MAX_SKEW_SECONDS, -DEFAULT_MAX_SKEW_SECONDS):
        ts = now + delta
        sig = compute_webhook_signature(SECRET, ts, body)
        verified = verifier.verify(
            timestamp_header=str(ts),
            signature_header=sig,
            raw_body=body,
        )
        assert isinstance(verified, VerifiedWebhook)
        assert verified.timestamp == ts
        assert verified.skew_seconds == abs(delta)
        assert verified.signature_hex == sig.removeprefix("sha256=")


def test_verify_rejects_expired_and_future_timestamps() -> None:
    now = 1_700_000_500
    verifier = WebhookSignatureVerifier(SECRET, clock=lambda: float(now))
    body = b"{}"

    for bad_ts in (now - 301, now + 301):
        sig = compute_webhook_signature(SECRET, bad_ts, body)
        with pytest.raises(WebhookAuthError) as exc_info:
            verifier.verify(
                timestamp_header=str(bad_ts),
                signature_header=sig,
                raw_body=body,
            )
        assert exc_info.value.code == "TIMESTAMP_EXPIRED"
        assert exc_info.value.status_code == 401


@pytest.mark.parametrize("bad_header", [None, "", "abc", "-100", "1700000500.5", "1e9"])
def test_verify_rejects_non_integer_timestamp_headers(bad_header: str | None) -> None:
    verifier = WebhookSignatureVerifier(SECRET, clock=lambda: 1_700_000_500.0)
    sig = compute_webhook_signature(SECRET, 1_700_000_500, b"{}")
    with pytest.raises(WebhookAuthError) as exc_info:
        verifier.verify(
            timestamp_header=bad_header,
            signature_header=sig,
            raw_body=b"{}",
        )
    assert exc_info.value.code == "TIMESTAMP_EXPIRED"


@pytest.mark.parametrize(
    "bad_sig",
    [
        None,
        "",
        "0" * 64,
        "sha512=" + ("a" * 64),
        "sha256=" + ("A" * 64),
        "sha256=" + ("a" * 63),
        "sha256=" + ("a" * 65),
        "sha256=" + ("g" * 64),
        " sha256=" + ("a" * 64),
        "sha256=" + ("a" * 64) + "\n",
    ],
)
def test_verify_rejects_malformed_signature_formats(bad_sig: str | None) -> None:
    now = 1_700_000_500
    verifier = WebhookSignatureVerifier(SECRET, clock=lambda: float(now))
    with pytest.raises(WebhookAuthError) as exc_info:
        verifier.verify(
            timestamp_header=str(now),
            signature_header=bad_sig,
            raw_body=b"{}",
        )
    assert exc_info.value.code == "MALFORMED_SIGNATURE"


def test_verify_rejects_signature_mismatch_on_tampered_body_or_key() -> None:
    now = 1_700_000_500
    verifier = WebhookSignatureVerifier(SECRET, clock=lambda: float(now))
    sig = compute_webhook_signature(SECRET, now, b'{"amount":100}')

    with pytest.raises(WebhookAuthError) as exc_info:
        verifier.verify(
            timestamp_header=str(now),
            signature_header=sig,
            raw_body=b'{"amount":999}',
        )
    assert exc_info.value.code == "SIGNATURE_MISMATCH"

    wrong_sig = compute_webhook_signature(b"wrong-key", now, b'{"amount":100}')
    with pytest.raises(WebhookAuthError) as exc_wrong:
        verifier.verify(
            timestamp_header=str(now),
            signature_header=wrong_sig,
            raw_body=b'{"amount":100}',
        )
    assert exc_wrong.value.code == "SIGNATURE_MISMATCH"


def test_close_zeroizes_key_material_and_blocks_post_close_calls() -> None:
    now = 1_700_000_500
    key_buf = bytearray(SECRET)
    verifier = WebhookSignatureVerifier(key_buf, clock=lambda: float(now))
    raw_internal = verifier._secret
    assert len(raw_internal) == len(SECRET)
    assert not verifier.is_closed

    verifier.close()
    assert verifier.is_closed
    assert len(raw_internal) == 0
    # Re-closing is idempotent
    verifier.close()

    sig = compute_webhook_signature(SECRET, now, b"{}")
    with pytest.raises(WebhookAuthError) as exc_info:
        verifier.verify(
            timestamp_header=str(now),
            signature_header=sig,
            raw_body=b"{}",
        )
    assert exc_info.value.code == "KEY_ZEROIZED"


def test_context_manager_closes_and_zeroizes_key() -> None:
    now = 1_700_000_500
    body = b"hello"
    sig = compute_webhook_signature(SECRET, now, body)
    with WebhookSignatureVerifier(SECRET, clock=lambda: float(now)) as verifier:
        assert verifier.verify(
            timestamp_header=str(now),
            signature_header=sig,
            raw_body=body,
        ).signature_hex == sig.removeprefix("sha256=")
    assert verifier.is_closed
    with pytest.raises(WebhookAuthError) as exc_info:
        verifier.verify(
            timestamp_header=str(now),
            signature_header=sig,
            raw_body=body,
        )
    assert exc_info.value.code == "KEY_ZEROIZED"


def test_constructor_and_helper_validation_errors() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        WebhookSignatureVerifier(b"")
    with pytest.raises(ValueError, match="non-negative"):
        WebhookSignatureVerifier(SECRET, max_skew_seconds=-1)
    with pytest.raises(ValueError, match="non-negative"):
        WebhookSignatureVerifier(SECRET, max_skew_seconds=True)
    with pytest.raises(ValueError, match="must not be empty"):
        compute_webhook_signature(b"", 100, b"{}")
    with pytest.raises(WebhookAuthError) as exc_info:
        compute_webhook_signature(SECRET, -1, b"{}")
    assert exc_info.value.code == "INVALID_TIMESTAMP"
    with pytest.raises(WebhookAuthError) as exc_bool:
        compute_webhook_signature(SECRET, True, b"{}")
    assert exc_bool.value.code == "INVALID_TIMESTAMP"
