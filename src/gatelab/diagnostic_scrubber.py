"""Diagnostic bundle sanitizer for secret redaction and UTF-8 surrogate safety."""

from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"

_HEADER_LINE_RE = re.compile(
    r"(?im)^(\s*(?:authorization|cookie|set-cookie|x-api-key)\s*:\s*)(.+)$"
)
_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]+-----.*?-----END [A-Z0-9 ]+-----",
    re.DOTALL,
)
_URL_CREDENTIALS_RE = re.compile(r"(https?://)([^/\s:@]+):([^/\s@]+)@")
_QUERY_SECRET_RE = re.compile(
    r"([?&](?:token|api_key|access_token)=)([^&\s'\"]+)"
)
_SENSITIVE_KEY_NAMES = frozenset(
    {
        "authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "api_key",
        "access_token",
        "client_secret",
        "password",
        "secret",
        "token",
    }
)


class SurrogateCharacterError(ValueError):
    """Raised when a string contains an unpaired UTF-16 surrogate code point."""

    def __init__(self, message: str = "INVALID_UTF8_SURROGATE") -> None:
        super().__init__(message)
        self.code = "INVALID_UTF8_SURROGATE"


def _check_no_surrogates(text: str) -> None:
    for ch in text:
        code = ord(ch)
        if 0xD800 <= code <= 0xDFFF:
            raise SurrogateCharacterError("INVALID_UTF8_SURROGATE")


def _scrub_string(text: str) -> str:
    _check_no_surrogates(text)
    cleaned = _PEM_BLOCK_RE.sub(REDACTED, text)
    cleaned = _HEADER_LINE_RE.sub(rf"\1{REDACTED}", cleaned)
    cleaned = _URL_CREDENTIALS_RE.sub(rf"\1{REDACTED}:{REDACTED}@", cleaned)
    cleaned = _QUERY_SECRET_RE.sub(rf"\1{REDACTED}", cleaned)
    return cleaned


def _scrub_dict(mapping: dict[Any, Any]) -> dict[Any, Any]:
    result: dict[Any, Any] = {}
    for key, val in mapping.items():
        if isinstance(key, str) and key.lower() in _SENSITIVE_KEY_NAMES:
            if isinstance(val, str):
                _check_no_surrogates(val)
            result[key] = REDACTED
        else:
            result[key] = _scrub_value(val)
    return result


def _scrub_list(items: list[Any]) -> list[Any]:
    result: list[Any] = []
    for item in items:
        if isinstance(item, dict):
            for k, v in list(item.items()):
                if isinstance(k, str) and k.lower() in _SENSITIVE_KEY_NAMES:
                    if isinstance(v, str):
                        _check_no_surrogates(v)
                    item[k] = REDACTED
                else:
                    item[k] = _scrub_value(v)
            result.append(item)
        else:
            result.append(_scrub_value(item))
    return result


def _scrub_value(value: Any) -> Any:
    if isinstance(value, str):
        return _scrub_string(value)
    if isinstance(value, dict):
        return _scrub_dict(value)
    if isinstance(value, list):
        return _scrub_list(value)
    if isinstance(value, tuple):
        return tuple(_scrub_value(item) for item in value)
    return value


def sanitize_diagnostic_bundle(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a sanitized copy of a diagnostic bundle with secrets redacted."""
    if not isinstance(payload, dict):
        raise TypeError("Diagnostic bundle payload must be a dict")
    return _scrub_dict(payload)
