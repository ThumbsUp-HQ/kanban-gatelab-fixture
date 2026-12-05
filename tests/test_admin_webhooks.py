"""Unit tests for gatelab.admin_webhooks."""

from __future__ import annotations

import httpx
import pytest
from gatelab.admin_webhooks import (
    CallerContext,
    WebhookAdminError,
    trigger_test_delivery,
    validate_webhook_target,
)


def _admin_aal2() -> CallerContext:
    return CallerContext(user_id="adm-1", is_authenticated=True, is_admin=True, aal_level=2)


def _public_resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


def test_validate_target_accepts_public_https_for_aal2_admin() -> None:
    result = validate_webhook_target(
        _admin_aal2(),
        "https://hooks.example.com/events",
        resolver=_public_resolver,
    )
    assert result["valid"] is True
    assert result["resolved_ips"] == ["93.184.216.34"]


def test_validate_target_rejects_unauthenticated_caller() -> None:
    anon = CallerContext(user_id="anon", is_authenticated=False, is_admin=False, aal_level=0)
    with pytest.raises(WebhookAdminError) as exc_info:
        validate_webhook_target(anon, "https://hooks.example.com/events", resolver=_public_resolver)
    assert exc_info.value.status_code == 401


def test_validate_target_rejects_non_admin_caller() -> None:
    member = CallerContext(user_id="mem-1", is_authenticated=True, is_admin=False, aal_level=2)
    with pytest.raises(WebhookAdminError) as exc_info:
        validate_webhook_target(member, "https://hooks.example.com/events", resolver=_public_resolver)
    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "ADMIN_AAL2_REQUIRED"


def test_validate_target_rejects_aal1_admin_caller() -> None:
    admin_aal1 = CallerContext(user_id="adm-2", is_authenticated=True, is_admin=True, aal_level=1)
    with pytest.raises(WebhookAdminError) as exc_info:
        validate_webhook_target(
            admin_aal1,
            "https://hooks.example.com/events",
            resolver=_public_resolver,
        )
    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "ADMIN_AAL2_REQUIRED"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8080/hook",
        "http://10.0.0.5/hook",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::ffff:169.254.169.254]/latest/meta-data/",
        "http://[::1]/hook",
    ],
)
def test_validate_target_blocks_private_loopback_imds_and_ipv6_mapped(url: str) -> None:
    with pytest.raises(WebhookAdminError) as exc_info:
        validate_webhook_target(_admin_aal2(), url)
    assert exc_info.value.code == "BLOCKED_WEBHOOK_TARGET"


def test_validate_target_blocks_dns_resolving_to_private_ip() -> None:
    with pytest.raises(WebhookAdminError) as exc_info:
        validate_webhook_target(
            _admin_aal2(),
            "https://rebind.example.com/hook",
            resolver=lambda h, p: ["192.168.1.10"],
        )
    assert exc_info.value.code == "BLOCKED_WEBHOOK_TARGET"


def test_validate_target_rejects_invalid_scheme() -> None:
    with pytest.raises(WebhookAdminError) as exc_info:
        validate_webhook_target(_admin_aal2(), "ftp://hooks.example.com/file")
    assert exc_info.value.code == "INVALID_WEBHOOK_URL"


def test_validate_target_handles_dns_failure() -> None:
    def failing_resolver(host: str, port: int) -> list[str]:
        raise OSError("nxdomain")

    with pytest.raises(WebhookAdminError) as exc_info:
        validate_webhook_target(
            _admin_aal2(),
            "https://missing.example.com/hook",
            resolver=failing_resolver,
        )
    assert exc_info.value.code == "DNS_RESOLUTION_FAILED"


def test_validate_target_handles_empty_dns_result() -> None:
    with pytest.raises(WebhookAdminError) as exc_info:
        validate_webhook_target(
            _admin_aal2(),
            "https://empty.example.com/hook",
            resolver=lambda h, p: [],
        )
    assert exc_info.value.code == "DNS_RESOLUTION_FAILED"


async def test_trigger_test_delivery_succeeds_for_aal2_admin() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"received": True})

    transport = httpx.MockTransport(handler)
    result = await trigger_test_delivery(
        _admin_aal2(),
        "wh-123",
        "https://hooks.example.com/events",
        transport=transport,
        resolver=_public_resolver,
    )
    assert result["status_code"] == 200
    assert result["delivered"] is True
