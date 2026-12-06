"""Constant-time HMAC-SHA256 webhook signature verifier with key zeroization."""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Self

__all__ = [
    "DEFAULT_MAX_SKEW_SECONDS",
    "VerifiedWebhook",
    "WebhookAuthError",
    "WebhookSignatureVerifier",
    "compute_webhook_signature",
]

DEFAULT_MAX_SKEW_SECONDS: Final[int] = 300
_SIGNATURE_RE: Final[re.Pattern[str]] = re.compile(r"\Asha256=([0-9a-f]{64})\Z")
_DIGITS_RE: Final[re.Pattern[str]] = re.compile(r"\A[0-9]+\Z")


class WebhookAuthError(Exception):
    """Raised when webhook signature or timestamp verification fails."""

    def __init__(self, message: str, *, code: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class VerifiedWebhook:
    """Metadata returned after a webhook payload passes HMAC and skew checks."""

    timestamp: int
    skew_seconds: int
    signature_hex: str


def compute_webhook_signature(
    secret: bytes | bytearray,
    timestamp: int,
    raw_body: bytes,
) -> str:
    """Compute canonical ``sha256=<hex>`` HMAC-SHA256 signature for ``ts.raw_body``."""
    if isinstance(timestamp, bool) or not isinstance(timestamp, int) or timestamp < 0:
        raise WebhookAuthError(
            "Timestamp must be a non-negative integer",
            code="INVALID_TIMESTAMP",
        )
    if not secret:
        raise ValueError("Webhook signing secret must not be empty")
    signed_payload = f"{timestamp}.".encode("ascii") + raw_body
    digest = hmac.new(bytes(secret), signed_payload, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


class WebhookSignatureVerifier:
    """Stateful HMAC-SHA256 webhook verifier backed by zeroizable mutable key storage."""

    def __init__(
        self,
        secret: bytes | bytearray,
        *,
        max_skew_seconds: int = DEFAULT_MAX_SKEW_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if not isinstance(secret, (bytes, bytearray)) or len(secret) == 0:
            raise ValueError("Webhook signing secret must be non-empty bytes or bytearray")
        if isinstance(max_skew_seconds, bool) or max_skew_seconds < 0:
            raise ValueError("max_skew_seconds must be a non-negative integer")
        self._secret = bytearray(secret)
        self._max_skew_seconds = max_skew_seconds
        self._clock: Callable[[], float] = clock or time.time
        self._closed = False

    @property
    def is_closed(self) -> bool:
        """Return True once secret key material has been zeroized."""
        return self._closed

    def close(self) -> None:
        """Overwrite mutable secret bytes with zeros and mark verifier closed."""
        if not self._closed:
            for index in range(len(self._secret)):
                self._secret[index] = 0
            self._secret.clear()
            self._closed = True

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def verify(
        self,
        *,
        timestamp_header: str | None,
        signature_header: str | None,
        raw_body: bytes,
    ) -> VerifiedWebhook:
        """Verify replay window, signature format, and constant-time HMAC-SHA256."""
        if self._closed:
            raise WebhookAuthError(
                "Webhook verifier key material has been zeroized",
                code="KEY_ZEROIZED",
            )
        timestamp = self._parse_timestamp(timestamp_header)
        now_seconds = int(self._clock())
        skew = abs(now_seconds - timestamp)
        if skew > self._max_skew_seconds:
            raise WebhookAuthError(
                f"Webhook timestamp skew {skew}s exceeds {self._max_skew_seconds}s limit",
                code="TIMESTAMP_EXPIRED",
            )

        sig_hex = self._parse_signature(signature_header)
        signed_payload = f"{timestamp}.".encode("ascii") + raw_body
        expected_hex = hmac.new(self._secret, signed_payload, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig_hex, expected_hex):
            raise WebhookAuthError(
                "Webhook HMAC-SHA256 signature mismatch",
                code="SIGNATURE_MISMATCH",
            )
        return VerifiedWebhook(
            timestamp=timestamp,
            skew_seconds=skew,
            signature_hex=sig_hex,
        )

    @staticmethod
    def _parse_timestamp(raw_header: str | None) -> int:
        if not isinstance(raw_header, str):
            raise WebhookAuthError(
                "Missing or non-string X-Webhook-Timestamp header",
                code="TIMESTAMP_EXPIRED",
            )
        stripped = raw_header.strip()
        if not _DIGITS_RE.match(stripped):
            raise WebhookAuthError(
                "X-Webhook-Timestamp must be a base-10 epoch integer",
                code="TIMESTAMP_EXPIRED",
            )
        return int(stripped)

    @staticmethod
    def _parse_signature(raw_header: str | None) -> str:
        if not isinstance(raw_header, str):
            raise WebhookAuthError(
                "Missing X-Webhook-Signature header",
                code="MALFORMED_SIGNATURE",
            )
        match = _SIGNATURE_RE.match(raw_header)
        if match is None:
            raise WebhookAuthError(
                "Signature must match sha256=<64-lowercase-hex>",
                code="MALFORMED_SIGNATURE",
            )
        return match.group(1)
