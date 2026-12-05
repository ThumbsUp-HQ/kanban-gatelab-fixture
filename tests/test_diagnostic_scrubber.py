"""Unit tests for gatelab.diagnostic_scrubber."""

from __future__ import annotations

import pytest
from gatelab.diagnostic_scrubber import (
    REDACTED,
    SurrogateCharacterError,
    sanitize_diagnostic_bundle,
)


def test_scrubs_authorization_header_in_multiline_trace() -> None:
    payload = {"trace": "GET /v1/me\nAuthorization: Bearer secret-jwt-123\nHost: api"}
    cleaned = sanitize_diagnostic_bundle(payload)
    assert "secret-jwt-123" not in cleaned["trace"]
    assert f"Authorization: {REDACTED}" in cleaned["trace"]


def test_scrubs_cookie_header_case_insensitively() -> None:
    payload = {"log": "cookie: session=abc123; HttpOnly"}
    cleaned = sanitize_diagnostic_bundle(payload)
    assert "abc123" not in cleaned["log"]
    assert REDACTED in cleaned["log"]


def test_scrubs_x_api_key_header() -> None:
    payload = {"headers_raw": "X-Api-Key: sk_test_99999"}
    cleaned = sanitize_diagnostic_bundle(payload)
    assert "sk_test_99999" not in cleaned["headers_raw"]


def test_scrubs_pem_private_key_block() -> None:
    pem = (
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "MIIEowIBAAKCAQEA0123456789\n"
        "-----END RSA PRIVATE KEY-----"
    )
    cleaned = sanitize_diagnostic_bundle({"err": f"Key load failed:\n{pem}"})
    assert "MIIEowIBAAKCAQEA0123456789" not in cleaned["err"]
    assert REDACTED in cleaned["err"]


def test_scrubs_url_userinfo_credentials() -> None:
    payload = {"upstream": "https://admin:hunter2@db.internal:5432/app"}
    cleaned = sanitize_diagnostic_bundle(payload)
    assert "hunter2" not in cleaned["upstream"]
    assert "admin" not in cleaned["upstream"]
    assert cleaned["upstream"].startswith(f"https://{REDACTED}:{REDACTED}@db.internal")


def test_scrubs_http_url_userinfo_credentials() -> None:
    payload = {"upstream": "http://svc:tok99@proxy.local/hook"}
    cleaned = sanitize_diagnostic_bundle(payload)
    assert "tok99" not in cleaned["upstream"]


def test_scrubs_query_token_param() -> None:
    payload = {"url": "https://example.com/cb?token=secret_tok&ok=1"}
    cleaned = sanitize_diagnostic_bundle(payload)
    assert "secret_tok" not in cleaned["url"]
    assert "ok=1" in cleaned["url"]


def test_scrubs_query_api_key_param() -> None:
    payload = {"url": "https://example.com/v1?foo=bar&api_key=key_123"}
    cleaned = sanitize_diagnostic_bundle(payload)
    assert "key_123" not in cleaned["url"]
    assert "foo=bar" in cleaned["url"]


def test_scrubs_query_access_token_param() -> None:
    payload = {"url": "https://example.com/oauth?access_token=at_xyz"}
    cleaned = sanitize_diagnostic_bundle(payload)
    assert "at_xyz" not in cleaned["url"]


def test_scrubs_sensitive_dict_keys() -> None:
    payload = {
        "Authorization": "Bearer abc",
        "X-Api-Key": "secret",
        "nested": {"password": "pw", "safe": "ok"},
    }
    cleaned = sanitize_diagnostic_bundle(payload)
    assert cleaned["Authorization"] == REDACTED
    assert cleaned["X-Api-Key"] == REDACTED
    assert cleaned["nested"]["password"] == REDACTED
    assert cleaned["nested"]["safe"] == "ok"


def test_rejects_lone_high_surrogate_in_value() -> None:
    with pytest.raises(SurrogateCharacterError) as exc_info:
        sanitize_diagnostic_bundle({"msg": "bad-\ud800-text"})
    assert exc_info.value.code == "INVALID_UTF8_SURROGATE"


def test_rejects_lone_low_surrogate_in_value() -> None:
    with pytest.raises(SurrogateCharacterError):
        sanitize_diagnostic_bundle({"msg": "bad-\udfff-text"})


def test_rejects_lone_surrogate_in_nested_list_string() -> None:
    with pytest.raises(SurrogateCharacterError):
        sanitize_diagnostic_bundle({"items": ["ok", "bad-\udc00"]})


def test_rejects_lone_surrogate_under_sensitive_key() -> None:
    with pytest.raises(SurrogateCharacterError):
        sanitize_diagnostic_bundle({"token": "tok-\ud801"})


def test_rejects_lone_surrogate_in_list_dict_sensitive_key() -> None:
    with pytest.raises(SurrogateCharacterError):
        sanitize_diagnostic_bundle({"entries": [{"api_key": "k-\ud802"}]})


def test_does_not_mutate_top_level_dict() -> None:
    original = {"token": "abc", "meta": {"env": "prod", "api_key": "xyz"}}
    cleaned = sanitize_diagnostic_bundle(original)
    assert original["token"] == "abc"
    assert original["meta"]["api_key"] == "xyz"
    assert cleaned["token"] == REDACTED
    assert cleaned["meta"]["api_key"] == REDACTED


def test_handles_list_of_dicts_and_scalars() -> None:
    payload = {"events": [{"msg": "https://u:p@host/x"}, {"token": "t1"}], "count": 2}
    cleaned = sanitize_diagnostic_bundle(payload)
    assert "p@" not in cleaned["events"][0]["msg"]
    assert cleaned["events"][1]["token"] == REDACTED
    assert cleaned["count"] == 2


def test_handles_tuple_values() -> None:
    payload = {"urls": ("https://u:p@host/1", "plain")}
    cleaned = sanitize_diagnostic_bundle(payload)
    assert cleaned["urls"] == (f"https://{REDACTED}:{REDACTED}@host/1", "plain")


def test_non_dict_payload_raises_type_error() -> None:
    with pytest.raises(TypeError, match="dict"):
        sanitize_diagnostic_bundle(["not", "a", "dict"])  # type: ignore[arg-type]


def test_preserves_non_string_primitives() -> None:
    payload = {"ok": True, "code": 500, "extra": None}
    assert sanitize_diagnostic_bundle(payload) == payload
